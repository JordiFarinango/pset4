"""Carga verificable del snapshot Snowflake y de las particiones congeladas."""
import json

import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc

from src.contrato_datos import (
    ROOT, SOURCE, file_hash, historical_fingerprint, read_typed, require, typed_hash,
    verified_file, verified_population,
)
from tests.acceptance import check_partitions
from tests.reconciliar_aceptacion import temporal

EVIDENCE = ROOT / "docs/evidencia/fase_3_1"
KEY = ["LOTE_ID", "OBLIGACION_ID"]
TABLE = "PSET4_SINTETICO.OBT.OBT_PREDIAL"
TARGET = "TARGET_NO_PAGADA_90D"


def save_evidence(filename, payload):
    (EVIDENCE / filename).write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )


def load_snapshot(directory=EVIDENCE):
    receipt = json.loads((directory / "lectura-snowflake.json").read_text(encoding="utf-8"))
    snapshot = directory / "obt-snowflake.parquet"
    require(receipt["origen"] == "snowflake" and receipt["tabla"] == TABLE
            and receipt["rol"] == "PSET4_ETL_ROLE" and receipt["usuario"] == "PSET4_ETL_USER", "ORIGEN_ANALITICO")
    statements = receipt["auditoria"]
    select_ids = {entry["query_id"] for entry in statements if entry["operacion"] == "SELECT"}
    require({receipt["query_id"], receipt["query_id_ledger"]} <= select_ids
            and all(entry["estado"] == "ok" and entry["operacion"] in {"SELECT", "USE", "DESCRIBE"}
                    for entry in statements), "AUDITORIA_LECTURA")
    require(file_hash(snapshot) == receipt["sha256_parquet"], "BYTES_SNAPSHOT")
    table = read_typed("obt", snapshot)
    manifest = json.loads(verified_file(SOURCE / "manifest.json").read_text(encoding="utf-8"))
    require(typed_hash("obt", table) == receipt["huella_tipificada"]
            and historical_fingerprint("obt", table) == receipt["huella_canonica_v1"]
            == manifest["hashes"]["obt"], "HUELLA_ANALITICA")
    frame = table.to_pandas()
    require(table.column_names == receipt["columnas"] and frame.shape == (12000, 20)
            and not frame.duplicated(KEY).any() and frame.OBLIGACION_ID.is_unique
            and frame[TARGET].value_counts().to_dict() == {1: 6865, 0: 5135}
            and frame.ANIO_FISCAL.value_counts().to_dict() == dict.fromkeys(range(2019, 2025), 2000),
            "CONTEOS_ANALITICOS")
    return table, frame, receipt


def validate_temporal_population(table, receipt, *, save_report=True):
    """Restaura la posición histórica por clave desde el registro original de emisiones."""
    _, obligations, movements = verified_population()
    reference_keys = obligations["OBLIGACION_ID"].combine_chunks()
    positions = pc.index_in(reference_keys, value_set=table["OBLIGACION_ID"].combine_chunks())
    require(len(positions) == len(table) and not positions.null_count, "ORDEN_HISTORICO")
    ordered = table.take(positions)
    require(pa.table({key: ordered[key] for key in KEY}).equals(
        pa.table({key: obligations[key] for key in KEY})), "CLAVES_HISTORICAS")
    sizes = check_partitions(ordered, receipt["huella_canonica_v1"])
    metadata_file = verified_file(SOURCE / "partitions.json")
    metadata = json.loads(metadata_file.read_text(encoding="utf-8"))
    frame = ordered.to_pandas()
    development = frame.iloc[metadata["train_indices"]].reset_index(drop=True)
    folds = []
    for year, fold, (n_train, n_valid) in zip(range(2021, 2024), metadata["folds"], sizes):
        train = development.iloc[fold["train"]]
        validation = development.iloc[fold["validation"]]
        folds.append({"validacion": year, "n_train": n_train, "n_validacion": n_valid,
                      "ultima_etiqueta_train_utc": train.LABEL_AVAILABLE_AT.max().isoformat(),
                      "primera_emision_validacion_utc": validation.FECHA_EMISION_DECLARADA.min().isoformat(),
                      "ultima_emision_validacion_utc": validation.FECHA_EMISION_DECLARADA.max().isoformat()})
    report = {"query_id": receipt["query_id"], "particiones_sha256": file_hash(metadata_file),
              "orden": "claves del Parquet original de obligaciones verificadas por hash",
              "huella_canonica_v1": receipt["huella_canonica_v1"], "corte_utc": "2024-01-01T00:00:00Z",
              "desarrollo": len(development), "holdout_historico": len(metadata["holdout_indices"]),
              "embargo": len(frame) - len(development) - len(metadata["holdout_indices"]),
              "folds": folds, "igualdad_de_indices_claves_y_folds": True,
              "regla_dias_90_y_91_por_cohorte": temporal(ordered, obligations, movements)}
    if save_report:
        save_evidence("particiones.json", report)
    return development, metadata["folds"], report
