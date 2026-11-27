"""Pruebas aisladas de recuperación sobre un ledger SQLite, sin Snowflake."""
from contextlib import contextmanager
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from ingesta import verificar_snowflake as verification
from ingesta.worker import enabled
from src.contrato_datos import InvalidData, SOURCE_LOT


YEAR = 2021
PARTITION = "a" * 64
ORIGINAL = dict(zip(verification.LINEAGE, ("CargaOriginal", "CargaOriginal",
                                         "2026-11-26 12:00:00 Z", "2026-11-26 12:02:00 Z")))
RAW = {"obligaciones": {"filas": 1, "huella": "b" * 64}, "movimientos": {"filas": 1, "huella": "c" * 64}}
RESULT = {"cohorte": YEAR, "particion": PARTITION, "capas": {"RAW": RAW, "GOLD": RAW},
          "obt": {"filas": 1, "huella": "d" * 64, "huella_historica": "e" * 64}, "ledger": ORIGINAL}


class Recovery(unittest.TestCase):
    def setUp(self):
        self.tmp = self.enterContext(TemporaryDirectory())
        self.root = Path(self.tmp)
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.create_function("TO_VARCHAR", 1, lambda value: value)
        self.db.execute("""
            CREATE TABLE ledger (
                LOTE_ID, ANIO_FISCAL, PARTITION_ID, RAW_OBL_ROWS, RAW_MOV_ROWS, OBT_ROWS,
                RAW_OBL_SHA, RAW_MOV_SHA, GOLD_OBL_SHA, GOLD_MOV_SHA, OBT_SHA, OBT_PSET3_SHA,
                RAW_EXECUTION, OBT_EXECUTION, RAW_AT, OBT_AT
            )
        """)
        self.db.execute("CREATE TABLE obt (lote, obligacion, saldo)")
        self.db.execute("INSERT INTO obt VALUES (?, 'obligacion', 750)", (SOURCE_LOT,))
        self.db.execute("INSERT INTO ledger VALUES (?, ?, ?, 1, 1, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (SOURCE_LOT, YEAR, PARTITION, "b" * 64, "c" * 64, "b" * 64, "c" * 64,
                         "d" * 64, "e" * 64, *ORIGINAL.values()))
        self.db.commit()
        self.statements = []
        self.db.execute("PRAGMA query_only = ON")
        self.db.set_trace_callback(self.statements.append)
        self.enterContext(patch.object(verification, "GOLD", self.root))
        self.enterContext(patch.object(verification.sf, "LEDGER", "ledger"))
        self.enterContext(patch.object(verification.sf, "load_destination"))
        self.enterContext(patch.object(verification.sf, "connection", self.local_connection))

    @contextmanager
    def local_connection(self, _destination, _execution, *, audit):
        cursor = self.db.cursor()
        try:
            yield cursor
        finally:
            cursor.close()

    def test_publicacion_confirmada_fallo_recuperacion_sin_escrituras(self):
        before = tuple(self.db.iterdump())
        with patch.object(verification, "window", side_effect=[InvalidData("FALLO_DE_RELECTURA"), (RESULT, None)]) as read:
            with self.assertRaisesRegex(InvalidData, "FALLO_DE_RELECTURA"):
                verification.verify_window("CargaOriginal", YEAR, "cargar")
            pending = verification.inventory(self.db.cursor())
            self.assertEqual(pending["registradas"][YEAR],
                             {"particion": PARTITION, "publicada": True, "verificada": False})
            self.assertEqual(pending["pendientes_verificacion"], [YEAR])
            self.assertNotIn(YEAR, pending["pendientes_publicacion"])
            recovered = verification.verify_window("Recuperacion", YEAR, "reconciliar")
            self.assertEqual(recovered, {**RESULT, "estado": "VERIFICADA",
                                         "verificada_en_ejecucion": "Recuperacion"})
            self.assertEqual(verification.inventory(self.db.cursor())["pendientes_verificacion"], [])
            repeated = verification.verify_window("Repeticion", YEAR, "reconciliar")
            self.assertEqual(repeated, {"estado": "YA_VERIFICADA", "particion": PARTITION,
                                        "verificada_en_ejecucion": "Recuperacion"})
            self.assertEqual(read.call_count, 2)
        self.assertEqual(tuple(self.db.iterdump()), before)
        self.assertFalse(any(s.lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE")) for s in self.statements))
        self.assertTrue((self.root / "CargaOriginal" / str(YEAR) / "evidencia" / "verificar-queries.json").is_file())
        self.assertFalse((self.root / "CargaOriginal" / str(YEAR) / "evidencia" / "verificar-ventana.json").exists())
        self.assertTrue((self.root / "Recuperacion" / str(YEAR) / "evidencia" / "verificar-ventana.json").is_file())

    def test_recibo_corrupto_o_desfasado_no_cuenta(self):
        publication = verification.ledger_publications(self.db.cursor())[YEAR]
        marker = verification.verification_path(publication)
        marker.parent.mkdir()
        marker.write_bytes(b"{")
        self.assertEqual(verification.inventory(self.db.cursor())["pendientes_verificacion"], [YEAR])
        identity = publication["identidad"].copy()
        identity[-1] = "fecha de una publicacion anterior"
        verification.atomic_json(marker, {"version": 1, "identidad": identity,
                                          "verificada_en_ejecucion": "EjecucionAnterior"})
        self.assertEqual(verification.inventory(self.db.cursor())["pendientes_verificacion"], [YEAR])

    def test_diferencia_de_linaje_no_se_marca_como_verificada(self):
        changed = {**RESULT, "ledger": {**ORIGINAL, "obt_ejecucion": "OtraCarga"}}
        with patch.object(verification, "window", return_value=(changed, None)):
            with self.assertRaisesRegex(InvalidData, "PUBLICACION_CAMBIO_DURANTE_VERIFICACION"):
                verification.verify_window("Recuperacion", YEAR, "reconciliar")
        self.assertEqual(verification.inventory(self.db.cursor())["pendientes_verificacion"], [YEAR])

    def test_reconciliar_no_publica_ni_cuando_gate_esta_abierto(self):
        with patch.dict("os.environ", {"PSET4_ENABLE_SNOWFLAKE": "1", "PSET4_WRITE_COHORTS": "2020"}):
            with self.assertRaisesRegex(InvalidData, "ESCRITURA_SNOWFLAKE_DESHABILITADA"):
                enabled("reconciliar", 2020)
        self.assertEqual(verification.verify_window("Recuperar", 2020, "reconciliar"),
                         {"estado": "SIN_PUBLICACION"})
        with self.assertRaisesRegex(InvalidData, "VENTANA_SIN_PUBLICACION"):
            verification.verify_window("Carga", 2020, "cargar")
