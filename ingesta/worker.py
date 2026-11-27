"""Etapas Linux de validación, carga, dbt, exportación y publicación."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import sleep

import pyarrow as pa
import pyarrow.parquet as pq

from infra.exchange import GOLD, SPARK_OUT, atomic_json, digest_file, location, read_json
from infra.runner import RunnerError, run_process, serve
from src.contrato_datos import (
    InvalidData, OBSERVATION_END, ROOT, SOURCE_LOT, require, read_typed, schema, source_partition, typed_hash,
)
from src.sinteticos import label_from_events
from . import snowflake_io as sf

CONTEXT = {"ZONA_SIMULADA", "USO_PREDIO", "CANAL_NOTIFICACION"}


def enabled(mode, year):
    require(mode == "cargar" and os.environ.get("PSET4_ENABLE_SNOWFLAKE") == "1",
            "ESCRITURA_SNOWFLAKE_DESHABILITADA")
    allowed_years = os.environ.get("PSET4_WRITE_COHORTS", "").split(",")
    require(str(year) in allowed_years, "COHORTE_SIN_AUTORIZACION_DE_ESCRITURA")
    return sf.load_destination()


def source_details(year):
    partition, obligations, movements = source_partition(year)
    expected = (partition, typed_hash("obligaciones", obligations), typed_hash("movimientos", movements),
                len(obligations), len(movements))
    return expected, obligations, movements


def retry_serialization(operation):
    from snowflake.connector.errors import Error

    for attempt in range(3):
        try:
            return operation()
        except Error as exc:
            # Una transacción abortada por serialización se abre de nuevo y consulta el ledger.
            if exc.sqlstate != "40001" or attempt == 2:
                raise
            sleep(2 ** attempt)


def raw(execution, year, mode):
    expected, obligations, movements = source_details(year)
    receipt = dict(zip(("particion", "huella_obligaciones", "huella_movimientos",
                        "filas_obligaciones", "filas_movimientos"), expected))
    if mode == "validar":
        return {**receipt, "estado": "FUENTE_VERIFICADA"}
    destination = enabled(mode, year)
    path = location(GOLD, execution, year) / "evidencia" / "raw-queries.json"

    with sf.query_evidence(path) as audit:
        def write():
            with sf.connection(destination, execution, audit=audit) as cursor:
                return sf.promote_raw(cursor, year, execution, expected[0], obligations, movements)

        reused = retry_serialization(write)
    return {**receipt, "estado": "RAW_CONFIRMADO", "reutilizado": reused}


def dbt_build(destination, execution, evidence):
    # Solo el proceso dbt recibe los valores de sesión correspondientes a su perfil.
    password = sf.key_password()
    environment = {
        **os.environ,
        "PSET4_DBT_ACCOUNT": destination.account,
        "PSET4_DBT_QUERY_TAG": f"pset4:{execution}:dbt",
        "DBT_ENV_SECRET_PRIVATE_KEY_PATH": str(sf.SECRETS / "private_key.p8"),
        "DBT_ENV_SECRET_PRIVATE_KEY_PASSPHRASE": password,
        "DBT_SEND_ANONYMOUS_USAGE_STATS": "false",
    }
    evidence.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as work:
        work_path = Path(work)
        try:
            result = run_process([
                "dbt", "build", "--project-dir", str(ROOT / "dbt"), "--profiles-dir", str(ROOT / "dbt"),
                "--target-path", work, "--log-path", work, "--no-partial-parse",
            ], 305, environment=environment, log=work_path / "consola.log")
        finally:
            for name in ("manifest.json", "run_results.json", "dbt.log", "consola.log"):
                source = work_path / name
                if source.is_file():
                    (evidence / name).write_bytes(source.read_bytes().replace(password.encode(), b"[REDACTADO]"))
        report_path = work_path / "run_results.json"
        require(result == 0 and report_path.is_file() and (work_path / "manifest.json").is_file(),
                "DBT_BUILD_FALLIDO")
        results = read_json(report_path)["results"]
        require(results and all(result["status"] in ("success", "pass") for result in results),
                "DBT_RESULTADOS")
        return {result["unique_id"]: result["status"] for result in results}


def export_gold(cursor, year, *, database=sf.DB):
    require(database in {sf.DB, 'PSET4_VALIDACION_AISLADA'}, 'GOLD_DESTINO_NO_AUTORIZADO')
    fields = ", ".join(f"{'c' if n in CONTEXT else 'o'}.{n}" for n in schema("obligaciones").names)
    prefix = f"{database}.GOLD"
    obligations = sf.select_table(cursor, "obligaciones", f"""
        SELECT {fields}
        FROM {prefix}.FCT_OBLIGACIONES o
        JOIN {prefix}.DIM_CONTEXTO_SINTETICO c ON o.CONTEXTO_KEY=c.CONTEXTO_KEY
        JOIN {prefix}.DIM_FECHA d ON o.FECHA_EMISION_KEY=d.FECHA_KEY
        WHERE o.LOTE_ID=? AND o.ANIO_FISCAL=?
    """, (SOURCE_LOT, year))
    fields = ", ".join(f"m.{n}" for n in schema("movimientos").names)
    movements = sf.select_table(cursor, "movimientos", f"""
        SELECT {fields}
        FROM {prefix}.FCT_MOVIMIENTOS m
        JOIN {prefix}.FCT_OBLIGACIONES o ON m.LOTE_ID=o.LOTE_ID AND m.OBLIGACION_ID=o.OBLIGACION_ID
        JOIN {prefix}.DIM_FECHA d ON m.FECHA_EVENTO_KEY=d.FECHA_KEY
        WHERE o.LOTE_ID=? AND o.ANIO_FISCAL=?
    """, (SOURCE_LOT, year))
    return obligations, movements


def dbt_export(execution, year, mode):
    destination = enabled(mode, year)
    expected, _, _ = source_details(year)
    path = location(GOLD, execution, year)
    evidence = path / "evidencia"
    with sf.query_evidence(evidence / "dbt-gold-queries.json") as audit:
        with sf.connection(destination, execution, audit=audit) as cursor:
            sf.reconcile_raw(cursor, year, expected)
        dbt = dbt_build(destination, execution, evidence / "dbt")
        with sf.connection(destination, execution, audit=audit) as cursor:
            obligations, movements = export_gold(cursor, year)
    artifacts = {}
    with TemporaryDirectory(dir=path) as temporary:
        for kind, table, expected_hash in zip(("obligaciones", "movimientos"),
                                               (obligations, movements), expected[1:3]):
            require(typed_hash(kind, table) == expected_hash, "PARIDAD_GOLD_RAW")
            filename = kind + ".parquet"
            temp_file = Path(temporary) / filename
            pq.write_table(table, temp_file, compression=None)
            temp_file.replace(path / filename)
            artifacts[kind] = digest_file(path / filename)
    receipt = {"ejecucion": execution, "cohorte": year, "particion": expected[0],
               "filas_obligaciones": len(obligations), "filas_movimientos": len(movements),
               "archivos": artifacts}
    atomic_json(path / "gold.json", receipt)
    return {**receipt, "dbt": dbt}


def verify_obt(table, obligations, movements):
    historical_check = label_from_events(obligations.to_pandas(), movements.to_pandas(),
                                         OBSERVATION_END.date().isoformat())
    expected = pa.Table.from_pandas(historical_check, schema=schema("obt"), preserve_index=False)
    require(typed_hash("obt", table) == typed_hash("obt", expected), "PARIDAD_OBT_REGLA_HISTORICA")


def publish(execution, year, mode):
    destination = enabled(mode, year)
    expected, obligations, movements = source_details(year)
    out = location(SPARK_OUT, execution, year)
    gold_path = location(GOLD, execution, year)
    require((out / "spark.json").is_file() and (gold_path / "gold.json").is_file(), "SIN_RECIBO_SPARK")
    produced = read_json(out / "spark.json")
    output = out / "obt.parquet"
    require(produced.pop("archivo_obt") == digest_file(output)
            and produced == read_json(gold_path / "gold.json")
            and produced["particion"] == expected[0], "LINAJE_SPARK")
    table = read_typed("obt", output)
    verify_obt(table, obligations, movements)

    with sf.query_evidence(gold_path / "evidencia" / "publicar-queries.json") as audit:
        def write():
            with sf.connection(destination, execution, audit=audit) as cursor:
                return sf.promote_obt(cursor, year, execution, expected, table)

        return {"particion": expected[0], **retry_serialization(write)}


if __name__ == "__main__":
    from ingesta.verificar_snowflake import verify_window

    serve({"/raw": raw, "/dbt-export": dbt_export,
           "/publish": publish, "/verify-window": verify_window}, (RunnerError, InvalidData))
