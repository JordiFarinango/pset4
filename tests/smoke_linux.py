"""Fixture pequeño para comprobar el viaje Bridge → Spark → Bridge sin Snowflake."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
import argparse
import json
import re

import pyarrow.parquet as pq

from src.contrato_datos import as_table, read_typed, schema, typed_hash


def fixtures():
    keys = schema("obligaciones").names
    emitted = datetime(2024, 1, 1, tzinfo=timezone.utc)
    lot = "pset4-fixture-local"
    obligations = [
        (lot, "fixture-a", 2024, emitted, 4575, Decimal("42.25"), Decimal("45.75"),
         Decimal("50000.25"), Decimal("21.25"), "Z1", "RESIDENCIAL", "DIGITAL",
         30, "SYNTHETIC", "mc-eventos-v1"),
        (lot, "fixture-b", 2025, datetime(2025, 11, 1, tzinfo=timezone.utc), 1000,
         Decimal("8.50"), Decimal("10.00"), Decimal("12000.75"), None,
         "Z2", "MIXTO", None, 45, "SYNTHETIC", "mc-eventos-v1"),
    ]
    event_keys = schema("movimientos").names
    movements = [
        (lot, "fixture-a", "evento-90", emitted + timedelta(days=90), 4575, "PAGO"),
        (lot, "fixture-a", "evento-91", emitted + timedelta(days=91), -4575, "REVERSO"),
    ]
    return (as_table("obligaciones", [dict(zip(keys, row)) for row in obligations]),
            as_table("movimientos", [dict(zip(event_keys, row)) for row in movements]))


def prepare(execution):
    gold = Path("/gold") / execution
    gold.mkdir(exist_ok=False)
    result = {}
    for kind, table in zip(("obligaciones", "movimientos"), fixtures()):
        pq.write_table(table, gold / f"{kind}.parquet", compression=None)
        result[kind] = {"filas": len(table), "sha256_tipado": typed_hash(kind, table)}
    return result


def validate(execution):
    output = Path("/spark-out") / execution / "obt"
    table = read_typed("obt", output)
    result = {row["OBLIGACION_ID"]: row for row in table.to_pylist()}
    attributes, _ = fixtures()
    actual = table.select(attributes.column_names).cast(schema("obligaciones"))
    if len(table) != 2 or typed_hash("obligaciones", actual) != typed_hash("obligaciones", attributes):
        raise ValueError("Variaron las claves, decimales, fechas UTC o nulos de emisión")
    first, second = result["fixture-a"], result["fixture-b"]
    target = "TARGET_NO_PAGADA_90D"
    label_at = "LABEL_AVAILABLE_AT"
    if (first["PAGADO_90_CENT"], first["SALDO_90_CENT"], first[target], first["N_MOVIMIENTOS"]) != (4575, 0, 0, 2):
        raise ValueError("Frontera de días 90 y 91")
    if second[target] is not None or second[label_at] != datetime(2026, 1, 31, tzinfo=timezone.utc):
        raise ValueError("Maduración de etiqueta")
    return {
        "filas": len(table),
        "columnas": len(table.column_names),
        "decimal": str(table.schema.field("TOTAL_OBLIGACION_DECLARADO").type),
        "timestamp": str(table.schema.field(label_at).type),
        "nulos": {name: table[name].null_count for name in ("AREA_M2", "CANAL_NOTIFICACION", target)},
        "dia90": first["PAGADO_90_CENT"],
        "conteo_con_dia91": first["N_MOVIMIENTOS"],
        "sha256_tipado": typed_hash("obt", table),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("prepare", "validate"))
    parser.add_argument("execution")
    args = parser.parse_args()
    if not re.fullmatch(r"smoke-[a-z0-9-]{1,32}", args.execution):
        parser.error("Se requiere un identificador local con prefijo smoke-")
    operation = prepare if args.phase == "prepare" else validate
    print(json.dumps(operation(args.execution), sort_keys=True))
