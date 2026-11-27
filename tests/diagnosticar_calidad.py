"""Diagnóstico reproducible a partir de la fuente congelada y la OBT ya relecturada."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
from pathlib import Path

from src.contrato_datos import CONTRACT, OBSERVATION_END, ROOT, fields, read_typed, verified_population
from tests.reconciliar_aceptacion import check


def grain(row):
    return row["LOTE_ID"], row["OBLIGACION_ID"]


def profile(kind, table):
    return {
        "filas": len(table),
        "nulos": {col: table[col].null_count for col in table.column_names if table[col].null_count},
        "nulos_obligatorios": sum(table[col].null_count for col, _, nullable in fields(kind) if not nullable),
        "columnas": len(table.column_names),
        "decimales_invalidos": {
            col: sum(not value.is_finite() or abs(value) >= 10**14 or value != value.quantize(Decimal("0.01"))
                     for value in table[col].to_pylist() if value is not None)
            for col, dtype, _ in fields(kind) if dtype == "decimal"
        },
    }


def diagnose(evidence, baseline):
    acceptance = check(evidence, baseline)
    manifest, obligations, movements = verified_population()
    obt = read_typed("obt", evidence / "obt-snowflake.parquet")
    ledger = json.loads((evidence / "resultado.json").read_text(encoding="utf-8"))
    o, m, wide = (table.to_pylist() for table in (obligations, movements, obt))
    by_key = {grain(row): row for row in o}
    events = defaultdict(list)
    for row in m:
        events[grain(row)].append(row)

    balances, invalid_events = Counter(), Counter()
    for key, rows in events.items():
        if key not in by_key:
            invalid_events["huerfanos"] += len(rows)
            continue
        parent = by_key[key]
        emitted = parent["FECHA_EMISION_DECLARADA"]
        total = parent["TOTAL_CENT"]
        accumulated = 0
        for row in sorted(rows, key=lambda item: (item["FECHA_EVENTO"], -item["IMPORTE_CENT"], item["MOVIMIENTO_ID"])):
            date, value, kind = (row[col] for col in ("FECHA_EVENTO", "IMPORTE_CENT", "TIPO_EVENTO"))
            invalid_events["ventana_invalida"] += not emitted < date <= min(emitted + timedelta(days=365), OBSERVATION_END)
            invalid_events["signo_invalido"] += kind not in CONTRACT["categories"]["TIPO_EVENTO"] or (
                (value > 0) - (value < 0) != {"PAGO": 1, "REVERSO": -1, "ADMINISTRATIVO": 0}[kind])
            accumulated += value
            invalid_events["saldo_acumulado_fuera_de_rango"] += not 0 <= accumulated <= total
            balances["eventos_despues_del_dia_90"] += date > emitted + timedelta(days=90)
    clocks = (row[col] for table, columns in ((o, ("FECHA_EMISION_DECLARADA",)), (m, ("FECHA_EVENTO",)),
              (wide, ("FECHA_EMISION_DECLARADA", "LABEL_AVAILABLE_AT"))) for row in table for col in columns)
    outside_midnight = sum(value.utcoffset() != timedelta(0) or value != value.replace(
        hour=0, minute=0, second=0, microsecond=0) for value in clocks)
    totals = {
        "suma_total_cent_fuente": sum(row["TOTAL_CENT"] for row in o),
        "suma_total_cent_obt": sum(row["TOTAL_CENT"] for row in wide),
        "suma_pagado_90_cent": sum(row["PAGADO_90_CENT"] for row in wide),
        "suma_saldo_90_cent": sum(row["SALDO_90_CENT"] for row in wide),
        "suma_n_movimientos": sum(row["N_MOVIMIENTOS"] for row in wide),
    }
    if totals["suma_total_cent_fuente"] != totals["suma_total_cent_obt"] or totals["suma_total_cent_obt"] != (
        totals["suma_pagado_90_cent"] + totals["suma_saldo_90_cent"]
    ) or totals["suma_n_movimientos"] != len(m):
        raise ValueError("Conciliación de centavos o movimientos divergente")
    return {
        "calculado_en_utc": datetime.now(timezone.utc).isoformat(),
        "insumos": {"fuente": "data/synthetic_v1", "obt": str(evidence.relative_to(ROOT) / "obt-snowflake.parquet")},
        "completitud_y_precision": {"obligaciones": profile("obligaciones", obligations),
                                    "movimientos": profile("movimientos", movements), "obt": profile("obt", obt)},
        "claves": {"obligaciones_distintas": len(by_key),
                   "movimientos_distintos_pk_raw": len({(*grain(row), row["MOVIMIENTO_ID"]) for row in m}),
                   "movimientos_distintos_clave_gold": len({(row["LOTE_ID"], row["MOVIMIENTO_ID"]) for row in m}),
                   "obligaciones_con_movimientos": len(events), "obligaciones_sin_movimientos": len(by_key.keys()-events.keys()),
                   "obt_distintas": len({grain(row) for row in wide})},
        "integridad_y_tiempo": {k: invalid_events[k] for k in ("huerfanos", "ventana_invalida", "signo_invalido",
                                                             "saldo_acumulado_fuera_de_rango")}
        | {"timestamps_fuera_de_medianoche_utc": outside_midnight,
           "emisiones_fuera_del_anio_fiscal": sum(row["FECHA_EMISION_DECLARADA"].year != row["ANIO_FISCAL"] for row in o),
           "eventos_por_tipo": dict(Counter(row["TIPO_EVENTO"] for row in m)), **balances},
        "consistencia_y_saldos": {**totals, "obligaciones_diferencia_centavos": sum(
            row["TOTAL_CENT"] != row["TOTAL_OBLIGACION_DECLARADO"] * 100 for row in o),
            "capas_totales_relecturadas": ledger["capas_totales"], "dimensiones_relecturadas": ledger["dimensiones"],
            "huellas_canonicas": manifest["hashes"]},
        "clases_obt": dict(Counter(str(row["TARGET_NO_PAGADA_90D"]) for row in wide)),
        "reconciliacion_temporal_y_particiones": acceptance,
    }


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    default = ROOT / "docs/evidencia/fase_2_4"
    parser.add_argument("--evidencia", type=Path, default=default / "poblacion-final")
    parser.add_argument("--base", type=Path, default=default / "preflight-2019")
    args = parser.parse_args()
    print(json.dumps(diagnose(args.evidencia.resolve(), args.base.resolve()), ensure_ascii=False, indent=2))
