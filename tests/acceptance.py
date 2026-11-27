"""Verifica la copia histórica y, cuando exista, la reconstrucción independiente."""
from argparse import ArgumentParser
from datetime import datetime, timezone
import json
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc

from src.contrato_datos import (
    ROOT, SOURCE, fields, historical_fingerprint, read_historical, read_typed,
    require, typed_hash, verified_file, verified_population,
)

REFERENCE = ROOT / "tests/fixtures/obt_pset3.parquet"


def check_partitions(reference, reference_hash):
    metadata = json.loads(verified_file(SOURCE / "partitions.json").read_text(encoding="utf-8"))
    require(metadata["fingerprint"] == reference_hash and metadata["seed"] == 20261117, "PARTICIONES_ORIGEN")
    rows = reference.to_pylist()
    years = [datetime(year, 1, 1, tzinfo=timezone.utc) for year in range(2021, 2025)]
    cutoff = years[-1]
    emitted = "FECHA_EMISION_DECLARADA"
    labelled = "LABEL_AVAILABLE_AT"
    train = [i for i, row in enumerate(rows) if row[emitted] < cutoff and row[labelled] < cutoff]
    holdout = [i for i, row in enumerate(rows) if row[emitted] >= cutoff]
    require((len(train), len(holdout), len(rows) - len(train) - len(holdout)) == (9510, 2000, 490),
            "TAMANOS_PARTICIONES")
    require(train == metadata["train_indices"] and holdout == metadata["holdout_indices"]
            and [rows[i]["OBLIGACION_ID"] for i in train] == metadata["development_keys"]
            and [rows[i]["OBLIGACION_ID"] for i in holdout] == metadata["holdout_keys"], "CLAVES_PARTICIONES")
    folds = []
    for start, end in zip(years, years[1:]):
        folds.append({
            "train": [j for j, i in enumerate(train) if rows[i][emitted] < start and rows[i][labelled] < start],
            "validation": [j for j, i in enumerate(train) if start <= rows[i][emitted] < end],
        })
    require(folds == metadata["folds"], "EMBARGO_FOLDS")
    return [(len(fold["train"]), len(fold["validation"])) for fold in folds]


def compare_obt(candidate, reference, historical_sha):
    keys = [("LOTE_ID", "ascending"), ("OBLIGACION_ID", "ascending")]
    if not candidate.sort_by(keys).equals(reference.sort_by(keys)):
        by_key = []
        for table in (candidate, reference):
            by_key.append({(row["LOTE_ID"], row["OBLIGACION_ID"]): row for row in table.to_pylist()})
        actual, expected = by_key
        deltas = {name: sum(actual[key][name] != expected[key][name] for key in actual.keys() & expected.keys())
                  for name in reference.column_names}
        require(False, json.dumps({
            "error": "PARIDAD_OBT_POR_CLAVE",
            "faltantes": len(expected.keys() - actual.keys()),
            "sobrantes": len(actual.keys() - expected.keys()),
            "duplicados": len(candidate) - len(actual),
            "diferencias_por_columna": {name: count for name, count in deltas.items() if count},
        }))
    require(historical_fingerprint("obt", candidate) == historical_sha, "PARIDAD_HUELLA_HISTORICA")


def check(paths, year=None):
    manifest, obligations, movements = verified_population()
    reference = read_historical("obt", REFERENCE, manifest)
    expected = manifest["hashes"]["obt"]
    require(historical_fingerprint("obt", reference) == expected, "NORMALIZACION_HISTORICA")
    folds = check_partitions(reference, expected)
    print(f"Fuente: {len(obligations)} obligaciones/{len(movements)} movimientos. "
          f"Referencia: {len(reference)} filas × {len(fields('obt'))} columnas. Folds: {folds}.")
    print("Huellas v1:", json.dumps(manifest["hashes"]))
    print("Puente tipado (población):", typed_hash("obligaciones", obligations), typed_hash("movimientos", movements))
    if paths:
        if year is not None:
            reference = reference.filter(pc.equal(reference["ANIO_FISCAL"], year))
            expected = historical_fingerprint("obt", reference)
        candidate = pa.concat_tables([read_typed("obt", file) for file in paths])
        compare_obt(candidate, reference, expected)
        print(json.dumps({"paridad_por_clave": True, "cohorte": year, "filas": len(candidate),
                          "columnas": len(candidate.column_names), "diferencias": 0,
                          "huella_historica_v1": expected, "huella_tipificada": typed_hash("obt", candidate)}))


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--produced", nargs="+", default=[], type=Path)
    parser.add_argument("--cohort", type=int, choices=range(2019, 2025))
    args = parser.parse_args()
    check(args.produced, args.cohort)
