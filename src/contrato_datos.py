"""Validación del Parquet histórico y contrato físico del puente."""
from collections import Counter
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal
from hashlib import file_digest, sha256
import json
from pathlib import Path
import re

import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from .datos import dataset_fingerprint

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data/synthetic_v1"
CONTRACT = json.loads((ROOT / "config/contrato_v1.json").read_text(encoding="utf-8"))
TYPES = {"text": pa.string(), "int": pa.int64(), "decimal": pa.decimal128(16, 2),
         "utc": pa.timestamp("us", tz="UTC")}
SOURCE_LOT = "e614c2aa-fa87-553b-940f-9fdd6a5278a4"
YEARS = tuple(range(2019, 2025))
OBSERVATION_END = datetime(2025, 12, 31, tzinfo=timezone.utc)
CENT = Decimal("0.01")
ID = re.compile(r"[a-f0-9]{64}")
CONFIG_SHA = "config/generacion_v1.json"


class InvalidData(ValueError):
    pass


def require(ok, code):
    if not ok:
        raise InvalidData(code)


def fields(kind):
    if kind == "obt":
        return CONTRACT["obligaciones"] + CONTRACT["obt_derivadas"]
    return CONTRACT[kind]


def schema(kind):
    return pa.schema([pa.field(name, TYPES[dtype], nullable)
                      for name, dtype, nullable in fields(kind)])


def file_hash(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def verified_file(path):
    hashes = json.loads((ROOT / "config/procedencia_v2.json").read_text(encoding="utf-8"))
    relative = path.relative_to(ROOT).as_posix()
    require(file_hash(path) == hashes[relative]["sha256"], "SHA256_ARCHIVO")
    return path


def as_table(kind, rows, *, historical=False):
    """El redondeo encubierto se rechaza. Solo el lector histórico admite double."""
    records = []
    expected = schema(kind)
    categories = CONTRACT["categories"]
    for row in rows:
        require(list(row) == expected.names, "ORDEN_COLUMNAS")
        normalized = dict(row)
        for name, dtype, nullable in fields(kind):
            value = row[name]
            if value is None:
                require(nullable, "NULO_NO_PERMITIDO")
                continue
            if dtype == "utc":
                require(isinstance(value, datetime) and value.utcoffset() is not None,
                        "TIMESTAMP_SIN_ZONA")
                value = value.astimezone(timezone.utc)
                require(value.time() == time.min, "TIMESTAMP_NO_MEDIANOCHE_UTC")
            elif dtype == "decimal":
                require(isinstance(value, Decimal) or (historical and isinstance(value, float)),
                        "TIPO_DECIMAL")
                value = Decimal(str(value))
                require(value.is_finite() and abs(value) < 10**14 and value == value.quantize(CENT),
                        "PRECISION_DECIMAL")
                value = value.quantize(CENT)
            elif dtype == "int":
                require(type(value) is int or (isinstance(value, Decimal)
                        and value.is_finite() and value == value.to_integral_value()), "TIPO_ENTERO")
                value = int(value)
                require(-(2**63) <= value < 2**63, "RANGO_INT64")
            elif dtype == "text":
                require(type(value) is str and bool(value), "TIPO_TEXTO")
            if name in categories:
                require(value in categories[name], "CATEGORIA")
            normalized[name] = value
        records.append(normalized)
    return pa.Table.from_pylist(records, schema=expected)


def typed_hash(kind, table):
    """Huellas del puente con columnas tipadas y filas ordenadas por clave."""
    require(table.schema == schema(kind), "ESQUEMA_PUENTE")
    header = [CONTRACT["version"], kind, fields(kind)]
    digest = sha256(json.dumps(header, separators=(",", ":")).encode())
    keys = CONTRACT["keys"][kind]
    for row in sorted(table.to_pylist(), key=lambda row: tuple(row[key] for key in keys)):
        values = [str(v) if isinstance(v, Decimal) else
                  v.isoformat(timespec="microseconds") if isinstance(v, datetime) else v
                  for v in row.values()]
        digest.update(b"\n" + json.dumps(values, ensure_ascii=False, separators=(",", ":")).encode())
    return digest.hexdigest()


def read_typed(kind, path):
    table = pq.read_table(path).replace_schema_metadata(None)
    expected = schema(kind)
    require(table.schema.names == expected.names and table.schema.types == expected.types,
            "TIPOS_PARQUET_PUENTE")
    return as_table(kind, table.to_pylist())


def read_historical(kind, path, manifest):
    table = pq.read_table(verified_file(path))
    require(dataset_fingerprint(table.to_pandas()) == manifest["hashes"][kind], "HUELLA_PSET3")
    return as_table(kind, table.to_pylist(), historical=True)


def historical_fingerprint(kind, table):
    """Restituye los dtypes del algoritmo v1 para el cotejo de aceptación."""
    frame = table.to_pandas()
    for name, dtype, nullable in fields(kind):
        if dtype == "decimal":
            frame[name] = frame[name].astype("float64")
        elif dtype == "text":
            frame[name] = frame[name].astype("str")
        elif dtype == "int" and nullable:
            frame[name] = pd.array(table[name].to_pylist(), dtype="Int64")
    return dataset_fingerprint(frame)


def verify_source(obligations, movements):
    index = {}
    cohorts = Counter()
    for row in obligations.to_pylist():
        lot, oid = row["LOTE_ID"], row["OBLIGACION_ID"]
        year = row["ANIO_FISCAL"]
        issued = row["FECHA_EMISION_DECLARADA"]
        require(lot == SOURCE_LOT and ID.fullmatch(oid) and (lot, oid) not in index, "CLAVE_OBLIGACION")
        require(row["DATA_CLASSIFICATION"] == CONTRACT["classification"]
                and row["GENERATOR_VERSION"] == CONTRACT["generator"], "ORIGEN_SYNTHETIC")
        require(year in YEARS and year == issued.year, "COHORTE_EMISION")
        require(row["TOTAL_CENT"] > 0 and row["TOTAL_OBLIGACION_DECLARADO"] * 100 == row["TOTAL_CENT"]
                and 0 < row["IMPORTE_PRINCIPAL"] <= row["TOTAL_OBLIGACION_DECLARADO"]
                and row["AVALUO_SIMULADO"] > 0 and (row["AREA_M2"] is None or row["AREA_M2"] > 0),
                "IMPORTE_OBLIGACION")
        index[lot, oid] = issued, row["TOTAL_CENT"]
        cohorts[year] += 1
    seen = set()
    counts = Counter()
    running = Counter()
    ordered = sorted(movements.to_pylist(), key=lambda m: (
        m["LOTE_ID"], m["OBLIGACION_ID"], m["FECHA_EVENTO"], -m["IMPORTE_CENT"], m["MOVIMIENTO_ID"]))
    for row in ordered:
        key = row["LOTE_ID"], row["OBLIGACION_ID"]
        mid, date = row["MOVIMIENTO_ID"], row["FECHA_EVENTO"]
        cents, kind = row["IMPORTE_CENT"], row["TIPO_EVENTO"]
        require(key in index and ID.fullmatch(mid) and (key[0], mid) not in seen, "CLAVE_MOVIMIENTO")
        seen.add((key[0], mid))
        issued, total = index[key]
        require(issued < date <= min(OBSERVATION_END, issued + timedelta(days=365)), "VENTANA_EVENTO")
        require({"PAGO": cents > 0, "REVERSO": cents < 0, "ADMINISTRATIVO": cents == 0}[kind],
                "SIGNO_EVENTO")
        running[key] += cents
        require(0 <= running[key] <= total, "SALDO_ACUMULADO")
        counts[kind] += 1
    return cohorts, counts


def verified_population():
    manifest = json.loads(verified_file(SOURCE / "manifest.json").read_text(encoding="utf-8"))
    config = json.loads(verified_file(ROOT / CONFIG_SHA).read_text(encoding="utf-8"))
    require(manifest["config"] == config and manifest["lote_ids"] == [SOURCE_LOT]
            and manifest["fingerprint_version"] == "pset3-fingerprint-v1"
            and config["seed"] == 20261117 and config["observation_end"] == OBSERVATION_END.date().isoformat(),
            "MANIFIESTO_GENERADOR")
    obligations = read_historical("obligaciones", SOURCE / "obligaciones.parquet", manifest)
    movements = read_historical("movimientos", SOURCE / "movimientos.parquet", manifest)
    cohorts, counts = verify_source(obligations, movements)
    require(cohorts == dict.fromkeys(YEARS, 2000) and len(movements) == 18988
            and counts == manifest["quality"]["event_types"]
            and {column: obligations[column].null_count for column in obligations.column_names}
            == manifest["quality"]["missing"], "PERFIL_HISTORICO")
    return manifest, obligations, movements


def source_partition(year):
    require(type(year) is int and year in YEARS, "COHORTE_INVALIDA")
    manifest, all_obligations, all_movements = verified_population()
    obligations = all_obligations.filter(pc.equal(all_obligations["ANIO_FISCAL"], year))
    movements = all_movements.filter(pc.is_in(all_movements["OBLIGACION_ID"],
                                              value_set=obligations["OBLIGACION_ID"].combine_chunks()))
    identity = [CONTRACT["version"], CONTRACT["generator"], SOURCE_LOT,
                manifest["hashes"]["obligaciones"], manifest["hashes"]["movimientos"],
                f"{year}-01-01", f"{year+1}-01-01", OBSERVATION_END.date().isoformat()]
    partition_id = sha256(json.dumps(identity, separators=(",", ":")).encode()).hexdigest()
    return partition_id, obligations, movements
