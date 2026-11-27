"""Comprobaciones de MLflow en el servidor local exclusivo de PSet #4."""
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
from urllib.request import urlopen

from mlflow import MlflowClient, set_tracking_uri
from mlflow.exceptions import MlflowException

from infra.preflight_experimental import OUTPUT

URI = "http://127.0.0.1:5004"
EXPERIMENT = "pset4_predial_urbano"
REGISTRY = "pset4-predial-urbano-modelo"
SMOKE_EXPERIMENT = "pset4_infra_smoke"


def client():
    set_tracking_uri(URI)
    return MlflowClient(tracking_uri=URI, registry_uri=URI)


def experiment(tracker, name):
    existing = tracker.get_experiment_by_name(name)
    return existing.experiment_id if existing else tracker.create_experiment(name)


def verify_registry(tracker):
    try:
        result = tracker.get_registered_model(REGISTRY)
    except MlflowException as exc:
        if exc.error_code != "RESOURCE_DOES_NOT_EXIST":
            raise
        result = tracker.create_registered_model(REGISTRY, description="Registro exclusivo del PSet #4")
    if result.aliases:
        raise RuntimeError("El registro del PSet #4 ya tiene aliases")
    return result


def smoke(*, repeat=False):
    with urlopen(f"{URI}/health", timeout=8) as response:
        status = response.status
    with urlopen(f"{URI}/version", timeout=8) as response:
        version = response.read().decode().strip()
    if status != 200 or version != "3.18.0":
        raise RuntimeError(f"MLflow inesperado: HTTP {status}, versión {version}")
    tracker = client()
    eid = experiment(tracker, EXPERIMENT)
    registry = verify_registry(tracker)
    OUTPUT.mkdir(parents=True, exist_ok=True)
    saved = OUTPUT / "mlflow.json"
    label = "verificacion-artefactos.json"
    if repeat:
        report = json.loads(saved.read_text(encoding="utf-8"))
        rid = report["smoke_run_id"]
    else:
        report = {}
        smoke_id = experiment(tracker, SMOKE_EXPERIMENT)
        existing = tracker.search_runs([smoke_id], filter_string="tags.`mlflow.runName` = 'persistencia-phase32'")
        run = existing[0] if existing else tracker.create_run(smoke_id, run_name="persistencia-phase32",
                                                               tags={"fase": "infra_smoke"})
        rid = run.info.run_id
        if run.info.status == "RUNNING":
            expected = {"proyecto": "pset4", "tipo": "smoke de persistencia", "run_id": rid}
            tracker.log_dict(rid, expected, label)
            tracker.set_terminated(rid, "FINISHED")
    folder = OUTPUT / "verificacion-mlflow"
    folder.mkdir(exist_ok=True)
    artifact = Path(tracker.download_artifacts(rid, label, dst_path=str(folder)))
    payload = json.loads(artifact.read_text(encoding="utf-8"))
    run = tracker.get_run(rid)
    if payload["run_id"] != rid or run.info.status != "FINISHED":
        raise RuntimeError("No se pudo revalidar el run de infraestructura y su artefacto")
    digest = sha256(artifact.read_bytes()).hexdigest()
    if repeat and (report["artefacto_sha256"] != digest or report["experimento_id"] != eid):
        raise RuntimeError("Se alteró el backend o el artefacto luego del reinicio")
    report.update({"uri": URI, "version": version, "health_http": status, "experimento": EXPERIMENT,
                   "experimento_id": eid, "registro": registry.name, "aliases": registry.aliases,
                   "smoke_run_id": rid, "smoke_experimento": SMOKE_EXPERIMENT, "artefacto_sha256": digest,
                   "persistencia_reinicio_verificada": repeat, "verificado_utc": datetime.now(timezone.utc).isoformat()})
    saved.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"MLflow {version}: experimento {eid}, prueba {rid}, persistencia tras reinicio {repeat}")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tras-reinicio", action="store_true")
    smoke(repeat=parser.parse_args().tras_reinicio)
