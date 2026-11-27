"""Escritura serializada y append-only en el destino académico exclusivo de 4.7A."""
from contextlib import contextmanager
import json
from pathlib import Path
from re import fullmatch

from cryptography.hazmat.primitives import serialization as ser

from fase47a.protocolo import BASIS, CYCLE, PLAN_SHA, encoded, fingerprint
from src.contrato_datos import require

ACCOUNT = "XSDIWIV-XZ59673"
LOCATOR = "FA37285"
DATABASE = "PSET4_DESEMPENO_47A"
SCHEMA = "ENSAYO"
ROLE = "PSET4_DESEMPENO_47A_ROLE"
WAREHOUSE = "PSET4_DESEMPENO_47A_WH"
USER = "PSET4_DESEMPENO_47A_SVC"
PREFIX = f"{DATABASE}.{SCHEMA}"
SECRET = Path("/aislado-snowflake")
TABLES = {"MONITOREO": "LOTE", "ALERTAS": "ALERTA_ID", "EVENTOS": "ETAPA"}
GATE_CODE = "REVISAR_REENTRENAMIENTO"


def verify_identity(row):
    require(row == (ACCOUNT, LOCATOR, USER, ROLE, DATABASE, SCHEMA, WAREHOUSE), "SNOWFLAKE_FUERA_DE_ALCANCE")


@contextmanager
def connect(execution):
    from snowflake import connector

    require(fullmatch(r"[A-Za-z0-9-]{8,60}", execution) is not None, "EJECUCION_INVALIDA")
    key = ser.load_pem_private_key((SECRET / "private_key.p8").read_bytes(),
                                  password=(SECRET / "passphrase").read_bytes())
    private_der = key.private_bytes(ser.Encoding.DER, ser.PrivateFormat.PKCS8, ser.NoEncryption())
    with connector.connect(account=ACCOUNT, database=DATABASE, schema=SCHEMA, role=ROLE, user=USER,
                           warehouse=WAREHOUSE, authenticator="SNOWFLAKE_JWT", private_key=private_der,
                           paramstyle="qmark", login_timeout=20, network_timeout=45,
                           session_parameters={"QUERY_TAG": f"pset4:47a:{execution}", "TIMEZONE": "UTC",
                                               "STATEMENT_TIMEOUT_IN_SECONDS": 60, "LOCK_TIMEOUT": 20}) as db:
        with db.cursor() as cur:
            cur.execute("USE SECONDARY ROLES NONE")
            cur.execute("SELECT UPPER(CURRENT_ORGANIZATION_NAME() || '-' || CURRENT_ACCOUNT_NAME()), "
                        "CURRENT_ACCOUNT(),CURRENT_USER(),CURRENT_ROLE(),CURRENT_DATABASE(),CURRENT_SCHEMA(),CURRENT_WAREHOUSE()")
            verify_identity(cur.fetchone())
            cur.execute(f"SELECT SLOT,CICLO,PROTOCOLO_SHA256 FROM {PREFIX}.CONTROL_ESCRITURA")
            require(cur.fetchall() == [(1, CYCLE, PLAN_SHA)], "MARCADOR_AISLADO_AUSENTE")
            yield cur


@contextmanager
def locked(cur):
    cur.execute("BEGIN")
    try:
        cur.execute(f"UPDATE {PREFIX}.CONTROL_ESCRITURA SET REVISION=REVISION+1 "
                    "WHERE SLOT=1 AND CICLO=? AND PROTOCOLO_SHA256=?", (CYCLE, PLAN_SHA))
        require(cur.rowcount == 1, "CONTROL_ESCRITURA_INVALIDO")
        yield
        cur.execute("COMMIT")
    except BaseException:
        cur.execute("ROLLBACK")
        raise


def get(cur, table, key):
    require(table in TABLES, "TABLA_FUERA_DEL_ENSAYO")
    column = TABLES[table]
    cur.execute(f"SELECT HUELLA,EJECUCION,DATOS FROM {PREFIX}.{table} WHERE CICLO=? AND {column}=?", (CYCLE, key))
    values = cur.fetchmany(2)
    if not values:
        return None
    require(len(values) == 1, "CLAVE_LEDGER_DUPLICADA")
    digest, execution, payload = values[0]
    record = json.loads(payload)
    require(fingerprint(record) == digest, "HUELLA_LEDGER_DIVERGENTE")
    return {"sha256": digest, "ejecucion": execution, "datos": record}


def put(cur, table, key, execution, value):
    """Llamar bajo locked(). Conserva la identidad de la primera ejecución."""
    existing = get(cur, table, key)
    if existing:
        require(existing["datos"] == value, "REINTENTO_DIVERGENTE")
        return existing
    column = TABLES[table]
    signature = fingerprint(value)
    include_lot = table == "ALERTAS"
    if include_lot:
        cur.execute(f"INSERT INTO {PREFIX}.ALERTAS (CICLO,ALERTA_ID,LOTE,HUELLA,EJECUCION,DATOS) "
                    "VALUES (?,?,?,?,?,?)", (CYCLE, key, value["lote"], signature, execution, encoded(value).decode()))
    else:
        cur.execute(f"INSERT INTO {PREFIX}.{table} (CICLO,{column},HUELLA,EJECUCION,DATOS) "
                    "VALUES (?,?,?,?,?)", (CYCLE, key, signature, execution, encoded(value).decode()))
    require(cur.rowcount == 1, "LEDGER_NO_PERSISTIDO")
    inserted = get(cur, table, key)
    require(inserted and inserted["datos"] == value, "RELECTURA_DIVERGENTE")
    return inserted


def confirmed(item, policy, cv):
    ci = item["modelo"]["roc_auc_ic95"]
    floor = cv["media"] - policy["auc"]["sd_multiple"] * cv["de"]
    business = item["negocio"]
    gap = business["champion"]["costo"] - business["regla_academica"]["costo"]
    return bool(ci and ci[1] < floor and gap >= policy["business"]["cost_gap"])


def gate(cur, *, alert_id, alert_sha, upstream, policy, cv):
    require(fullmatch(r"[0-9a-f]{64}", alert_id or "") is not None, "ALERTA_ID_INVALIDA")
    alert = get(cur, "ALERTAS", alert_id)
    require(alert is not None and alert["sha256"] == alert_sha and alert["ejecucion"] == upstream,
            "ALERTA_NO_CONCILIADA")
    body = alert["datos"]
    require(body["codigo"] == GATE_CODE and body["lote"] == BASIS[-1]
            and fingerprint(body) == alert_id, "ALERTA_NO_AUTORIZA_AJUSTE")
    receipts = [get(cur, "MONITOREO", lot) for lot in BASIS]
    require(all(item and confirmed(item["datos"], policy, cv) for item in receipts)
            and body["monitor_sha256"] == receipts[-1]["sha256"]
            and body["monitor_previo_sha256"] == receipts[0]["sha256"]
            and body["valor"] >= policy["retrain"]["consecutive"], "RACHA_NO_CONCILIADA")
    return {"alerta_id": alert_id, "alerta_sha256": alert_sha, "monitoreo_ejecucion": upstream,
            "lotes": list(BASIS), "monitoreo_sha256": [item["sha256"] for item in receipts]}
