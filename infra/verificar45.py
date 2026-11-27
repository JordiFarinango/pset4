"""Verifica los CSV y enlaza recibos auténticos sin volver a puntuar."""
import csv
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

import mlflow

from infra.tracking_experimental import REGISTRY, client

DOCS = Path("docs")
EVIDENCE = DOCS / "evidencia"
OUT = EVIDENCE / "fase_4_5"


def read(name):
    return json.loads((EVIDENCE / (name + ".json")).read_text(encoding="utf-8-sig"))


def write(name, data):
    (OUT / (name + ".json")).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main():
    keys = {
        "predicciones": ("lote", "obligacion"),
        "monitoreo": ("lote",),
        "alertas": ("lote", "codigo", "metrica"),
        "reentrenamientos": ("ciclo",),
        "corridas": ("run_id",),
    }
    groups = {}
    exports = {}
    for name, fields in keys.items():
        path = DOCS / (name + ".csv")
        with path.open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.DictReader(stream))
        identities = {tuple(row[field] for field in fields) for row in rows}
        assert len(identities) == len(rows) and all(all(identity) for identity in identities), name
        groups[name] = rows
        exports[name] = {"filas": len(rows), "claves_unicas": len(identities),
                         "bytes": path.stat().st_size, "sha256": sha256(path.read_bytes()).hexdigest()}
    write("csv-verificados", exports)

    tracker = client()
    runs_original = [row for row in groups["corridas"] if row.get("entorno", "original") == "original"]
    retrains_original = [row for row in groups["reentrenamientos"] if row.get("entorno", "original") == "original"]
    experiments = sorted({row["experiment_id"] for row in runs_original})
    remote = mlflow.search_runs(experiment_ids=experiments, output_format="list")
    assert {run.info.run_id: run.info.status for run in remote} == {
        row["run_id"]: row["status"] for row in runs_original
    }
    retrained = mlflow.search_runs(experiment_ids=experiments, filter_string="tags.fase = 'reentrenamiento'",
                                   output_format="list")
    assert {run.info.run_id for run in retrained} == {row["run_id"] for row in retrains_original}
    versions = {alias: tracker.get_model_version_by_alias(REGISTRY, alias)
                for alias in ("champion", "challenger")}
    assert {alias: value.version for alias, value in versions.items()} == {"champion": "1", "challenger": "3"}
    fresh = read("fase_4_5/prediccion-relectura")
    original = read("fase_4_1/relectura-snowflake")
    obt = read("fase_3_1/lectura-snowflake")
    prediction = fresh["resultado"]
    lineage = prediction["linaje"]
    run = tracker.get_run(prediction["run_id"])
    assert fresh["huella"] == original["huella"] and prediction == original["resultado"]
    assert (lineage["obt"], lineage["query_id"], lineage["snapshot_sha256"], lineage["ejecuciones_elt"]) == (
        obt["tabla"], obt["query_id"], obt["sha256_parquet"], obt["linaje"])
    assert run.info.run_id == versions["champion"].run_id
    assert prediction["git_sha"] == run.data.tags["mlflow.source.git.commit"]

    scored = read("fase_4_2/exportacion-snowflake")["resultado"]["2027-s08"]
    monitored = read("fase_4_3/snowflake-principal")["monitoreo"]["2027-s08"]
    batch = {row["obligacion"]: row for row in groups["predicciones"] if row["lote"] == "2027-s08"}
    assert len(batch) == scored["ledger"]["score"][1] == len(scored["predicciones"])
    for row in scored["predicciones"]:
        exported = batch[row["obligacion"]]
        assert (row["run_id"], row["ejecucion_kestra"], row["git_sha"]) == (
            exported["run_id"], exported["ejecucion_kestra"], exported["git_sha"])
    mrow = next(row for row in groups["monitoreo"] if row["lote"] == "2027-s08")
    assert mrow["huella"] == monitored["sha256"] and mrow["ejecucion_kestra"] == monitored["ejecucion"]

    closed = read("fase_4_4/cierre-rechazo")
    events = read("fase_4_4/snowflake-decision")["resultado"]["eventos"]
    candidate = tracker.get_run(versions["challenger"].run_id)
    decision = closed["snowflake_decision"]
    assert decision == events["decision"]["datos"]
    assert decision["run_id"] == candidate.info.run_id and decision["estado"] == "RECHAZADO"
    assert candidate.data.tags["fase"] == "reentrenamiento"
    assert next(row for row in groups["corridas"] if row["run_id"] == candidate.info.run_id)["status"] == "FINISHED"
    assert {row["run_id"] for row in retrains_original} == {candidate.info.run_id}
    write("trazabilidad", {
        "obt": {"tabla": obt["tabla"], "query_id": obt["query_id"], "sha256": obt["sha256_parquet"],
                "cohortes": [row["cohorte"] for row in obt["linaje"]], "gold": lineage["gold"]},
        "prediccion_api": {"id": fresh["prediccion_id"], "huella": fresh["huella"], "run": run.info.run_id,
                           "git_sha": prediction["git_sha"], "auditoria": fresh["auditoria"]},
        "lote_08": {"score": scored["ledger"]["score"], "madurez": scored["ledger"]["madurez"],
                    "monitor": {"ejecucion": monitored["ejecucion"], "sha256": monitored["sha256"]}},
        "reentrenamiento": {"run": candidate.info.run_id, "alias": "challenger", "version": "3",
                            "motivo_ciclo": candidate.data.tags.get("motivo"), "decision": decision,
                            "huella_decision": events["decision"]["sha256"]},
        "estado_experimentos": Counter(row["status"] for row in groups["corridas"]),
    })
    print("CSV:", {name: data["filas"] for name, data in exports.items()})
    print("Trazabilidad verificada para OBT, API, lote 08, monitoreo y reentrenamiento")


if __name__ == "__main__":
    main()
