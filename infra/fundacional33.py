"""TabPFN V2 en tres folds completos, con proceso aislado y pesos verificados."""
from argparse import ArgumentParser
from importlib.metadata import version
import json
from pathlib import Path
import subprocess
from time import perf_counter
import warnings

import numpy as np
import pandas as pd

from infra.experimentar import export_runs, git
from infra.fase33 import (BASELINE, CONFIG, KEY, ROOT, RUNTIME, check_start, load_development, now,
                           prediction_frame, save, start_tracking, supervised)
from src.analitica import TARGET
from src.comparacion import BUSINESS, evaluate_capacity, metrics
from src.contrato_datos import file_hash
from src.preprocesamiento import build_preprocessing

SPEC = CONFIG["tabpfn"]


def working_checkpoint():
    path = RUNTIME / SPEC["archivo"]
    if file_hash(path) != SPEC["sha256"]:
        raise ValueError("El checkpoint TabPFN no coincide con la huella congelada")
    return path


def worker(number, folder):
    import torch
    from tabpfn import TabPFNClassifier
    from tabpfn.constants import ModelVersion

    if version("tabpfn") != SPEC["version"] or torch.__version__ != SPEC["torch"]:
        raise RuntimeError("El runtime histórico no coincide con las versiones auditadas")
    torch.set_num_threads(SPEC["cpu_hilos"])
    torch.set_num_interop_threads(1)
    data, features, folds = load_development()
    fold = folds[number]
    idx_train, idx_valid = fold["train"], fold["validation"]
    before = perf_counter()
    with warnings.catch_warnings(record=True) as issued:
        warnings.simplefilter("always")
        preprocessor = build_preprocessing().set_params(columns__sparse_threshold=0)
        train = preprocessor.fit_transform(features.iloc[idx_train])
        evaluation = preprocessor.transform(features.iloc[idx_valid])
        model = TabPFNClassifier.create_default_for_version(
            ModelVersion.V2, model_path=working_checkpoint(), n_estimators=SPEC["n_estimators"], device=SPEC["device"],
            fit_mode=SPEC["fit_mode"], memory_saving_mode=SPEC["memory_saving_mode"],
            random_state=CONFIG["panel"]["semilla"] + number, n_preprocessing_jobs=SPEC["n_preprocessing_jobs"],
        )
        model.fit(train, data.iloc[idx_train][TARGET].astype(int))
        fit_time = perf_counter() - before
        print(f"TabPFN {2021 + number} · train {len(train)} · fit {fit_time:.2f} s", flush=True)
        chunks = []
        before = perf_counter()
        batch = SPEC["lote_prediccion"]
        for start in range(0, len(evaluation), batch):
            chunks.append(model.predict_proba(evaluation[start:start + batch])[:, 1])
            print(f"TabPFN {2021 + number} · predicción {min(start + batch, len(evaluation))}/{len(evaluation)}", flush=True)
        scores = np.concatenate(chunks)
        inference = perf_counter() - before
    if len(scores) != len(idx_valid) or not np.isfinite(scores).all():
        raise RuntimeError("Predicciones no válidas o incompletas")
    out = prediction_frame(data, idx_valid, 2021 + number, "tabpfn_v2", scores)
    out.to_csv(folder / "predicciones.csv", index=False)
    params = {key: str(value) for key, value in model.get_params(deep=False).items()}
    observed = {"tabpfn": version("tabpfn"), "torch": torch.__version__, "cuda_version": torch.version.cuda,
                "cuda_disponible": torch.cuda.is_available(), "configuracion_efectiva": params,
                "fold": 2021 + number, "n_train": len(train), "n_validacion": len(evaluation), "cpu_threads": torch.get_num_threads(),
                "fit_y_preparacion_s": fit_time, "inferencia_s": inference, "inferencia_ms_por_fila": 1000 * inference / len(out),
                "metricas_validacion": metrics(out.target, scores, scores >= .5),
                "advertencias": [{"categoria": item.category.__name__, "mensaje": str(item.message)} for item in issued]}
    save(folder / "resultado.json", observed)


def compare_complete(folder, predictions, summary):
    series = pd.DataFrame(summary).sort_values("fold")
    series.to_csv(folder / "folds-completos.csv", index=False)
    scores = pd.concat(predictions, ignore_index=True)
    scores.to_csv(folder / "oof-tabpfn.csv", index=False)
    if len(scores) != 5510 or scores.duplicated(KEY).any():
        raise RuntimeError("Las predicciones fundacionales no cubren íntegramente la validación")
    baseline = pd.read_csv(BASELINE / "predicciones-oof.csv")
    fields = ["fold", "emision_utc", *KEY, "target", "importe"]
    group = baseline.pivot(index=fields, columns="candidato", values="score").reset_index()
    panel = group.merge(scores[["fold", *KEY, "target", "score"]].rename(columns={"score": "tabpfn_v2"}),
                        on=["fold", *KEY, "target"], validate="one_to_one")
    if len(panel) != 5510:
        raise RuntimeError("No coinciden claves completas de TabPFN y de los baselines")
    utility, windows = evaluate_capacity(panel, [*sorted(baseline.candidato.unique()), "tabpfn_v2", "importe"])
    utility.to_csv(folder / "utilidad-completa.csv", index=False)
    windows.to_csv(folder / "utilidad-semanal.csv", index=False)
    comparative = pd.read_csv(BASELINE / "comparacion.csv")
    addition = {"candidato": "tabpfn_v2", "folds": len(series),
                "fit_seconds_mean": series.fit_y_preparacion_s.mean(), "inference_ms_row_mean": series.inferencia_ms_por_fila.mean()}
    for key in ("roc_auc", "average_precision", "balanced_accuracy", "precision", "recall", "f1"):
        addition[f"validation_{key}_mean"] = series[key].mean()
        addition[f"validation_{key}_std"] = series[key].std()
    joined = pd.concat([comparative, pd.DataFrame([addition])], ignore_index=True)
    joined.sort_values("validation_roc_auc_mean", ascending=False).to_csv(folder / "comparacion-completa.csv", index=False)
    return addition


def upload(tracker, run_id, folder):
    for path in folder.iterdir():
        if path.is_file():
            tracker.log_artifact(run_id, str(path))


def run():
    tracker, eid, run_id, folder, tags = start_tracking("tabpfn", "TabPFN-v2-low-memory-CPU")
    status, complete, outcomes, predictions = "FAILED", [], [], []
    try:
        working_checkpoint()
        inherited = ROOT.parent / "pset_3/.venv/Scripts/python.exe"
        if not inherited.is_file():
            raise RuntimeError("No está disponible el runtime Python auditado de TabPFN")
        tracker.set_tag(run_id, "modelo.sha256", SPEC["sha256"])
        for key, value in SPEC.items():
            tracker.log_param(run_id, key, value)
        for number in range(3):
            if git("rev-parse", "HEAD") != tags["git.sha"] or git("status", "--porcelain"):
                raise RuntimeError("El código cambió desde que se inició el ensayo")
            impediments = check_start(SPEC["memoria_inicio_gib"], folder, str(2021 + number))
            if impediments:
                outcomes.append({"fold": 2021 + number, "estado": "BLOQUEADO_PREFLIGHT", "causas": impediments})
                break
            child = tracker.create_run(eid, run_name=f"TabPFN-v2-{2021+number}", tags={**tags, "mlflow.parentRunId": run_id,
                                       "fold": str(2021+number), "modelo.sha256": SPEC["sha256"]})
            rid = child.info.run_id
            out = folder / str(2021 + number)
            failure = None
            with supervised([str(inherited), "-B", "-X", "utf8", "-m", "infra.fundacional33", "--worker",
                             str(number), "--directorio", str(out)], out) as (process, monitor):
                try:
                    rc = process.wait(timeout=SPEC["tiempo_max_seg_fold"])
                    if rc:
                        failure = monitor.reason or f"WORKER_{rc}"
                except subprocess.TimeoutExpired:
                    failure = "TIEMPO_MAXIMO_FOLD"
            result_path = out / "resultado.json"
            health = json.loads((out / "recursos.json").read_text(encoding="utf-8"))
            samples = health["muestras"]
            peak = max((record["rss_bytes"] for record in samples), default=0)
            if not failure and result_path.is_file():
                observed = json.loads(result_path.read_text(encoding="utf-8"))
                row = {name: observed[name] for name in ("fold", "n_train", "n_validacion", "fit_y_preparacion_s",
                                                          "inferencia_s", "inferencia_ms_por_fila")}
                row.update(observed["metricas_validacion"])
                row.update({"run_id": rid, "peak_rss_bytes": peak})
                complete.append(row)
                predictions.append(pd.read_csv(out / "predicciones.csv"))
                for name, value in row.items():
                    if name != "run_id":
                        tracker.log_metric(rid, name, float(value))
                finished = "FINISHED"
            else:
                failure = failure or "RESULTADO_AUSENTE"
                finished = "FAILED"
            outcomes.append({"fold": 2021 + number, "run_id": rid, "estado": finished, "motivo": failure, "peak_rss_bytes": peak})
            tracker.log_dict(rid, outcomes[-1], "estado.json")
            upload(tracker, rid, out)
            tracker.set_terminated(rid, finished)
            print(f"TabPFN {2021 + number} · {finished} · {failure or rid}", flush=True)
            if failure:
                break
        report = {"estado": "COMPLETO" if len(complete) == 3 else "INCOMPLETO", "run_id": run_id,
                  "git_sha": tags["git.sha"], "tamanos_train_esperados": [3513, 5487, 7514],
                  "attempts": outcomes, "folds_completos": complete}
        if len(complete) == 3:
            report["comparacion"] = compare_complete(folder, predictions, complete)
            status = "FINISHED"
        save(folder / "resultado.json", report)
    except Exception as error:
        save(folder / "fallo.json", {"tipo": type(error).__name__, "motivo": str(error), "utc": now()})
        raise
    finally:
        upload(tracker, run_id, folder)
        tracker.set_terminated(run_id, status)
        export_runs(tracker, eid)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--worker", type=int, choices=range(3))
    parser.add_argument("--directorio", type=Path)
    args = parser.parse_args()
    if args.worker is None:
        run()
    else:
        worker(args.worker, args.directorio)
