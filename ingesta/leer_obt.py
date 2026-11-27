"""Extracción analítica de solo lectura desde el Bridge del PSet #4."""
import base64
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
import json
import os

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from ingesta import snowflake_io as sf
from src.contrato_datos import SOURCE, SOURCE_LOT, YEARS, historical_fingerprint, require, schema, typed_hash, verified_file


def extract():
    require(os.getenv("PSET4_ENABLE_SNOWFLAKE") == "0" and not os.getenv("PSET4_WRITE_COHORTS"),
            "EXTRACCION_REQUIERE_GATE_CERRADO")
    manifest = json.loads(verified_file(SOURCE / "manifest.json").read_bytes())
    destination = sf.load_destination()
    audit = []
    tag = datetime.now(timezone.utc).strftime("fase31lectura%Y%m%d%H%M%S")
    relation = sf.TABLES["obt"]
    columns = ", ".join(schema("obt").names)
    with sf.connection(destination, tag, audit=audit) as cursor:
        table = sf.select_table(cursor, "obt", f"""
            SELECT {columns} FROM {relation}
            ORDER BY LOTE_ID, FECHA_EMISION_DECLARADA, OBLIGACION_ID
        """)
        query_id = cursor.sfqid
        cohorts = Counter(table["ANIO_FISCAL"].to_pylist())
        classes = Counter(table["TARGET_NO_PAGADA_90D"].to_pylist())
        keys = {(lot, oid) for lot, oid in zip(table["LOTE_ID"].to_pylist(), table["OBLIGACION_ID"].to_pylist())}
        require(len(table) == len(keys) == 12000 and cohorts == dict.fromkeys(YEARS, 2000)
                and classes == {0: 5135, 1: 6865} and set(table["LOTE_ID"].to_pylist()) == {SOURCE_LOT},
                "POBLACION_ANALITICA_DIVERGENTE")
        canon = historical_fingerprint("obt", table)
        require(canon == manifest["hashes"]["obt"], "HUELLA_CANONICA_DIVERGENTE")
        cursor.execute(f"""
            SELECT LOTE_ID, ANIO_FISCAL, PARTITION_ID, RAW_EXECUTION, OBT_EXECUTION,
                   TO_VARCHAR(RAW_AT), TO_VARCHAR(OBT_AT), OBT_ROWS, OBT_SHA, OBT_PSET3_SHA
            FROM {sf.LEDGER} ORDER BY ANIO_FISCAL
        """)
        ledger_query_id = cursor.sfqid
        lineage = [dict(zip(("lote", "cohorte", "particion", "ejecucion_raw", "ejecucion_obt", "raw_at_utc",
                             "obt_at_utc", "filas", "huella_tipificada", "huella_canonica_v1"), row))
                   for row in cursor.fetchall()]
        require([row["cohorte"] for row in lineage] == list(YEARS), "LEDGER_INCOMPLETO")
        for record in lineage:
            period = table.filter(pc.equal(table["ANIO_FISCAL"], record["cohorte"]))
            require(record["lote"] == SOURCE_LOT and all(record.values()) and len(period) == record["filas"]
                    and typed_hash("obt", period) == record["huella_tipificada"]
                    and historical_fingerprint("obt", period) == record["huella_canonica_v1"],
                    "LEDGER_OBT_DIVERGENTE")
    require(all(row["operacion"] in {"SELECT", "USE", "DESCRIBE"} and row["estado"] == "ok" for row in audit),
            "AUDITORIA_LECTURA_INVALIDA")
    output = pa.BufferOutputStream()
    pq.write_table(table, output, compression=None)
    parquet = output.getvalue().to_pybytes()
    return {
        "evidencia": {"origen": "snowflake", "tabla": relation, "rol": sf.ROLE, "usuario": sf.USER,
                      "extraido_en_utc": datetime.now(timezone.utc).isoformat(), "query_id": query_id,
                      "query_id_ledger": ledger_query_id, "query_tag": f"pset4:{tag}", "filas": len(table),
                      "columnas": table.column_names, "claves_unicas": len(keys), "cohortes": dict(cohorts),
                      "clases": dict(classes), "huella_canonica_v1": canon,
                      "huella_tipificada": typed_hash("obt", table), "sha256_parquet": sha256(parquet).hexdigest(),
                      "linaje": lineage, "auditoria": audit},
        "parquet": base64.b64encode(parquet).decode("ascii"),
    }


if __name__ == "__main__":
    try:
        print(json.dumps(extract()))
    except Exception as exc:
        # El recibo de error excluye SQL, parámetros, trazas y datos de autenticación.
        print(json.dumps({"error": type(exc).__name__, "control": str(exc) if type(exc).__name__ == "InvalidData" else None,
                          "errno": getattr(exc, "errno", None), "query_id": getattr(exc, "sfqid", None),
                          "sqlstate": getattr(exc, "sqlstate", None)}))
