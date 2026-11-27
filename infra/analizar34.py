"""Verificación de claves, comparación con defaults y utilidades del tuning."""
import json

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score

from infra.consolidar34 import REFERENCES
from infra.fase33 import KEY, ROOT, load_development, save
from infra.tuning34 import FOLDER
from src.analitica import TARGET
from src.comparacion import evaluate_capacity
from src.contrato_datos import file_hash, require
from src.tuning34 import FAMILIES


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def collect():
    manifest = read(FOLDER / "manifiesto-ejecucion.json")
    base, _, folds = load_development()
    expected = {year: set(zip(base.iloc[fold["validation"]].LOTE_ID,
                              base.iloc[fold["validation"]].OBLIGACION_ID, base.iloc[fold["validation"]][TARGET]))
                for year, fold in zip(range(2021, 2024), folds, strict=True)}
    metrics, configs, statuses = [], [], []
    for planned in manifest["plan"]["configuraciones"]:
        config_id = planned["id"]
        path = FOLDER / "configuraciones" / f"{config_id}.json"
        folder = FOLDER / "folds" / config_id
        if not path.exists():
            incomplete = sum(p.is_file() for p in folder.glob("*/*/resultado.json"))
            failures = sum(p.is_file() for p in folder.glob("*/*/fallo.json"))
            statuses.append({"configuracion": config_id, "estado": "INCOMPLETA", "folds_cerrados": incomplete,
                             "fallos_con_recibo": failures})
            continue
        record = read(path)
        require(record["parametros"] == planned["parametros"], "PARAMETROS_DISTINTOS")
        for year, rid in zip(range(2021, 2024), record["fold_run_ids"], strict=True):
            branch = folder / str(year) / rid
            values = read(branch / "resultado.json")
            require(values["identidad"] == manifest["identidad"] and values["fold"] == year, "IDENTIDAD_DISTINTA")
            prediction_path = branch / "oof.parquet"
            require(file_hash(prediction_path) == values["oof_sha256"], "OOF_SHA_DISTINTO")
            pred = pd.read_parquet(prediction_path)
            require(len(pred) == len(expected[year]) and set(zip(pred.lote, pred.obligacion, pred.target)) == expected[year]
                    and pred.fold.eq(year).all() and pred.run_id.eq(rid).all(), "OOF_DIVERGENTE")
            require(abs(roc_auc_score(pred.target, pred.score) - values["validation_roc_auc"]) <= 1e-12
                    and abs(average_precision_score(pred.target, pred.score) - values["validation_average_precision"]) <= 1e-12,
                    "METRICAS_OOF_DISTINTAS")
            metrics.append({key: value for key, value in values.items() if key not in ("parametros_efectivos", "advertencias")})
        statuses.append({"configuracion": config_id, "estado": "FINISHED", "folds_cerrados": 3,
                         "fallos_con_recibo": sum(p.is_file() for p in folder.glob("*/*/fallo.json"))})
        configs.append({**{k: v for k, v in record.items() if k not in ("parametros", "fold_run_ids")},
                        **{name: value if value is not None else "None" for name, value in record["parametros"].items()}})
    results, summaries = pd.DataFrame(metrics), pd.DataFrame(configs)
    pd.DataFrame(statuses).to_csv(FOLDER / "estados-configuraciones.csv", index=False)
    results.to_csv(FOLDER / "metricas-por-fold.csv", index=False)
    summaries.to_csv(FOLDER / "metricas-por-configuracion.csv", index=False)
    require(len(summaries) == 90 and len(results) == 270, "TUNING_INCOMPLETO")
    return manifest, results, summaries


def compare_defaults(folds, complete):
    original = ROOT / REFERENCES["benchmark_convencional"]["ruta"]
    defaults = pd.read_csv(original / "folds.csv")
    best = complete.sort_values(["validation_roc_auc_mean", "validation_average_precision_mean", "configuracion"],
                                ascending=[False, False, True]).groupby("familia").head(1)
    rows = []
    for choice in best.itertuples():
        baseline = defaults[defaults.candidato.eq(choice.familia)].set_index("fold")
        tuned = folds[folds.configuracion.eq(choice.configuracion)].set_index("fold")
        require(set(baseline.index) == set(tuned.index) == {2021, 2022, 2023}, "FOLDS_COMPARACION_DISTINTOS")
        paired = tuned.validation_roc_auc - baseline.validation_roc_auc
        rows.append({"familia": choice.familia, "mejor_configuracion": choice.configuracion,
                     "auc_default_media": baseline.validation_roc_auc.mean(), "auc_default_de": baseline.validation_roc_auc.std(),
                     "auc_tuning_media": tuned.validation_roc_auc.mean(), "auc_tuning_de": tuned.validation_roc_auc.std(),
                     "ganancia_auc_media": paired.mean(), "ganancia_auc_de_pareada": paired.std(),
                     "supera_variacion_tuning": paired.mean() >= tuned.validation_roc_auc.std(),
                     "ap_default": baseline.validation_average_precision.mean(), "ap_tuning": tuned.validation_average_precision.mean(),
                     "brecha_default": baseline.gap_roc_auc.mean(), "brecha_tuning": tuned.gap_roc_auc.mean(),
                     "fit_default_s": baseline.fit_seconds.mean(), "fit_tuning_s": tuned.fit_seconds.mean(),
                     "inferencia_default_ms": baseline.inference_ms_row.mean(), "inferencia_tuning_ms": tuned.inference_ms_row.mean()})
    pd.DataFrame(rows).sort_values("familia").to_csv(FOLDER / "default-vs-tuning.csv", index=False)
    return best


def operational(best):
    parent = ROOT / REFERENCES["benchmark_convencional"]["ruta"]
    reference = pd.read_csv(parent / "predicciones-oof.csv")
    fields = ["fold", "emision_utc", *KEY, "target", "importe"]
    data = reference.pivot(index=fields, columns="candidato", values="score").reset_index()
    candidates = sorted(reference.candidato.unique())
    foundation = ROOT / REFERENCES["tabpfn_completo"]["ruta"]
    tab = pd.read_csv(foundation / "oof-tabpfn.csv")
    joins = ["fold", *KEY, "target"]
    selected = []
    for choice in best.itertuples():
        meta = read(FOLDER / "configuraciones" / f"{choice.configuracion}.json")
        parts = [pd.read_parquet(FOLDER / "folds" / choice.configuracion / str(year) / rid / "oof.parquet")
                 for year, rid in zip(range(2021, 2024), meta["fold_run_ids"], strict=True)]
        selected.append(pd.concat(parts, ignore_index=True))
    for pred in [tab, *selected]:
        name = pred.candidato.iloc[0]
        data = data.merge(pred[joins + ["score"]].rename(columns={"score": name}), on=joins, validate="one_to_one")
        candidates.append(name)
    require(len(data) == 5510, "CLAVES_UTILIDAD_DIVERGENTES")
    pd.concat(selected, ignore_index=True).to_parquet(FOLDER / "oof-mejores.parquet", index=False, compression="zstd")
    util, weekly = evaluate_capacity(data, [*candidates, "importe"])
    previous = pd.read_csv(foundation / "utilidad-completa.csv")
    matched = previous.merge(util, on=["estrategia", "cupo_pct"], suffixes=("_old", "_new"), validate="one_to_one")
    require(len(matched) == len(previous) and np.allclose(matched.costo_simulado_old, matched.costo_simulado_new, rtol=0, atol=1e-12),
            "COSTO_REFERENCIA_DIVERGENTE")
    util.to_csv(FOLDER / "utilidad.csv", index=False)
    weekly.to_csv(FOLDER / "utilidad-semanal.csv", index=False)


def plots(configs):
    visuals = FOLDER / "graficos"
    visuals.mkdir(exist_ok=True)
    label = {"logistica": "Logística", "svc": "SVC", "hist_boosting": "HistGradientBoosting"}
    colors = ("#007980", "#d26b2c", "#7154a1")
    fig, axs = plt.subplots(1, 3, figsize=(13, 4), layout="constrained")
    score_column = "validation_roc_auc_mean"
    logistic = configs[configs.familia.eq("logistica")]
    for color, (weight, group) in zip(colors, logistic.groupby("class_weight")):
        axs[0].plot(group.C, group[score_column], marker="o", markersize=3, label=weight, color=color)
    axs[0].set(xscale="log", xlabel="C", ylabel="ROC-AUC media CV", title="Logística")
    axs[0].legend(title="Peso de clase")
    svc = configs[configs.familia.eq("svc")]
    scatter = axs[1].scatter(svc.C, svc.gamma, c=svc[score_column], cmap="viridis", s=42)
    axs[1].set(xscale="log", yscale="log", xlabel="C", ylabel="Gamma", title="SVC")
    fig.colorbar(scatter, ax=axs[1], label="ROC-AUC media CV")
    hist = configs[configs.familia.eq("hist_boosting")]
    for color, (leaves, group) in zip(colors, hist.groupby("max_leaf_nodes")):
        for l2, series in group.groupby("l2_regularization"):
            axs[2].plot(series.learning_rate, series[score_column], marker="o", markersize=3, color=color,
                        linestyle="-" if l2 == 0 else "--", label=f"{int(leaves)} hojas · L2 {int(l2)}")
    axs[2].set(xscale="log", xlabel="Tasa de aprendizaje", ylabel="ROC-AUC media CV", title="HistGradientBoosting")
    axs[2].legend(fontsize=8)
    fig.savefig(visuals / "hiperparametros.png", dpi=155)
    plt.close(fig)
    fig, ax = plt.subplots(figsize=(7, 5), layout="constrained")
    for family, color in zip(FAMILIES, colors, strict=True):
        subset = configs[configs.familia.eq(family)]
        ax.scatter(subset.train_roc_auc_mean, subset.validation_roc_auc_mean, label=label[family], color=color, alpha=.75)
    ax.plot([.46, 1], [.46, 1], linestyle="--", color="#6c7274", linewidth=1, label="Train = validación")
    ax.set(xlabel="ROC-AUC media de entrenamiento", ylabel="ROC-AUC media de validación",
           title="Brecha de generalización en 90 configuraciones", xlim=(.46, 1.02), ylim=(.46, .66))
    ax.legend()
    fig.savefig(visuals / "generalizacion.png", dpi=155)
    plt.close(fig)


def analyze():
    manifest, folds, configs = collect()
    best = compare_defaults(folds, configs)
    operational(best)
    plots(configs)
    save(FOLDER / "resultado.json", {"identidad": manifest["identidad"], "plan": manifest["plan"]["id"],
         "configuraciones_completas": len(configs), "ajustes_reales": len(folds), "folds": [2021, 2022, 2023],
         "predicciones_oof_verificadas": int(folds.validation_rows.sum()),
         "mejores": best[["familia", "configuracion"]].to_dict("records")})
    print(f"{len(configs)} configuraciones, {len(folds)} folds, {int(folds.validation_rows.sum())} scores cotejados")


if __name__ == "__main__":
    analyze()
