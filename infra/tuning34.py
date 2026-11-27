"""Tuning secuencial con tres niveles de tracking y reanudación por identidad."""
from argparse import ArgumentParser
from collections import defaultdict
from contextlib import contextmanager
from hashlib import sha256
from importlib.metadata import version
import json
import os
from pathlib import Path
import sys
from time import perf_counter, time
import warnings

from mlflow.entities import Metric, Param
import numpy as np
import pandas as pd
import psutil
from threadpoolctl import threadpool_limits

from infra.consolidar34 import REFERENCES, REFERENCES_FILE
from infra.experimentar import export_runs, git, provenance
from infra.fase33 import (ROOT, check_start, load_development, now, prediction_frame, save, supervised)
from infra.preflight_experimental import GIB, START_RAM
from infra.tracking_experimental import EXPERIMENT, client
from src.analitica import TARGET
from src.comparacion import metrics, score
from src.contrato_datos import SOURCE, file_hash, verified_file
from src.tuning34 import FAMILIES, FOLD_SEEDS, build

MANIFEST = ROOT / "config/tuning_fase_3_4.json"
FOLDER = ROOT / REFERENCES["tuning"]["ruta"]
PHASE = "fase_3_4"


def stamp():
    return int(time() * 1000)


@contextmanager
def exclusive_execution():
    FOLDER.mkdir(parents=True, exist_ok=True)
    with (FOLDER / ".ejecucion.lock").open("a+b") as lock:
        lock.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def identify():
    tags, receipt = provenance()
    plan = json.loads(MANIFEST.read_text(encoding="utf-8"))
    if plan["id"] != REFERENCES["tuning"]["id"] or plan["sklearn"] != version("scikit-learn"):
        raise RuntimeError("Versión del manifiesto o de scikit-learn inesperada")
    if receipt["sha256_parquet"] != REFERENCES["snapshot_sha256"]:
        raise RuntimeError("El snapshot difiere del aprobado")
    tags.update({"fase": PHASE, "tuning.plan": plan["id"], "tuning.manifest_sha256": file_hash(MANIFEST),
                 "tuning.references_sha256": file_hash(REFERENCES_FILE), "partitions.sha256": file_hash(verified_file(SOURCE / "partitions.json")),
                 "sklearn": plan["sklearn"], "elt.ejecuciones": json.dumps(receipt["linaje"], separators=(",", ":"))})
    tags["tuning_identity"] = sha256(json.dumps(tags, sort_keys=True).encode()).hexdigest()
    return plan, tags


class Journal:
    def __init__(self, tracker, experiment, tags):
        self.tracker, self.experiment, self.tags = tracker, experiment, tags
        self.runs = defaultdict(list)
        for run in tracker.search_runs([experiment], filter_string=f"tags.tuning_identity = '{tags['tuning_identity']}'", max_results=1000):
            self.runs[run.data.tags["tuning_key"]].append(run)

    def create(self, key, level, family, parent=None):
        attrs = {**self.tags, "tuning_key": key, "tuning_level": level, "familia": family}
        if parent:
            attrs["mlflow.parentRunId"] = parent
        run = self.tracker.create_run(self.experiment, run_name=key, tags=attrs)
        self.runs[key].append(run)
        return run.info.run_id

    def group(self, key, level, family, parent=None):
        existing = self.runs[key]
        if not existing:
            return self.create(key, level, family, parent)
        if len(existing) != 1 or existing[0].data.tags.get("mlflow.parentRunId") != parent:
            raise RuntimeError(f"Jerarquía ambigua para {key}")
        return existing[0].info.run_id

    def recover(self, key, parent, directory, expected):
        complete = []
        for run in self.runs[key]:
            rid = run.info.run_id
            if run.data.tags.get("mlflow.parentRunId") != parent:
                raise RuntimeError(f"Padre inesperado para {key}")
            if run.info.status == "RUNNING":
                self.tracker.set_tag(rid, "interrupcion", "sin cierre; se conserva para auditoría")
                self.tracker.set_terminated(rid, "FAILED")
            if run.info.status == "FINISHED":
                complete.append(run)
        if not complete:
            return None
        if len(complete) != 1:
            raise RuntimeError(f"Folds FINISHED duplicados para {key}")
        run = complete[0]
        local = directory / run.info.run_id
        local.mkdir(parents=True, exist_ok=True)
        for name in ("resultado.json", "oof.parquet"):
            if not (local / name).is_file():
                self.tracker.download_artifacts(run.info.run_id, name, dst_path=str(local))
        result = read_json(local / "resultado.json")
        if (any(result[k] != v for k, v in expected.items()) or result["run_id"] != run.info.run_id
                or file_hash(local / "oof.parquet") != result["oof_sha256"]
                or abs(result["validation_roc_auc"] - run.data.metrics["validation_roc_auc"]) > 1e-12):
            raise RuntimeError(f"Evidencia de recuperación divergente para {key}")
        return result

    def log(self, rid, values, parameters=None):
        timestamp = stamp()
        measures = [Metric(name, float(value), timestamp, 0) for name, value in values.items()]
        params = [Param(name, json.dumps(value, default=str)) for name, value in (parameters or {}).items()]
        self.tracker.log_batch(rid, metrics=measures, params=params)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def metrics_by_split(model, X, target, prefix):
    tick = perf_counter()
    scores = score(model, X)
    predicted = model.predict(X)
    elapsed = perf_counter() - tick
    if not np.isfinite(scores).all():
        raise ValueError("Score no finito")
    report = {f"{prefix}_{k}": v for k, v in metrics(target, scores, predicted).items()}
    return report, scores, predicted, elapsed


def fit_fold(journal, config, indices, year, parent, X, data):
    key = f"{config['id']}-{year}"
    directory = FOLDER / "folds" / config["id"] / str(year)
    expected = {"identidad": journal.tags["tuning_identity"], "configuracion": config["id"], "fold": year}
    previous = journal.recover(key, parent, directory, expected)
    if previous:
        return previous
    available = psutil.virtual_memory().available
    if available < START_RAM:
        raise RuntimeError(f"RAM antes de {key} insuficiente: {available / GIB:.2f} GiB")
    rid = journal.create(key, "fold", config["familia"], parent)
    path = directory / rid
    path.mkdir(parents=True)
    try:
        train, valid = indices["train"], indices["validation"]
        target = data[TARGET].astype(int)
        model = build(config, year)
        before = psutil.Process().memory_info().rss
        with warnings.catch_warnings(record=True) as observed:
            warnings.simplefilter("always")
            tick = perf_counter()
            model.fit(X.iloc[train], target.iloc[train])
            fit_seconds = perf_counter() - tick
            train_metrics, _, _, train_inference = metrics_by_split(model, X.iloc[train], target.iloc[train], "train")
            valid_metrics, scores, labels, inference_seconds = metrics_by_split(model, X.iloc[valid], target.iloc[valid], "validation")
        diffs = {f"gap_{key[6:]}": val - valid_metrics[f"validation_{key[6:]}"] for key, val in train_metrics.items()}
        messages = [{"tipo": entry.category.__name__, "mensaje": str(entry.message)} for entry in observed]
        resources = {"fit_seconds": fit_seconds, "inference_seconds": inference_seconds,
                     "inference_ms_row": 1000 * inference_seconds / len(valid), "train_inference_seconds": train_inference,
                     "rss_before_bytes": before, "rss_after_bytes": psutil.Process().memory_info().rss,
                     "host_ram_before_bytes": available, "warnings_count": len(messages)}
        predictions = prediction_frame(data, valid, year, config["id"], scores)
        predictions = predictions.assign(decision_predeterminada=labels, run_id=rid)
        oof_path = path / "oof.parquet"
        predictions.to_parquet(oof_path, compression="zstd", index=False)
        parameters = {f"model__{parameter}": value for parameter, value in model.named_steps["model"].get_params(deep=False).items()}
        parameters.update({"semilla_fold": FOLD_SEEDS[str(year)], "train_rows": len(train), "validation_rows": len(valid),
                           "tipo_score": "margen_no_calibrado" if config["familia"] == "svc" else "score_clase_1"})
        measures = {**train_metrics, **valid_metrics, **diffs, **resources}
        result = {**expected, **measures, "familia": config["familia"], "run_id": rid, "train_rows": len(train),
                  "validation_rows": len(valid), "oof_sha256": file_hash(oof_path), "parametros_efectivos": parameters,
                  "advertencias": messages, "utc": now()}
        save(path / "resultado.json", result)
        journal.log(rid, measures, parameters)
        journal.tracker.log_artifacts(rid, str(path))
        journal.tracker.set_terminated(rid, "FINISHED")
        return result
    except Exception as error:
        save(path / "fallo.json", {**expected, "run_id": rid, "tipo": type(error).__name__, "motivo": str(error)})
        journal.tracker.log_artifact(rid, str(path / "fallo.json"))
        journal.tracker.set_terminated(rid, "FAILED")
        raise


def aggregate(results):
    dimensions = [key for key in results[0] if key.startswith(("train_", "validation_", "gap_", "inference_", "fit_", "rss_", "host_", "warnings_"))]
    return {f"{key}_{suffix}": float(fn([r[key] for r in results])) for key in dimensions
            for suffix, fn in (("mean", np.mean), ("std", lambda values: np.std(values, ddof=1)))}


def worker():
    plan, tags = identify()
    tracker = client()
    experimental = tracker.get_experiment_by_name(EXPERIMENT)
    if experimental is None or experimental.experiment_id != REFERENCES["experimento_id"]:
        raise RuntimeError("MLflow local no coincide con el experimento aprobado")
    eid = experimental.experiment_id
    FOLDER.mkdir(parents=True, exist_ok=True)
    manifest = FOLDER / "manifiesto-ejecucion.json"
    if manifest.exists():
        if read_json(manifest)["identidad"] != tags["tuning_identity"]:
            raise RuntimeError("El directorio existe con una identidad de tuning distinta")
    else:
        save(manifest, {"identidad": tags["tuning_identity"], "etiquetas": tags, "plan": plan, "inicio_utc": now()})
    journal = Journal(tracker, eid, tags)
    data, X, folds = load_development()
    with threadpool_limits(limits=2):
        try:
            for family in FAMILIES:
                parent = journal.group(f"tuning-{family}", "familia", family)
                complete = []
                for config in (item for item in plan["configuraciones"] if item["familia"] == family):
                    child = journal.group(config["id"], "configuracion", family, parent)
                    results = [fit_fold(journal, config, fold, year, child, X, data)
                               for year, fold in zip(range(2021, 2024), folds, strict=True)]
                    values = aggregate(results)
                    summary = {"configuracion": config["id"], "familia": family, "run_id": child, "folds": 3,
                               "fold_run_ids": [item["run_id"] for item in results], "parametros": config["parametros"], **values}
                    destination = FOLDER / "configuraciones" / f"{config['id']}.json"
                    save(destination, summary)
                    journal.log(child, {**values, "folds": 3}, config["parametros"])
                    tracker.log_artifact(child, str(destination))
                    tracker.set_terminated(child, "FINISHED")
                    complete.append(summary)
                    print(f"{config['id']} · 3 folds · AUC {values['validation_roc_auc_mean']:.5f}", flush=True)
                best = min(complete, key=lambda item: (-item["validation_roc_auc_mean"], -item["validation_average_precision_mean"], item["configuracion"]))
                journal.log(parent, {"configuraciones_terminadas": len(complete), "best_validation_roc_auc": best["validation_roc_auc_mean"]})
                tracker.set_tag(parent, "mejor_configuracion", best["configuracion"])
                tracker.set_terminated(parent, "FINISHED")
        finally:
            export_runs(tracker, eid)


def supervise():
    _, tags = identify()
    resource_dir = FOLDER / "intentos" / str(stamp())
    impediments = check_start(START_RAM / GIB, resource_dir, "inicio")
    if impediments:
        print(f"Preflight de tuning bloqueado: {impediments}", flush=True)
        return 2
    print(f"Inicia tuning {tags['tuning_identity'][:12]} con un worker.", flush=True)
    with exclusive_execution():
        with supervised([sys.executable, "-B", "-X", "utf8", "-m", "infra.tuning34", "--worker"], resource_dir) as (process, monitor):
            returncode = process.wait()
    save(resource_dir / "salida.json", {"codigo": returncode, "motivo_monitor": monitor.reason, "utc": now()})
    if returncode:
        print((resource_dir / "proceso.log").read_text(encoding="utf-8")[-3500:], flush=True)
    return returncode


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--worker", action="store_true")
    args = parser.parse_args()
    if args.worker:
        worker()
    else:
        sys.exit(supervise())
