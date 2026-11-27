"""Un único destino y promociones DML con verificación de contenido."""
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from datetime import datetime
import json
from pathlib import Path
import re

from infra.exchange import atomic_json
from src.contrato_datos import (
    CONTRACT, OBSERVATION_END, SOURCE_LOT, as_table, fields, historical_fingerprint,
    require, schema, typed_hash,
)

DB = "PSET4_SINTETICO"
ROLE = "PSET4_ETL_ROLE"
WAREHOUSE = "PSET4_ETL_WH"
USER = "PSET4_ETL_USER"
LEDGER = f"{DB}.RAW.LEDGER_PARTICIONES"
TABLES = {"obligaciones": f"{DB}.RAW.OBLIGACIONES", "movimientos": f"{DB}.RAW.MOVIMIENTOS",
          "obt": f"{DB}.OBT.OBT_PREDIAL"}
SECRETS = Path("/run/pset4-snowflake")


@dataclass(frozen=True)
class Destination:
    account: str
    account_locator: str


def parse_destination(raw):
    require(isinstance(raw, dict) and set(raw) == {
        "account", "account_locator", "database", "role", "warehouse", "user", "classification"
    }, "DESTINO_INCOMPLETO")
    require((raw["database"], raw["role"], raw["warehouse"], raw["user"], raw["classification"])
            == (DB, ROLE, WAREHOUSE, USER, "SYNTHETIC"), "DESTINO_FUERA_DE_LISTA")
    identifier, locator = raw["account"], raw["account_locator"]
    require(isinstance(identifier, str) and re.fullmatch(r"[A-Z0-9_]+-[A-Z0-9_]+", identifier)
            and isinstance(locator, str) and re.fullmatch(r"[A-Z0-9]+", locator),
            "CUENTA_AMBIGUA")
    return Destination(identifier, locator)


def load_destination():
    require((SECRETS / "destino.json").is_file() and (SECRETS / "private_key.p8").is_file(),
            "CONFIGURAR_DESTINO_EXPLICITO")
    return parse_destination(json.loads((SECRETS / "destino.json").read_text(encoding="utf-8")))


def key_password():
    path = SECRETS / "passphrase"
    require(path.is_file(), "CONFIGURAR_FRASE_CLAVE")
    value = path.read_text(encoding="utf-8").rstrip("\r\n")
    require(bool(value), "CONFIGURAR_FRASE_CLAVE")
    return value


class AuditedCursor:
    """Recoge identificadores y estados sin persistir SQL ni bindings."""
    def __init__(self, cursor, entries):
        self._cursor = cursor
        self._entries = entries

    def __getattr__(self, name):
        return getattr(self._cursor, name)

    def _record(self, method, sql, arguments, options):
        if self._entries is None:
            return method(sql, *arguments, **options)
        entry = {"operacion": sql.split(maxsplit=1)[0].upper()}
        previous = self._cursor.sfqid
        try:
            result = method(sql, *arguments, **options)
            entry["estado"] = "ok"
            entry["query_id"] = self._cursor.sfqid
            return result
        except Exception as exc:
            entry["estado"] = "error"
            entry["sqlstate"] = getattr(exc, "sqlstate", None)
            entry["errno"] = getattr(exc, "errno", None)
            entry["query_id"] = getattr(exc, "sfqid", None)
            if entry["query_id"] is None and self._cursor.sfqid != previous:
                entry["query_id"] = self._cursor.sfqid
            raise
        finally:
            self._entries.append(entry)

    def execute(self, sql, *arguments, **options):
        return self._record(self._cursor.execute, sql, arguments, options)

    def executemany(self, sql, *arguments, **options):
        return self._record(self._cursor.executemany, sql, arguments, options)


@contextmanager
def query_evidence(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    entries = []
    try:
        yield entries
    finally:
        atomic_json(path, entries)


@contextmanager
def connection(destination, execution, *, audit=None):
    import snowflake.connector
    from cryptography.hazmat.primitives import serialization

    # Docker Desktop can expose Windows read-only mounts with broad POSIX modes.
    # Keep the decrypted key in memory instead of giving the driver a file path.
    key = serialization.load_pem_private_key(
        (SECRETS / "private_key.p8").read_bytes(), password=key_password().encode("utf-8"))
    private_key = key.private_bytes(serialization.Encoding.DER, serialization.PrivateFormat.PKCS8,
                                    serialization.NoEncryption())
    with snowflake.connector.connect(
        account=destination.account, user=USER, role=ROLE, warehouse=WAREHOUSE, database=DB, schema="RAW",
        authenticator="SNOWFLAKE_JWT", private_key=private_key, login_timeout=30, network_timeout=60, socket_timeout=30,
        paramstyle="qmark", session_parameters={"TIMEZONE": "UTC", "QUERY_TAG": f"pset4:{execution}",
                                                "STATEMENT_TIMEOUT_IN_SECONDS": 90,
                                                "LOCK_TIMEOUT": 20},
    ) as conn, conn.cursor() as cursor:
        cur = AuditedCursor(cursor, audit)
        cur.execute("USE SECONDARY ROLES NONE")
        cur.execute("""SELECT UPPER(CURRENT_ORGANIZATION_NAME() || '-' || CURRENT_ACCOUNT_NAME()),
                       CURRENT_ACCOUNT(), CURRENT_USER(), CURRENT_ROLE(), CURRENT_DATABASE(), CURRENT_WAREHOUSE()""")
        require(cur.fetchone() == (destination.account, destination.account_locator, USER, ROLE, DB, WAREHOUSE),
                "CONTEXTO_SNOWFLAKE_INCORRECTO")
        cur.execute(f"SELECT CLASSIFICATION, CONTRACT_VERSION FROM {DB}.RAW.CONTROL_DESTINO WHERE SLOT = 1")
        require(cur.fetchmany(2) == [(CONTRACT["classification"], CONTRACT["version"])], "MARCADOR_DESTINO")
        for kind, relation in TABLES.items():
            cur.execute(f"DESCRIBE TABLE {relation}")
            actual = [(name, "VARCHAR" if dtype.startswith("VARCHAR(") else dtype, nullable == "Y")
                      for name, dtype, _, nullable, *_ in cur.fetchall()]
            expected = [(name, CONTRACT["types"][dtype]["snowflake"], nullable)
                        for name, dtype, nullable in fields(kind)]
            require(actual == expected, "TIPOS_FISICOS_SNOWFLAKE")
        yield cur


def select_table(cur, kind, query, parameters=()):
    names = schema(kind).names
    cur.execute(f"{query} LIMIT 20001", parameters)
    require([column[0] for column in cur.description] == names, "COLUMNAS_SNOWFLAKE")
    rows = cur.fetchmany(20001)
    require(len(rows) <= 20000, "TOPE_PARTICION")
    return as_table(kind, (dict(zip(names, row)) for row in rows))


def stage(cur, kind, table):
    name = f"{DB}.RAW.STG_{kind.upper()}"
    columns = ", ".join(table.column_names)
    placeholders = ", ".join("?" for _ in table.column_names)
    cur.execute(f"CREATE TEMPORARY TABLE {name} LIKE {TABLES[kind]}")
    query = f"INSERT INTO {name} ({columns}) VALUES ({placeholders})"
    for batch in table.to_batches(max_chunksize=200):
        values = [tuple(("TIMESTAMP_TZ", v) if isinstance(v, datetime) else v for v in row.values())
                  for row in batch.to_pylist()]
        cur.executemany(query, values)
    staged = select_table(cur, kind, f"SELECT {columns} FROM {name}")
    require(typed_hash(kind, staged) == typed_hash(kind, table), "HUELLA_STAGING")
    return name


@contextmanager
def promotion(cur):
    cur.execute("BEGIN")
    try:
        cur.execute(f"UPDATE {DB}.RAW.CONTROL_DESTINO SET LOCK_VERSION=LOCK_VERSION+1 WHERE SLOT=1")
        require(cur.rowcount == 1, "BLOQUEO_DESTINO")
        yield
        cur.execute("COMMIT")
    except BaseException:
        with suppress(Exception):
            cur.execute("ROLLBACK")
        raise


def read_ledger(cur, year):
    cur.execute(f"""
        SELECT PARTITION_ID, RAW_OBL_SHA, RAW_MOV_SHA, RAW_OBL_ROWS, RAW_MOV_ROWS,
               OBT_SHA, GOLD_OBL_SHA, GOLD_MOV_SHA, OBT_PSET3_SHA, OBT_ROWS
          FROM {LEDGER} WHERE LOTE_ID=? AND ANIO_FISCAL=?
    """, (SOURCE_LOT, year))
    rows = cur.fetchmany(2)
    require(len(rows) <= 1, "LEDGER_DUPLICADO")
    return rows[0] if rows else None


def period_table(cur, kind, year):
    cols = ", ".join(f"t.{n}" for n in schema(kind).names)
    if kind == "movimientos":
        scope = (f"JOIN {TABLES['obligaciones']} o ON o.LOTE_ID=t.LOTE_ID "
                 "AND o.OBLIGACION_ID=t.OBLIGACION_ID WHERE t.LOTE_ID=? AND o.ANIO_FISCAL=?")
    else:
        scope = "WHERE t.LOTE_ID=? AND t.ANIO_FISCAL=?"
    return select_table(cur, kind, f"SELECT {cols} FROM {TABLES[kind]} t {scope}", (SOURCE_LOT, year))


def reconcile_raw(cur, year, expected):
    ledger = read_ledger(cur, year)
    require(ledger is not None and ledger[:5] == expected, "LEDGER_RAW_DIVERGENTE")
    for kind, expected_hash in zip(("obligaciones", "movimientos"), expected[1:3]):
        require(typed_hash(kind, period_table(cur, kind, year)) == expected_hash, "RELECTURA_RAW")
    return ledger


def append_staged(cur, kind, name, count):
    cols = ", ".join(schema(kind).names)
    cur.execute(f"INSERT INTO {TABLES[kind]} ({cols}) SELECT {cols} FROM {name}")
    require(cur.rowcount == count, "CONTEO_PROMOCION")


def promote_raw(cur, year, execution, partition, obligations, movements):
    expected = (partition, typed_hash("obligaciones", obligations), typed_hash("movimientos", movements),
                len(obligations), len(movements))
    existing = read_ledger(cur, year)
    if existing is None:
        stg_obl = stage(cur, "obligaciones", obligations)
        stg_mov = stage(cur, "movimientos", movements)
    with promotion(cur):
        existing = read_ledger(cur, year)
        if existing is None:
            require(len(period_table(cur, "obligaciones", year)) == 0, "RAW_SIN_LEDGER")
            cur.execute(f"""
                SELECT COUNT(*) FROM {TABLES['obligaciones']} t JOIN {stg_obl} s
                  ON t.LOTE_ID=s.LOTE_ID AND t.OBLIGACION_ID=s.OBLIGACION_ID
            """)
            require(cur.fetchone()[0] == 0, "CLAVE_OBLIGACION_ENTRE_PERIODOS")
            # Las claves de eventos del staging no pueden existir asociadas a otra obligación.
            cur.execute(f"""
                SELECT COUNT(*) FROM {TABLES['movimientos']} t JOIN {stg_mov} s
                  ON t.LOTE_ID=s.LOTE_ID AND (t.MOVIMIENTO_ID=s.MOVIMIENTO_ID OR
                                             t.OBLIGACION_ID=s.OBLIGACION_ID)
            """)
            require(cur.fetchone()[0] == 0, "MOVIMIENTOS_SIN_LEDGER")
            append_staged(cur, "obligaciones", stg_obl, len(obligations))
            append_staged(cur, "movimientos", stg_mov, len(movements))
            cur.execute(f"""
                INSERT INTO {LEDGER}
                    (LOTE_ID, ANIO_FISCAL, PARTITION_ID, RAW_OBL_SHA, RAW_MOV_SHA, RAW_OBL_ROWS,
                     RAW_MOV_ROWS, OBSERVATION_END, RAW_EXECUTION, RAW_AT)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP())
            """, (SOURCE_LOT, year, *expected, ("TIMESTAMP_TZ", OBSERVATION_END), execution))
        reconcile_raw(cur, year, expected)
    return existing is not None


def promote_obt(cur, year, execution, expected, table):
    digest = typed_hash("obt", table)
    historical = historical_fingerprint("obt", table)
    evidence = (digest, expected[1], expected[2], historical, len(table))
    previous = read_ledger(cur, year)
    require(previous is not None, "RAW_NO_CONFIRMADO")
    if previous[5] is None:
        name = stage(cur, "obt", table)
    with promotion(cur):
        ledger = reconcile_raw(cur, year, expected)
        reused = ledger[5] is not None
        if reused:
            require(ledger[5:] == evidence, "LEDGER_OBT_DIVERGENTE")
        else:
            require(len(period_table(cur, "obt", year)) == 0, "OBT_SIN_LEDGER")
            append_staged(cur, "obt", name, len(table))
            cur.execute(f"""
                UPDATE {LEDGER}
                SET OBT_SHA=?, GOLD_OBL_SHA=?, GOLD_MOV_SHA=?, OBT_PSET3_SHA=?,
                    OBT_EXECUTION=?, OBT_ROWS=?, OBT_AT=CURRENT_TIMESTAMP()
                WHERE PARTITION_ID=? AND OBT_SHA IS NULL
            """, (*evidence[:4], execution, evidence[4], expected[0]))
            require(cur.rowcount == 1, "PROMOCION_LEDGER_OBT")
        restored = period_table(cur, "obt", year)
        require(typed_hash("obt", restored) == digest and historical_fingerprint("obt", restored) == historical,
                "RELECTURA_OBT")
    return {"huella_obt": digest, "huella_pset3_cohorte": historical, "reutilizado": reused,
            "filas_obt": len(table)}
