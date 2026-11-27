"""Candidatos de referencia y evaluación OOF con una capacidad semanal común."""
from hashlib import sha256

import numpy as np
import pandas as pd
from scipy.special import expit
from sklearn.base import BaseEstimator, ClassifierMixin
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score, balanced_accuracy_score, f1_score, precision_score, recall_score, roc_auc_score,
)
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import Pipeline
from sklearn.svm import SVC
from sklearn.utils.validation import check_is_fitted

from src.preprocesamiento import build_preprocessing

SEED = 20261117
PRIMARY_CAPACITY = 10
CAPACITIES = (5, PRIMARY_CAPACITY, 20)
BUSINESS = "regla_academica"
MODEL_TYPES = {
    "dummy": DummyClassifier,
    BUSINESS: None,
    "logistica": LogisticRegression,
    "random_forest": RandomForestClassifier,
    "hist_boosting": HistGradientBoostingClassifier,
    "mlp": MLPClassifier,
    "svc": SVC,
}


class AcademicRule(ClassifierMixin, BaseEstimator):
    """Recibe los nombres de salida de ColumnTransformer y usa el score del memo corregido."""
    def fit(self, X, y):
        self.classes_, self.n_features_in_ = np.array([0, 1]), X.shape[1]
        return self

    def predict_proba(self, X):
        check_is_fitted(self, "classes_")
        amount = X["numeric__LOG_IMPORTE_EMISION"].to_numpy()
        month = X["numeric__MES_EMISION_SIN"].to_numpy()
        result = expit(.8 * amount - .25 * month)
        return np.column_stack([1 - result, result])

    def predict(self, X):
        return (self.predict_proba(X)[:, 1] >= .5).astype(int)


def candidate(name, seed):
    estimator = AcademicRule() if name == BUSINESS else MODEL_TYPES[name]()
    defaults = estimator.get_params(deep=False)
    if "random_state" in defaults:
        estimator.set_params(random_state=seed)
    preprocessor = build_preprocessing()
    # Dense adapter shared by all candidates. One-hot retains identical feature values.
    preprocessor.set_params(columns__sparse_threshold=0, columns__categorical__encode__sparse_output=False)
    preprocessor.named_steps["columns"].set_output(transform="pandas")
    pipeline = Pipeline([*preprocessor.steps, ("model", estimator)])
    return pipeline, {"defaults_constructor": defaults, "efectivos": estimator.get_params(deep=False)}


def score(pipeline, features):
    if isinstance(pipeline.named_steps["model"], SVC):
        return pipeline.decision_function(features)
    return pipeline.predict_proba(features)[:, 1]


def metrics(target, scores, decisions):
    return {
        "roc_auc": roc_auc_score(target, scores), "average_precision": average_precision_score(target, scores),
        "precision": precision_score(target, decisions, zero_division=0), "recall": recall_score(target, decisions),
        "f1": f1_score(target, decisions, zero_division=0),
        "balanced_accuracy": balanced_accuracy_score(target, decisions),
    }


def weekly_scores(predictions):
    required = {"fold", "emision_utc", "lote", "obligacion", "target", "importe"}
    if predictions.columns.duplicated().any() or not required.issubset(predictions):
        raise ValueError("Faltan datos OOF para la política semanal")
    if predictions.duplicated(["lote", "obligacion"]).any():
        raise ValueError("Clave OOF duplicada")
    result = predictions.copy()
    civil_date = pd.to_datetime(result.emision_utc, utc=True).dt.normalize()
    result["semana"] = civil_date - pd.to_timedelta(civil_date.dt.dayofweek, unit="days")
    result["desempate"] = [sha256(f"{lot}:{oid}".encode()).hexdigest()
                           for lot, oid in zip(result.lote, result.obligacion)]
    return result


def evaluate_capacity(predictions, strategies):
    data = weekly_scores(predictions)
    if data.empty or not data.target.isin([0, 1]).all() or not np.isfinite(data[list(strategies)]).all().all():
        raise ValueError("Se requieren casos OOF y scores finitos con etiqueta binaria")
    results, windows = [], []
    n = len(data)
    positives = int(data.target.sum())
    for percent in CAPACITIES:
        capacity = data.groupby(["fold", "semana"], sort=True)
        remaining = {key: len(week) * percent // 100 for key, week in capacity}
        ideal_tp = sum(min(remaining[key], int(week.target.sum())) for key, week in capacity)
        users = sum(remaining.values())
        ideal_fp = 0  # A lo sumo K: con etiquetas perfectas se omiten contactos innecesarios.
        ideal_fn = positives - ideal_tp
        ideal_cost = (ideal_fp + 3 * ideal_fn) / n
        for strategy in (*strategies, "sin_recordatorios", "ideal_con_cupo"):
            tp = fp = 0
            for key, week in capacity:
                limit = remaining[key]
                if strategy == "ideal_con_cupo":
                    picked = week[week.target.eq(1)].head(limit)
                elif strategy == "sin_recordatorios":
                    picked = week.iloc[:0]
                else:
                    picked = week.sort_values([strategy, "desempate"], ascending=[False, True]).head(limit)
                hit = int(picked.target.sum())
                false_alarm = len(picked) - hit
                tp += hit
                fp += false_alarm
                missed = int(week.target.sum()) - hit
                windows.append({"cupo_pct": percent, "estrategia": strategy, "fold": key[0],
                                "semana_utc": key[1].isoformat(), "n": len(week), "cupo": limit,
                                "contactos": len(picked), "tp": hit, "fp": false_alarm, "fn": missed,
                                "costo_simulado": (false_alarm + 3 * missed) / len(week)})
            fn = positives - tp
            precision = tp / (tp + fp) if (tp + fp) else None
            results.append({"cupo_pct": percent, "estrategia": strategy, "n": n, "positivas": positives,
                            "cupo_total": users, "contactos": tp + fp, "tp": tp, "fp": fp, "fn": fn,
                            "tn": n - positives - fp, "costo_simulado": (fp + 3 * fn) / n,
                            "piso_ideal": ideal_cost, "precision_k": precision, "recall_k": tp / positives,
                            "lift": None if precision is None else precision / (positives / n)})
    summary = pd.DataFrame(results)
    baseline = summary[summary.estrategia.eq(BUSINESS)].set_index("cupo_pct").costo_simulado
    summary["costo_baseline"] = summary.cupo_pct.map(baseline)
    summary["umbral_meta"] = .9 * summary.costo_baseline
    summary["meta_posible_con_cupo"] = (summary.costo_baseline > 0) & (summary.piso_ideal <= summary.umbral_meta)
    summary["reduccion_relativa"] = 1 - summary.costo_simulado / summary.costo_baseline.replace(0, np.nan)
    return summary, pd.DataFrame(windows)
