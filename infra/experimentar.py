"""Ejecuta folds secuenciales con SHA limpio, presupuesto de RAM y registro aislado."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from time import monotonic, sleep

import mlflow
import pandas as pd
import psutil

from infra.preflight_experimental import (
    EMERGENCY_RAM, OUTPUT, ROOT, WORKER_RAM_LIMIT, preflight, sample_services,
)
from infra.tracking_experimental import EXPERIMENT, client, experiment
from src.analitica import EVIDENCE, load_snapshot
from src.comparacion import BUSINESS, MODEL_TYPES, PRIMARY_CAPACITY, evaluate_capacity


def git(*arguments):
    return subprocess.check_output(["git", "--no-optional-locks", *arguments], cwd=ROOT, encoding="utf-8").strip()


def provenance():
    if Path(git("rev-parse", "--show-toplevel")).resolve() != ROOT or git("status", "--porcelain", "--untracked-files=normal"):
        raise RuntimeError("El fit exige un árbol limpio y un Git propio de pset_4")
    commit = git("rev-parse", "--verify", "HEAD^{commit}")
    tree = git("rev-parse", "HEAD^{tree}")
    # Los blob IDs de Git vienen del commit verificado, sin normalización adicional de Windows.
    source = git("ls-tree", "-r", "HEAD", "--", "src", "infra", "config", "requirements-experimentos.txt")
    _, _, receipt = load_snapshot()
    for name in ("lectura-snowflake.json", "obt-snowflake.parquet"):
        git("ls-files", "--error-unmatch", "--", (EVIDENCE / name).relative_to(ROOT).as_posix())
    tags = {"git.sha": commit, "mlflow.source.git.commit": commit, "git.tree": tree,
            "codigo_sha256": sha256(source.encode()).hexdigest(), "fuente": receipt["tabla"],
            "snowflake.query_id": receipt["query_id"], "snowflake.query_id_ledger": receipt["query_id_ledger"],
            "snapshot.sha256": receipt["sha256_parquet"], "dataset.sha256": receipt["huella_canonica_v1"],
            "snapshot.extraido_en_utc": receipt["extraido_en_utc"], "corte_desarrollo_utc": "2024-01-01T00:00:00Z"}
    return tags, receipt


def export_runs(tracker, experiment_id):
    runs = mlflow.search_runs(experiment_ids=[experiment_id], output_format="pandas")
    runs.to_csv(ROOT / "docs/corridas.csv", index=False)
    return len(runs)


def supervise(name, fold, run_id, output):
    output.mkdir()
    env = os.environ.copy()
    env.update({name: "2" for name in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_NUM_THREADS")})
    env.update({"PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1", "MLFLOW_DISABLE_TELEMETRY": "true"})
    reason = None
    high = 0
    started = last_service_check = monotonic()
    samples = []
    with (output / "worker.log").open("wb") as log:
        worker = subprocess.Popen([sys.executable, "-B", "-m", "infra.ajustar_fold", name, str(fold), run_id,
                                   str(output)], cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
        process = psutil.Process(worker.pid)
        try:
            while worker.poll() is None:
                now = monotonic()
                available = psutil.virtual_memory().available
                try:
                    rss = process.memory_info().rss + sum(p.memory_info().rss for p in process.children(recursive=True)
                                                         if p.is_running())
                except psutil.NoSuchProcess:
                    rss = 0
                samples.append({"segundos": now - started, "host_available": available, "worker_tree_rss": rss})
                if available < EMERGENCY_RAM or rss > WORKER_RAM_LIMIT or now - started > 900:
                    reason = "LIMITE_DE_RECURSOS_O_TIEMPO_DEL_WORKER"
                    break
                if now - last_service_check >= 30:
                    services = sample_services()
                    high = high + 1 if any(s["memoria_pct"] > 90 for s in services) else 0
                    samples[-1]["servicios"] = services
                    if high >= 2 or any(s["oom"] or s["salud"] != "healthy" for s in services):
                        reason = "DEGRADACION_DE_SERVICIOS"
                        break
                    last_service_check = now
                sleep(1)
        finally:
            if worker.poll() is None:
                for child in process.children(recursive=True):
                    if child.is_running():
                        child.terminate()
                worker.terminate()
                worker.wait(timeout=10)
    (output / "recursos.json").write_text(json.dumps({"motivo_detencion": reason, "muestras": samples}, indent=2) + "\n",
                                           encoding="utf-8")
    return worker.returncode, reason


def summarize(run_folder, tracker, experiment_id, group, parent_ids):
    rows, predictions = [], []
    for entry in run_folder.glob("*/resultado.json"):
        raw = json.loads(entry.read_text(encoding="utf-8"))
        row = {key: raw[key] for key in ("run_id", "candidato", "fold", "fit_seconds", "inference_seconds",
                                        "inference_ms_row", "worker_rss_bytes", "advertencias")}
        for split in ("train", "validation", "gap"):
            row.update({f"{split}_{metric}": value for metric, value in raw[split].items()})
        rows.append(row)
        predictions.append(pd.read_csv(entry.parent / "oof.csv"))
    if rows:
        folds = pd.DataFrame(rows).sort_values(["candidato", "fold"])
        folds.to_csv(run_folder / "folds.csv", index=False)
        summary = folds.drop(columns=["run_id", "fold"]).groupby("candidato").agg(["mean", "std"])
        summary.columns = ["_".join(column) for column in summary.columns]
        summary["folds"] = folds.groupby("candidato").size()
        summary.sort_values("validation_roc_auc_mean", ascending=False).to_csv(run_folder / "comparacion.csv")
        for name, row in summary.iterrows():
            for key, value in row.dropna().items():
                tracker.log_metric(parent_ids[name], key, float(value))
        long = pd.concat(predictions, ignore_index=True)
        long.to_csv(run_folder / "predicciones-oof.csv", index=False)
        complete = set(summary.index[summary.folds.eq(3)])
        if BUSINESS in complete:
            keys = ["fold", "emision_utc", "lote", "obligacion", "target", "importe"]
            panel = long[long.candidato.eq(BUSINESS)][keys].copy()
            if len(panel) != 5510:
                raise RuntimeError("El panel OOF de referencia no contiene 5.510 claves")
            for name in sorted(complete):
                candidate = long[long.candidato.eq(name)][keys + ["score"]].rename(columns={"score": name})
                size = len(panel)
                panel = panel.merge(candidate, on=keys, validate="one_to_one")
                if len(panel) != size:
                    raise RuntimeError(f"El panel OOF diverge para {name}")
            aggregate, windows = evaluate_capacity(panel, [*sorted(complete), "importe"])
            aggregate.to_csv(run_folder / "utilidad.csv", index=False)
            windows.to_csv(run_folder / "utilidad-semanal.csv", index=False)
    count = export_runs(tracker, experiment_id)
    remote = tracker.search_runs([experiment_id], filter_string=f"tags.`lote_experimental` = '{group}'")
    statuses = [{"run_id": run.info.run_id, "nombre": run.info.run_name, "estado": run.info.status} for run in remote]
    return {"runs_experimento": count, "corridas_lote": statuses, "folds_terminados": len(rows)}


def execute():
    tags, receipt = provenance()
    tracker = client()
    experiment_id = experiment(tracker, EXPERIMENT)
    report = preflight()
    if report["impedimentos"]:
        count = export_runs(tracker, experiment_id)
        print(f"Ajuste bloqueado: {report['impedimentos']}. Corridas académicas en MLflow: {count}.", flush=True)
        return 2
    group = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    folder = OUTPUT / f"cv-{group}"
    folder.mkdir()
    tags.update({"lote_experimental": group, "fase": "candidatos_defaults"})
    parent_ids = {}
    blocked = None
    try:
        for name in MODEL_TYPES:
            parent = tracker.create_run(experiment_id, run_name=name, tags={**tags, "candidato": name, "nivel": "modelo"})
            pid = parent.info.run_id
            parent_ids[name] = pid
            tracker.log_dict(pid, receipt, "snowflake.json")
            tracker.log_param(pid, "cupo_academico_principal_pct", PRIMARY_CAPACITY)
            statuses = []
            try:
                for fold in range(3):
                    if git("rev-parse", "HEAD") != tags["git.sha"] or git("status", "--porcelain"):
                        blocked = "EL_ARBOL_CAMBIO_DURANTE_EL_EXPERIMENTO"
                        break
                    next_check = preflight()
                    if next_check["impedimentos"]:
                        blocked = next_check["impedimentos"]
                        break
                    run = tracker.create_run(experiment_id, run_name=f"{name}-{2021 + fold}", tags={
                        **tags, "candidato": name, "nivel": "fold", "fold": str(2021 + fold), "mlflow.parentRunId": pid,
                    })
                    rid = run.info.run_id
                    output = folder / f"{name}-{2021 + fold}"
                    try:
                        rc, blocked = supervise(name, fold, rid, output)
                    except (OSError, subprocess.SubprocessError) as exc:
                        blocked = f"FALLO_DEL_SUPERVISOR_{type(exc).__name__}"
                        rc = 1
                    status = "FINISHED" if rc == 0 and (output / "resultado.json").is_file() else "FAILED"
                    statuses.append(status)
                    tracker.set_terminated(rid, status)
                    if (output / "recursos.json").exists():
                        tracker.log_artifact(rid, str(output / "recursos.json"))
                    print(f"{name} · {2021 + fold} · {status} · {rid}", flush=True)
                    if blocked:
                        break
            finally:
                tracker.set_terminated(pid, "FINISHED" if statuses == ["FINISHED"] * 3 else "FAILED")
            if blocked:
                break
    finally:
        summary = summarize(folder, tracker, experiment_id, group, parent_ids)
        (folder / "resultado.json").write_text(json.dumps({**summary, "git_sha": tags["git.sha"], "bloqueo": blocked},
                                                          indent=2) + "\n", encoding="utf-8")
    return 0 if not blocked and summary["folds_terminados"] == 21 else 2


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--solo-exportar", action="store_true")
    args = parser.parse_args()
    if args.solo_exportar:
        active = client()
        print(f"Exportación de MLflow: {export_runs(active, experiment(active, EXPERIMENT))} corridas")
    else:
        sys.exit(execute())
