from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import json
import sqlite3
import unittest
from unittest.mock import patch

import pandas as pd
import yaml

from infra.prepare_schedule import render
from infra.runner import RunnerError, parse_job
from ingesta.snowflake_io import parse_destination
from ingesta.worker import enabled, verify_obt
from src.contrato_datos import CONTRACT, InvalidData, ROOT, as_table, fields, schema
from src.pipeline import FEATURES, emission_features


def evaluate(events, closure):
    """Ejecuta la consulta de Spark sobre un fixture acotado con funciones fecha equivalentes."""
    with sqlite3.connect(":memory:") as connection:
        connection.row_factory = sqlite3.Row
        connection.create_function("to_date", 1, lambda x: x[:10] if x else None)
        connection.create_function("date_add", 2, lambda x, days:
                                   (date.fromisoformat(x) + timedelta(days=days)).isoformat())
        names = schema("obligaciones").names
        connection.execute(f"CREATE TABLE gold_obligaciones ({','.join(names)})")
        connection.execute(f"INSERT INTO gold_obligaciones VALUES ({','.join(['?'] * len(names))})",
                           ("lote", "oid", 2024, "2024-01-01", 1000, 8, 10, 100, None,
                            "Z1", "MIXTO", None, 30, "SYNTHETIC", "mc-eventos-v1"))
        connection.execute(f"CREATE TABLE gold_movimientos ({','.join(schema('movimientos').names)})")
        connection.executemany("INSERT INTO gold_movimientos VALUES (?, ?, ?, ?, ?, ?)", [
            ("lote", "oid", f"m{index}", (date(2024, 1, 1) + timedelta(days=day)).isoformat(),
             cents, kind) for index, (day, cents, kind) in enumerate(events)
        ])
        connection.execute("CREATE TABLE observacion (CIERRE)")
        connection.execute("INSERT INTO observacion VALUES (?)", (closure,))
        sql = (ROOT / "spark/obt.sql").read_text(encoding="utf-8")
        return dict(connection.execute(sql).fetchone())


def typed_row(row):
    for col in ("FECHA_EMISION_DECLARADA", "LABEL_AVAILABLE_AT"):
        row[col] = pd.Timestamp(row[col], tz="UTC").to_pydatetime()
    for col in ("IMPORTE_PRINCIPAL", "TOTAL_OBLIGACION_DECLARADO", "AVALUO_SIMULADO"):
        row[col] = Decimal(row[col])
    return row


class TargetContract(unittest.TestCase):
    def test_dia_90_cuenta_y_dia_91_no_cambia_target(self):
        base = evaluate([(90, 1000, "PAGO")], "2024-12-31")
        added = evaluate([(90, 1000, "PAGO"), (91, -1000, "REVERSO")], "2024-12-31")
        self.assertEqual((base["PAGADO_90_CENT"], base["SALDO_90_CENT"], base["TARGET_NO_PAGADA_90D"]),
                         (1000, 0, 0))
        self.assertEqual(added["TARGET_NO_PAGADA_90D"], base["TARGET_NO_PAGADA_90D"])
        self.assertEqual(added["PAGADO_90_CENT"], base["PAGADO_90_CENT"])
        self.assertEqual(added["N_MOVIMIENTOS"], base["N_MOVIMIENTOS"] + 1)
        self.assertEqual(evaluate([(91, 1000, "PAGO")], "2024-12-31")["TARGET_NO_PAGADA_90D"], 1)

    def test_reverso_administrativo_y_maduracion(self):
        movements = [(1, 1000, "PAGO"), (2, -1000, "REVERSO"), (3, 0, "ADMINISTRATIVO")]
        mature = evaluate(movements, "2024-04-01")
        self.assertEqual((mature["PAGADO_90_CENT"], mature["SALDO_90_CENT"], mature["N_MOVIMIENTOS"]),
                         (0, 1000, 3))
        self.assertEqual(mature["LABEL_AVAILABLE_AT"], "2024-04-01")
        self.assertEqual(mature["TARGET_NO_PAGADA_90D"], 1)
        self.assertIsNone(evaluate(movements, "2024-03-31")["TARGET_NO_PAGADA_90D"])
        self.assertEqual(evaluate([], "2024-04-01")["N_MOVIMIENTOS"], 0)

    def test_features_invariantes_ante_eventos_posteriores_a_emision(self):
        def features(events):
            frame = pd.DataFrame([evaluate(events, "2024-12-31")])
            frame["FECHA_EMISION_DECLARADA"] = pd.to_datetime(frame["FECHA_EMISION_DECLARADA"], utc=True)
            return emission_features(frame)

        without = features([])
        with_event = features([(40, 1000, "PAGO")])
        self.assertEqual(tuple(with_event), FEATURES.features)
        pd.testing.assert_frame_equal(without, with_event)

    def test_importes_fisicos_no_redondean(self):
        row = typed_row(evaluate([], "2024-04-01"))
        self.assertEqual(as_table("obt", [row]).schema, schema("obt"))
        row["IMPORTE_PRINCIPAL"] = Decimal("8.009")
        with self.assertRaisesRegex(InvalidData, "PRECISION_DECIMAL"):
            as_table("obt", [row])

    def test_publicacion_contrasta_con_la_regla_historica(self):
        row = typed_row(evaluate([(90, 1000, "PAGO")], "2025-12-31"))
        obligations = as_table("obligaciones", [{key: row[key] for key in schema("obligaciones").names}])
        movement = ("lote", "oid", "m0", datetime(2024, 3, 31, tzinfo=timezone.utc), 1000, "PAGO")
        movements = as_table("movimientos", [dict(zip(schema("movimientos").names, movement))])
        verify_obt(as_table("obt", [row]), obligations, movements)
        row["TARGET_NO_PAGADA_90D"] = 1
        with self.assertRaisesRegex(InvalidData, "PARIDAD_OBT_REGLA_HISTORICA"):
            verify_obt(as_table("obt", [row]), obligations, movements)


class InfrastructureContract(unittest.TestCase):
    def test_destino_y_puerta_de_escritura(self):
        template = json.loads((ROOT / "snowflake/destino.example.json").read_text())
        with self.assertRaisesRegex(InvalidData, "CUENTA_AMBIGUA"):
            parse_destination(template)
        target = {**template, "account": "ORG-ACADEMIC", "account_locator": "AB12345"}
        self.assertEqual(parse_destination(target).account, "ORG-ACADEMIC")
        for database in ("PSET2_CAYAMBE", "PSET3_SINTETICO", None):
            with self.assertRaisesRegex(InvalidData, "DESTINO_FUERA_DE_LISTA"):
                parse_destination({**target, "database": database})
        with patch.dict("os.environ", {"PSET4_ENABLE_SNOWFLAKE": "0"}):
            with self.assertRaisesRegex(InvalidData, "ESCRITURA_SNOWFLAKE_DESHABILITADA"):
                enabled("cargar", 2019)
        with patch.dict("os.environ", {"PSET4_ENABLE_SNOWFLAKE": "1", "PSET4_WRITE_COHORTS": "2019"}):
            with self.assertRaisesRegex(InvalidData, "COHORTE_SIN_AUTORIZACION_DE_ESCRITURA"):
                enabled("cargar", 2020)

    def test_payload_validado_sin_rutas(self):
        body = {"ejecucion": "test05", "cohorte": 2019, "modo": "validar"}
        self.assertEqual(parse_job(body), ("test05", 2019, "validar"))
        for bad in ({"ejecucion": "../test"}, {"cohorte": "2019"}, {"path": "/tmp"}, {"modo": "other"}):
            with self.assertRaises(RunnerError):
                parse_job({**body, **bad})

    def test_yaml_red_y_ventana(self):
        compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
        spark = compose["services"]["spark"]
        self.assertEqual(spark["networks"], ["spark_control"])
        self.assertTrue(compose["networks"]["spark_control"]["internal"])
        self.assertNotIn("ports", spark)
        self.assertEqual(spark["volumes"], ["gold_exchange:/gold:ro", "spark_exchange:/spark-out"])
        self.assertNotIn("docker.sock", (ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
        flow = (ROOT / "kestra/ingesta.yml").read_text(encoding="utf-8")
        parsed = yaml.safe_load(flow)
        self.assertEqual(parsed["concurrency"]["limit"], 1)
        loop = next(task for task in parsed["tasks"] if task["id"] == "periodos")
        self.assertEqual(loop["concurrencyLimit"], 1)
        demo = yaml.safe_load(render(flow, datetime(2026, 11, 25, 1, 2, tzinfo=timezone.utc)))["triggers"][1]
        self.assertFalse(demo["disabled"])
        self.assertIn("2026-11-25 01:02", demo["when"])
        self.assertEqual(demo["inputs"]["modo"], "validar")
        scheduled = yaml.safe_load(render(flow, datetime(2026, 11, 25, 1, 2, tzinfo=timezone.utc),
                                          load_2020=True))["triggers"]
        self.assertEqual(scheduled[0], parsed["triggers"][0])
        self.assertEqual(scheduled[1]["id"], "demostracion_carga_2020")
        self.assertEqual(scheduled[1]["inputs"], {"modo": "cargar", "cohortes": [2020]})
        self.assertFalse(scheduled[1]["disabled"])

    def test_ddl_respeta_campos_y_tipos_fisicos(self):
        ddl = (ROOT / "snowflake/01_bootstrap.sql").read_text(encoding="utf-8")
        for kind, table in (("obligaciones", "RAW.OBLIGACIONES"), ("movimientos", "RAW.MOVIMIENTOS"),
                            ("obt", "OBT.OBT_PREDIAL")):
            body = ddl.split(f"CREATE TABLE PSET4_SINTETICO.{table} (\n")[1].split("    );")[0]
            declarations = [line.strip().removesuffix(",") for line in body.splitlines()]
            expected = [f"{name} {CONTRACT['types'][dtype]['snowflake']}" + ("" if nullable else " NOT NULL")
                        for name, dtype, nullable in fields(kind)]
            self.assertEqual(declarations[:len(expected)], expected)


if __name__ == "__main__":
    unittest.main()

from tests.test_fase_4_1 import PAYLOAD, service, post
import pytest
from fastapi.testclient import TestClient
from src.api41 import create_app


@pytest.mark.parametrize("bad", [
    {**PAYLOAD, "TARGET_NO_PAGADA_90D": 1}, {**PAYLOAD, "LOG_AREA_M2": -1},
    {**PAYLOAD, "PLAZO_DIAS_SIMULADO": 30.0}, {**PAYLOAD, "CANAL_NOTIFICACION": "INVALIDO"},
    {k: v for k, v in PAYLOAD.items() if k != "LOG_AREA_M2"},
    {**PAYLOAD, "LOG_IMPORTE_EMISION": "3.2"},
])
def test_contrato_422(service, bad):
    with TestClient(create_app(service[0])) as client:
        assert post(client, bad).status_code == 422
        assert client.post("/predecir", json=PAYLOAD).status_code == 422
