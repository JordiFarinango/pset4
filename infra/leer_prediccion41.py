"""Relectura independiente. Pasar por stdin al Python del contenedor API."""
import json
import sys
from uuid import UUID

from ingesta.predicciones41 import TABLA
from ingesta.snowflake_io import connection, load_destination
from src.api41 import huella


prediction = str(UUID(sys.argv[1]))
queries = []
with connection(load_destination(), "fase4.1-relectura", audit=queries) as cursor:
    cursor.execute("SELECT CURRENT_USER(), CURRENT_ROLE(), CURRENT_DATABASE()")
    identity = list(cursor.fetchone())
    cursor.execute(f"""SELECT HUELLA_ENTRADA, ENTRADA_JSON, RESULTADO_JSON, VERSION_MODELO,
                        RUN_ID, GIT_SHA, LATENCIA_MS, RESPALDO, LINAJE_JSON
                       FROM {TABLA} WHERE PREDICCION_ID = ?""", (prediction,))
    rows = cursor.fetchmany(2)
    assert len(rows) == 1
    fingerprint, entrada, raw, version, run, git, latency, fallback, lineage = rows[0]
    result = json.loads(raw)
    assert result["prediccion_id"] == prediction and huella(json.loads(entrada)) == fingerprint
    assert (version, run, git, latency, fallback, json.loads(lineage)) == (
        result["version"], result["run_id"], result["git_sha"], result["latencia_ms"],
        result["respaldo"], result["linaje"])
    print(json.dumps({"tabla": TABLA, "identidad": identity, "prediccion_id": prediction, "claves": len(rows),
                      "huella": fingerprint, "resultado": result, "auditoria": queries}, indent=2))
