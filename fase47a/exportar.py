"""Exporta el ensayo 4.7A a partir de sus recibos y sellos conservados."""
from pathlib import Path
import csv
import json

from fase47a.protocolo import BASIS, EVAL, ROOT, approved, read, released, window
from fase47a.operar import EXPERIMENT, isolated_client

SOURCE = ROOT / "docs/evidencia/fase_4_7a"
OUT = ROOT / "docs/exportaciones/fase_4_7a"
RUNTIME = ROOT / ".runtime/fase_4_7a"


def export(name, rows):
    assert rows, name
    columns = list(dict.fromkeys(["escenario", *(k for r in rows for k in r)]))
    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT / f"{name}.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            payload = {k: json.dumps(v, ensure_ascii=False, allow_nan=False, sort_keys=True)
                       if isinstance(v, (list, dict)) else v for k, v in row.items()}
            writer.writerow({"escenario": "aislado_4_7a_desempeno", **payload})


def main():
    ledger = read(SOURCE / "snowflake-promocion.json")["snowflake"]
    events = ledger["EVENTOS"]["items"]
    comp, decision = (events[key]["datos"] for key in ("comparacion", "decision"))
    assert comp["run_id"] == decision["run_id"] and decision["aprobada"] is True
    run = isolated_client()
    xp = run.get_experiment_by_name(EXPERIMENT)
    runs = run.search_runs([xp.experiment_id], filter_string="tags.fase = 'reentrenamiento'")
    assert len(runs) == 1 and runs[0].info.run_id == comp["run_id"]
    item = runs[0]
    export("corridas", [{
        "run_id": item.info.run_id, "experiment_id": item.info.experiment_id, "status": item.info.status,
        "artifact_uri": item.info.artifact_uri, "start_time_ms": item.info.start_time, "end_time_ms": item.info.end_time,
        **{f"tags.{k}": v for k, v in sorted(item.data.tags.items())},
        **{f"metrics.{k}": v for k, v in sorted(item.data.metrics.items())},
    }])
    export("reentrenamientos", [{"estado": "PROMOVIDO", "ciclo": item.data.tags["ciclo"],
        "n_ajuste": events["ajuste"]["datos"]["n_ajuste"], "n_evaluacion": comp["n"], "lote_validacion": EVAL,
        "git_sha": item.data.tags["git.sha"], "ejecucion_kestra": events["decision"]["ejecucion"],
        "origen": comp["origen"], **decision,
        **{k: comp[k] for k in ("delta_costo", "ic_delta_costo", "ic_delta_auc", "criterios", "elegible")},
        **{f"{role}_{k}": v for role in ("champion", "challenger", "regla") for k, v in comp[role].items()},
    }])
    monitors = ledger["MONITOREO"]["items"]
    export("monitoreo", [{
        "lote": lote, "ejecucion_kestra": r["ejecucion"], "huella": r["sha256"],
        "filas": r["datos"]["sistema"]["filas"], **r["datos"]["modelo"], **r["datos"]["diagnostico"],
        **{f"{strategy}_{k}": v for strategy, metrics in r["datos"]["negocio"].items() for k, v in metrics.items()},
        "sistema": r["datos"]["sistema"], "calidad_y_deriva": r["datos"]["datos"], "linaje": r["datos"]["linaje"],
    } for lote, r in sorted(monitors.items())])
    export("alertas", [{"alerta_id": key, "ejecucion_kestra": a["ejecucion"], "huella": a["sha256"],
                       "autorizo_ajuste": key == comp["linaje_alerta"]["alerta_id"], **a["datos"]}
                      for key, a in sorted(ledger["ALERTAS"]["items"].items(), key=lambda v: (
                          v[1]["datos"]["lote"], v[1]["datos"]["codigo"]))])
    pop = RUNTIME / "poblacion"
    diagnostics = []
    plan = approved()
    baseline = read(SOURCE / "mlflow-replica.json")["run_id"]
    for lot in (*BASIS, EVAL):
        spec = window(plan, lot)
        receipt = released(lot, spec["maduros_al"], pop/"datos", RUNTIME/"sellos", pop/"custodia", plan)
        proof = comp if lot == EVAL else monitors[lot]["datos"]["linaje"]
        for key in ("sello_sha256", "etiquetas_sha256"):
            assert receipt[key] == proof[key]
        emission = read(pop/"datos"/f"{lot}.json")
        seal = read(RUNTIME/"sellos"/f"{lot}.json")
        for row, score in zip(emission, seal["scores"], strict=True):
            oid = row["obligacion"]
            assert oid == score["obligacion"]
            diagnostics.append({
                "lote": lot, "obligacion": oid, "emision_utc": row["emision"], "etiqueta_disponible_utc": row["disponible"],
                "corte_maduro": spec["maduros_al"], "importe": row["importe"], "target": receipt["targets"][oid],
                **row["features"], "champion_version": "1", "champion_run_id": baseline,
                "challenger_version": comp["challenger_version"] if lot == EVAL else "",
                "challenger_run_id": comp["run_id"] if lot == EVAL else "",
                "ejecucion_kestra": events["comparacion"]["ejecucion"] if lot == EVAL else monitors[lot]["ejecucion"],
                "sello_sha256": receipt["sello_sha256"], **score,
            })
    assert len(diagnostics) == len({r["obligacion"] for r in diagnostics}) == 2250
    export("predicciones", diagnostics)


if __name__ == "__main__":
    main()
