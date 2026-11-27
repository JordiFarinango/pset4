"""Persistencia de la API en un único destino académico autorizado."""
from contextlib import contextmanager, suppress
import json
import logging
from time import sleep

from snowflake.connector.errors import Error

from ingesta.snowflake_io import connection, load_destination
from src.api41 import Conflicto, PersistenciaNoDisponible, serializar
from src.contrato_datos import InvalidData, require

TABLA = "PSET4_SINTETICO.PREDICCION_ACADEMICA.PREDICCIONES"
CONTROL = "PSET4_SINTETICO.PREDICCION_ACADEMICA.CONTROL_ESCRITURA"
LOGGER = logging.getLogger("uvicorn.error")


@contextmanager
def escritura_serializada(cur):
    cur.execute("BEGIN")
    try:
        cur.execute(f"UPDATE {CONTROL} SET REVISION = REVISION + 1 WHERE SLOT = 1")
        require(cur.rowcount == 1, "CONTROL_ESCRITURA_INVALIDO")
        yield
        cur.execute("COMMIT")
        LOGGER.info("predicciones COMMIT query_id=%s", cur.sfqid)
    except BaseException:
        with suppress(Exception):
            cur.execute("ROLLBACK")
        raise



class SnowflakePredicciones:
    def __init__(self, connect=None):
        self.connect = connect or (lambda: connection(load_destination(), "fase4.1-predicciones"))

    @staticmethod
    def leer(cur, key, fingerprint):
        cur.execute(f"SELECT HUELLA_ENTRADA, RESULTADO_JSON FROM {TABLA} WHERE PREDICCION_ID = ?", (key,))
        LOGGER.info("predicciones SELECT query_id=%s", cur.sfqid)
        rows = cur.fetchmany(2)
        require(len(rows) <= 1, "PREDICCION_DUPLICADA")
        if not rows:
            return None
        row = rows[0]
        if row[0] != fingerprint:
            raise Conflicto()
        return json.loads(row[1])

    @staticmethod
    def retry(operation):
        for attempt in range(3):
            try:
                return operation()
            except (Error, OSError, InvalidData) as exc:
                LOGGER.warning("predicciones intento=%s error=%s errno=%s query_id=%s",
                               attempt + 1, type(exc).__name__, getattr(exc, "errno", None),
                               getattr(exc, "sfqid", None))
                if attempt == 2:
                    raise PersistenciaNoDisponible() from exc
                sleep(.3 * (2 ** attempt))

    def get(self, key, fingerprint):
        def read():
            with self.connect() as cur:
                return self.leer(cur, key, fingerprint)
        return self.retry(read)

    def put(self, key, fingerprint, entrada, result):
        def write():
            with self.connect() as cur, escritura_serializada(cur):
                # Solo se inserta tras tomar el bloqueo y releer la clave.
                if (saved := self.leer(cur, key, fingerprint)) is not None:
                    return saved
                cur.execute(f"""INSERT INTO {TABLA}
                    (PREDICCION_ID, HUELLA_ENTRADA, ENTRADA_JSON, RESULTADO_JSON, VERSION_MODELO,
                     RUN_ID, GIT_SHA, LATENCIA_MS, RESPALDO, LINAJE_JSON)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (key, fingerprint, serializar(entrada), serializar(result), result["version"],
                     result["run_id"], result["git_sha"], result["latencia_ms"], result["respaldo"],
                     serializar(result["linaje"])))
                LOGGER.info("predicciones INSERT query_id=%s", cur.sfqid)
                saved = self.leer(cur, key, fingerprint)
                require(saved is not None, "ESCRITURA_NO_VISIBLE")
                return saved
        return self.retry(write)
