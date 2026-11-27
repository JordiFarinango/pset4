"""Conciliación de evidencia descargada de Snowflake con la referencia de aceptación."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from datetime import timedelta
import json
from pathlib import Path

import pyarrow.compute as pc

from src.contrato_datos import (
    OBSERVATION_END, YEARS, historical_fingerprint, read_historical, read_typed, require, verified_population,
)
from tests.acceptance import REFERENCE, check_partitions, compare_obt


def key(row):
    return row["LOTE_ID"], row["OBLIGACION_ID"]


def temporal(obt, obligations, movements):
    index = {key(row): row for row in obligations.to_pylist()}
    events = defaultdict(list)
    for event in movements.to_pylist():
        events[key(event)].append(event)
    stats = defaultdict(Counter)
    for row in obt.to_pylist():
        grain = key(row)
        issue = index[grain]["FECHA_EMISION_DECLARADA"]
        label_date = issue + timedelta(days=91)
        total = index[grain]["TOTAL_CENT"]
        day_90 = issue + timedelta(days=90)
        cutoff = min(day_90, OBSERVATION_END)
        relevant = [event for event in events[grain] if event["FECHA_EVENTO"] <= cutoff]
        paid = sum(event["IMPORTE_CENT"] for event in relevant)
        balance = total - paid
        label = int(balance > 0) if label_date <= OBSERVATION_END else None
        expected = (paid, balance, label_date, label, len(events[grain]))
        actual = tuple(row[name] for name in ("PAGADO_90_CENT", "SALDO_90_CENT", "LABEL_AVAILABLE_AT",
                                              "TARGET_NO_PAGADA_90D", "N_MOVIMIENTOS"))
        require(expected == actual, "DIFERENCIA_REGLA_TEMPORAL")
        year = stats[row["ANIO_FISCAL"]]
        year["obligaciones_cotejadas"] += 1
        year["obligaciones_con_pago_parcial"] += 0 < paid < total
        year["reversos_dentro_del_horizonte"] += sum(event["TIPO_EVENTO"] == "REVERSO" for event in relevant)
        year["eventos_dia_90"] += sum(event["FECHA_EVENTO"] == day_90 for event in events[grain])
        year["eventos_dia_91"] += sum(event["FECHA_EVENTO"] == label_date for event in events[grain])
        year["etiquetas_inmaduras"] += label is None
    return dict(stats)


def check(evidence, baseline):
    actual = json.loads((evidence / "resultado.json").read_text(encoding="utf-8"))
    original = json.loads((baseline / "resultado.json").read_text(encoding="utf-8"))
    report_2019 = actual["cohortes"]["2019"]
    require(report_2019["capas"] == original["capas"]
            and report_2019["particion"] == original["ledger"]["particion"]
            and all(report_2019["ledger"][field] == original["ledger"][field]
                    for field in ("raw_ejecucion", "obt_ejecucion", "raw_at", "obt_at")),
            "LINAJE_2019_MODIFICADO")
    obt_2019 = read_typed("obt", evidence / "obt-2019.parquet")
    compare_obt(obt_2019, read_typed("obt", baseline / "obt-snowflake.parquet"),
                original["obt"]["huella_historica"])
    require(report_2019["obt"]["huella"] == original["obt"]["huella"], "HUELLA_2019_MODIFICADA")

    manifest, obligations, movements = verified_population()
    reference = read_historical("obt", REFERENCE, manifest)
    actual_obt = read_typed("obt", evidence / "obt-snowflake.parquet")
    years = tuple(sorted(int(year) for year in actual["cohortes"]))
    if years != YEARS:
        reference = reference.filter(pc.field("ANIO_FISCAL").isin(years))
    expected = historical_fingerprint("obt", reference)
    compare_obt(actual_obt, reference, expected)
    temporal_summary = temporal(actual_obt, obligations, movements)
    published_obligations = [row for row in obligations.to_pylist() if row["ANIO_FISCAL"] in years]
    grains = {key(row) for row in published_obligations}
    dates = {row["FECHA_EMISION_DECLARADA"].date() for row in published_obligations}
    dates.update(row["FECHA_EVENTO"].date() for row in movements.to_pylist() if key(row) in grains)
    contexts = {(row["ZONA_SIMULADA"], row["USO_PREDIO"], row["CANAL_NOTIFICACION"])
                for row in published_obligations}
    expected_dimensions = {"DIM_FECHA": len(dates), "DIM_CONTEXTO_SINTETICO": len(contexts)}
    require(expected_dimensions == actual["dimensiones"], "DIMENSIONES_DIVERGENTES")
    result = {"cohortes": years, "filas": len(actual_obt), "columnas": len(actual_obt.column_names),
              "diferencias_por_clave": 0, "huella_v1": expected, "linaje_y_huellas_2019_intactos": True,
              "dimensiones_esperadas_y_observadas": expected_dimensions, "regla_temporal": temporal_summary}
    if years == YEARS:
        positions = {key(row): i for i, row in enumerate(actual_obt.to_pylist())}
        historical_order = actual_obt.take([positions[key(row)] for row in reference.to_pylist()])
        folds = check_partitions(historical_order, expected)
        result["manifiesto_v1"] = manifest["hashes"]
        result["particiones_temporales"] = {"desarrollo": 9510, "embargo": 490, "holdout": 2000, "folds": folds}
    return result


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("evidencia", type=Path)
    parser.add_argument("base_2019", type=Path)
    args = parser.parse_args()
    print(json.dumps(check(args.evidencia, args.base_2019), ensure_ascii=False, indent=2))
