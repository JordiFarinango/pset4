"""Métricas, utilidades y decisión técnica sobre predicciones ya congeladas."""
from math import ceil

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.calibration import calibration_curve
from sklearn.metrics import average_precision_score, confusion_matrix, precision_recall_curve, roc_auc_score, roc_curve

from infra.seleccion35 import BASELINES, MODELS, OUT, PLAN, export, identity, read, record, revealed_data, update_metrics
from infra.tracking_experimental import EXPERIMENT, client
from src.analitica import KEY, TARGET
from src.calibracion35 import measure
from src.comparacion import BUSINESS, evaluate_capacity, metrics, weekly_scores
from src.contrato_datos import file_hash, require


def calibration_table(oof, thresholds):
    rows = []
    for fold, frame in [("total", oof), *oof.groupby("fold")]:
        for name in MODELS:
            rows.append({"fold": fold, "modelo": name, "n": len(frame),
                         **measure(frame.target, frame[name], thresholds[name])})
        rows.append({"fold": fold, "modelo": "svc_margen", "n": len(frame),
                     **metrics(frame.target, frame.svc_margen, frame.svc_margen.gt(0).astype(int))})
    return pd.DataFrame(rows)


def charts(frame, folder):
    palette = {"logistica": "#1b6e79", "svc": "#82458c"}
    fig, axs = plt.subplots(1, 3, figsize=(13, 4), layout="constrained")
    points = []
    for name in MODELS:
        y, score = frame.target, frame[name]
        fpr, tpr, _ = roc_curve(y, score)
        precision, recall, _ = precision_recall_curve(y, score)
        observed, predicted = calibration_curve(y, score, n_bins=10, strategy="quantile")
        axs[0].plot(fpr, tpr, label=f"{name} · {roc_auc_score(y, score):.3f}", color=palette[name])
        axs[1].plot(recall, precision, label=f"{name} · {average_precision_score(y, score):.3f}", color=palette[name])
        axs[2].plot(predicted, observed, "-o", markersize=4, label=name, color=palette[name])
        points.extend({"modelo": name, "predicha": float(x), "observada": float(y)} for x, y in zip(predicted, observed))
    axs[0].plot([0, 1], [0, 1], "--", color=".5")
    axs[1].axhline(frame.target.mean(), linestyle="--", color=".5", label="Prevalencia")
    axs[2].plot([0, 1], [0, 1], "--", color=".5", label="Calibración ideal")
    for ax, title, xlabel, ylabel in zip(axs, ("ROC", "Precisión–recall", "Calibración · deciles"),
                                         ("Tasa de falsos positivos", "Recall", "Probabilidad media"),
                                         ("Tasa de verdaderos positivos", "Precisión", "Frecuencia observada"), strict=True):
        ax.set(title=title, xlabel=xlabel, ylabel=ylabel)
        ax.legend(fontsize=8, loc="best")
    fig.savefig(folder / "roc-pr-calibracion.png", dpi=160)
    plt.close(fig)
    pd.DataFrame(points).to_csv(folder / "curvas-calibracion.csv", index=False)


def selection(evaluation, utility, ci, cohort, times):
    lower, upper = ci["delta_auc_logistica_menos_svc"]["ic"]
    if lower > 0 or upper < 0:
        winner = "logistica" if lower > 0 else "svc"
        reason = "Intervalo pareado de ROC-AUC excluye cero"
    else:
        main = utility[utility.cupo_pct.eq(PLAN["policy"]["primary"])].set_index("estrategia")
        ranges = cohort[cohort.dimension.eq("cohorte")].groupby("modelo").roc_auc.agg(
            lambda x: float(x.max() - x.min()))
        winner = min(MODELS, key=lambda name: (main.at[name, "costo_simulado"], ranges.loc[name], times[name], name != "logistica"))
        reason = "Intervalo pareado incluye cero. Orden de desempate por costo, rango por cohorte, latencia y explicabilidad"
    return winner, next(name for name in MODELS if name != winner), reason


def temporal_bootstrap(data, weekly, folder):
    spec = PLAN["selection"]["bootstrap"]
    reference = weekly_scores(data)
    chunks = list(reference.groupby("semana", sort=True))
    week_names = [date.isoformat() for date, _ in chunks]
    week_rows = [part.index.to_numpy() for _, part in chunks]
    selected = weekly[weekly.cupo_pct.eq(PLAN["policy"]["primary"])]
    week_cost = selected.assign(numerador=selected.fp + 3 * selected.fn).pivot(
        index="semana_utc", columns="estrategia", values="numerador").loc[week_names]
    week_count = np.asarray([len(x) for x in week_rows])
    week_count_total = len(chunks)
    length = spec["weeks_per_block"]
    generator = np.random.default_rng(spec["seed"])
    results = []
    for _ in range(spec["replicates"]):
        starts = generator.integers(0, week_count_total, size=ceil(week_count_total / length))
        sampled = ((starts[:, None] + np.arange(length)[None, :]) % week_count_total).ravel()[:week_count_total]
        rows = np.concatenate([week_rows[ix] for ix in sampled])
        cases = reference.loc[rows]
        trial = {}
        for name in MODELS:
            trial[f"auc_{name}"] = roc_auc_score(cases.target, cases[name])
            trial[f"ap_{name}"] = average_precision_score(cases.target, cases[name])
            trial[f"costo_{name}"] = week_cost[name].to_numpy()[sampled].sum() / week_count[sampled].sum()
            baseline_num = week_cost[BUSINESS].to_numpy()[sampled].sum()
            trial[f"reduccion_{name}"] = 1 - week_cost[name].to_numpy()[sampled].sum() / baseline_num
        for metric in ("auc", "costo"):
            trial[f"delta_{metric}_logistica_menos_svc"] = trial[f"{metric}_logistica"] - trial[f"{metric}_svc"]
        results.append(trial)
    draws = pd.DataFrame(results)
    draws.to_parquet(folder / "bootstrap-temporal.parquet", index=False)
    alpha = (1 - spec["confidence"]) / 2
    summary = {name: {"ic": [float(value) for value in draws[name].quantile([alpha, 1-alpha])]} for name in draws}
    record(folder / "intervalos.json", {"metodo": "bootstrap pareado circular de bloques semanales contiguos",
                                        "semanas": week_count_total, "protocolo": spec, "intervalos": summary})
    return summary


def subgroup_metrics(data, thresholds):
    work = weekly_scores(data)
    rows = []
    for name in MODELS:
        rank = work.sort_values([name, "desempate"], ascending=[False, True])
        weekly_groups = rank.groupby("semana", sort=False)
        contacts = rank.index[weekly_groups.cumcount() < weekly_groups[name].transform("size") * PLAN["policy"]["primary"] // 100]
        assigned = work.index.isin(contacts)
        labelled = work.assign(contacto=assigned)
        for col in ("cohorte", "ZONA_SIMULADA", "USO_PREDIO", "CANAL_NOTIFICACION"):
            for group, frame in labelled.groupby(col, dropna=False):
                positives = int(frame.target.sum())
                eligible = len(frame) >= PLAN["selection"]["n_subgroup_min"] and min(positives, len(frame)-positives) >= PLAN["selection"]["min_class_subgroup"]
                tp = int((frame.contacto & frame.target.eq(1)).sum())
                total_contacts = int(frame.contacto.sum())
                fp = total_contacts - tp
                fn = positives - tp
                rows.append({"modelo": name, "dimension": col, "grupo": "faltante" if pd.isna(group) else str(group),
                             "n": len(frame), "positivos": positives, "tamano_suficiente": bool(eligible),
                             "contactos_asignados": total_contacts, "tasa_contacto": total_contacts / len(frame),
                             "fp": fp, "fn": fn, "costo": (fp + 3 * fn) / len(frame),
                             **(measure(frame.target, frame[name], thresholds[name]) if eligible else {})})
    return pd.DataFrame(rows)


def evaluate_reserved():
    require(not (OUT / "decision-academica.json").exists(), "EVALUACION_CERRADA")
    prediction, trained = revealed_data(declare=not (OUT / "revelacion.json").exists())
    tags, _ = identity()
    release = OUT / "evaluacion"
    release.mkdir(exist_ok=True)
    data = prediction.rename(columns={KEY[0]: "lote", KEY[1]: "obligacion", TARGET: "target",
                                       "ANIO_FISCAL": "cohorte", "FECHA_EMISION_DECLARADA": "emision_utc",
                                       "TOTAL_OBLIGACION_DECLARADO": "importe"})
    categories = pd.read_parquet(OUT / "emision-reservada.parquet")[["ZONA_SIMULADA", "USO_PREDIO", "CANAL_NOTIFICACION"]]
    data = pd.concat([data, categories], axis=1).assign(fold=0)
    require(len(data) == 4000 and data.target.isin([0, 1]).all() and set(data.cohorte) == {2025, 2026}, "CONTRATO_EVALUACION")
    thresholds = {**trained["umbrales"], "dummy": .5, BUSINESS: .5}
    predicted = {name: measure(data.target, data[name], thresholds[name]) for name in (*MODELS, *BASELINES)}
    predicted["importe"] = {"roc_auc": roc_auc_score(data.target, data.importe),
                            "average_precision": average_precision_score(data.target, data.importe)}
    predicted["sin_recordatorios"] = metrics(data.target, np.zeros(len(data)), np.zeros(len(data)))
    matrices = {name: confusion_matrix(data.target, data[name].ge(threshold), labels=[0, 1]).tolist()
                for name, threshold in thresholds.items()}
    matrices["sin_recordatorios"] = confusion_matrix(data.target, np.zeros(len(data)), labels=[0, 1]).tolist()
    pd.DataFrame.from_dict(predicted, orient="index").rename_axis("modelo").to_csv(release / "metricas.csv")
    record(release / "confusion.json", {"orden": [0, 1], "umbrales": thresholds, "matrices": matrices})
    utility, weekly = evaluate_capacity(data, [*MODELS, *BASELINES, "importe"])
    utility.to_csv(release / "utilidad.csv", index=False)
    weekly.to_csv(release / "utilidad-semanal.csv", index=False)
    groups = subgroup_metrics(data, trained["umbrales"])
    groups.to_csv(release / "subgrupos-y-cohortes.csv", index=False)
    intervals = temporal_bootstrap(data, weekly, release)
    times = read(OUT / "sello-predicciones.json")["inferencia_seg"]
    champion, challenger, reason = selection(predicted, utility, intervals, groups, times)
    primary = utility[(utility.cupo_pct.eq(PLAN["policy"]["primary"])) & utility.estrategia.isin(MODELS)]
    objectives = {entry.estrategia: bool(entry.costo_simulado <= entry.umbral_meta)
                  for entry in primary.itertuples()}
    charts(data, release)
    data.to_parquet(release / "evaluacion-por-clave.parquet", index=False)
    tracker = client()
    eid = tracker.get_experiment_by_name(EXPERIMENT).experiment_id
    rid = tracker.create_run(eid, run_name="evaluacion-independiente-2025-2026", tags=tags).info.run_id
    try:
        for name, row in predicted.items():
            update_metrics(tracker, rid, row, f"{name}_")
        for name in MODELS:
            evaluation_run = trained["finalistas"][name]["run_id"]
            update_metrics(tracker, evaluation_run, predicted[name], "independiente_")
            tracker.log_metric(evaluation_run, "inferencia_independiente_seconds", times[name])
            tracker.set_tag(evaluation_run, "evaluacion.run_id", rid)
        model_order = {"champion": champion, "challenger": challenger}
        result = {"utc": read(OUT / "revelacion.json")["utc"], "run_id": rid, "filas": len(data), "positivas": int(data.target.sum()),
                  "decision": model_order, "criterio": reason, "meta_alcanzada": objectives,
                  "meta_posible_al_cupo_principal": bool(primary.meta_posible_con_cupo.all()), "metricas": predicted,
                  "respaldo": BUSINESS, "operacion_real_habilitada": False, "predicciones_sha256": file_hash(OUT / "predicciones-selladas.parquet"),
                  "linaje_evaluacion": read(OUT / "manifiesto-reserva.json")["lote"]}
        tracker.log_dict(rid, result, "decision-academica.json")
        tracker.log_artifacts(rid, str(release), "evaluacion")
        tracker.set_terminated(rid, "FINISHED")
        record(OUT / "decision-academica.json", result, new=True)
        export(tracker)
        print(f"Evaluación cerrada: {champion} y {challenger}, run {rid}.", flush=True)
    except Exception as exc:
        tracker.set_tag(rid, "fallo_tipo", type(exc).__name__)
        tracker.set_terminated(rid, "FAILED")
        raise

