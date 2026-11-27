"""Preprocesamiento histórico y probabilidades finales sin etiquetas del futuro."""
import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, ClassifierMixin
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import balanced_accuracy_score, brier_score_loss, log_loss

from src.analitica import TARGET
from src.comparacion import candidate, metrics


class TemporalSVC(ClassifierMixin, BaseEstimator):
    """Conserva un SVC ajustado y la sigmoide estimada con márgenes OOF internos."""
    def __init__(self, pipeline, sigmoid):
        self.pipeline = pipeline
        self.sigmoid = sigmoid
        self.classes_ = np.array([0, 1])

    def predict_proba(self, X):
        margins = self.pipeline.decision_function(X)
        return self.sigmoid.predict_proba(np.asarray(margins).reshape(-1, 1))

    def predict(self, X):
        return (self.predict_proba(X)[:, 1] >= .5).astype(int)


def make_model(name, seed, svc_params):
    if name == "svc":
        # El commit congelado conserva los mismos parámetros y pipeline que svc-16.
        pipeline, _ = candidate("svc", seed)
        pipeline.set_params(**{f"model__{k}": v for k, v in svc_params.items()})
        return pipeline
    return candidate(name, seed)[0]


def inner_margins(data, X, scope, plan, svc_params, cache, *, seed):
    frame = data.iloc[scope]
    emitted = frame.FECHA_EMISION_DECLARADA
    maturity = frame.LABEL_AVAILABLE_AT
    first = emitted.min().normalize().replace(month=1, day=1) + pd.DateOffset(months=plan["warmup_months"])
    last = emitted.max()
    target = data[TARGET].astype(int)
    folds, margins, outcomes = [], [], []
    start = first
    while start <= last:
        end = start + pd.DateOffset(months=plan["inner_window_months"])
        train = frame.index[(emitted < start) & (maturity < start)].to_numpy()
        valid = frame.index[(emitted >= start) & (emitted < end)].to_numpy()
        if len(valid) and len(train) and set(target.loc[train]) == {0, 1}:
            assert set(train).isdisjoint(valid)
            assert data.loc[train, "LABEL_AVAILABLE_AT"].max() < data.loc[valid, "FECHA_EMISION_DECLARADA"].min()
            identity = (seed, tuple(train), tuple(valid))
            if identity not in cache:
                estimator = make_model("svc", seed, svc_params).fit(X.loc[train], target.loc[train])
                cache[identity] = estimator.decision_function(X.loc[valid])
            margins.extend(cache[identity])
            outcomes.extend(target.loc[valid].tolist())
            folds.append({"desde_utc": start.isoformat(), "hasta_utc_exclusivo": end.isoformat(),
                          "train": len(train), "validacion": len(valid),
                          "maduracion_max_train": data.loc[train, "LABEL_AVAILABLE_AT"].max().isoformat(),
                          "maduracion_max_validacion": data.loc[valid, "LABEL_AVAILABLE_AT"].max().isoformat(),
                          "disjuntos": True})
        start = end
    if set(outcomes) != {0, 1}:
        raise ValueError("Las subventanas no cubren ambas clases para calibrar")
    sigmoid = LogisticRegression(C=plan["regularization_c"], random_state=seed)
    sigmoid.fit(np.asarray(margins).reshape(-1, 1), outcomes)
    return sigmoid, {"subventanas": folds, "n_calibracion": len(outcomes), "positivas": sum(outcomes),
                     "intercepto": float(sigmoid.intercept_[0]), "pendiente": float(sigmoid.coef_[0, 0])}


def measure(y, probability, threshold):
    return {**metrics(y, probability, (probability >= threshold).astype(int)),
            "brier": brier_score_loss(y, probability), "log_loss": log_loss(y, probability, labels=[0, 1])}


def thresholds(oof, grid, model_names):
    start, end, step = grid
    values = [point / 100 for point in range(start, end + 1, step)]
    return {name: min(values, key=lambda t: (-balanced_accuracy_score(oof.target, oof[name].ge(t)),
                                              round(abs(t - .5), 10), t)) for name in model_names}

