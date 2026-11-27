"""Casos negativos en memoria contra los controles de origen y la regla de OBT."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import unittest

from src.contrato_datos import InvalidData, SOURCE_LOT, as_table, verify_source
from tests.test_contrato import evaluate


ISSUED = datetime(2019, 1, 1, tzinfo=timezone.utc)
OBLIGATION = {
    "LOTE_ID": SOURCE_LOT,
    "OBLIGACION_ID": "a" * 64,
    "ANIO_FISCAL": 2019,
    "FECHA_EMISION_DECLARADA": ISSUED,
    "TOTAL_CENT": 1000,
    "IMPORTE_PRINCIPAL": Decimal("8.00"),
    "TOTAL_OBLIGACION_DECLARADO": Decimal("10.00"),
    "AVALUO_SIMULADO": Decimal("100.00"),
    "AREA_M2": None,
    "ZONA_SIMULADA": "Z1",
    "USO_PREDIO": "MIXTO",
    "CANAL_NOTIFICACION": None,
    "PLAZO_DIAS_SIMULADO": 30,
    "DATA_CLASSIFICATION": "SYNTHETIC",
    "GENERATOR_VERSION": "mc-eventos-v1",
}
PAYMENT = {
    "LOTE_ID": SOURCE_LOT,
    "OBLIGACION_ID": OBLIGATION["OBLIGACION_ID"],
    "MOVIMIENTO_ID": "b" * 64,
    "FECHA_EVENTO": ISSUED + timedelta(days=1),
    "IMPORTE_CENT": 400,
    "TIPO_EVENTO": "PAGO",
}


def verify(obligations=(OBLIGATION,), movements=(PAYMENT,)):
    return verify_source(as_table("obligaciones", obligations), as_table("movimientos", movements))


class NegativeQuality(unittest.TestCase):
    def test_obligacion_duplicada(self):
        with self.assertRaisesRegex(InvalidData, "^CLAVE_OBLIGACION$"):
            verify(obligations=(OBLIGATION, OBLIGATION))

    def test_movimiento_duplicado(self):
        with self.assertRaisesRegex(InvalidData, "^CLAVE_MOVIMIENTO$"):
            verify(movements=(PAYMENT, PAYMENT))

    def test_movimiento_huerfano(self):
        with self.assertRaisesRegex(InvalidData, "^CLAVE_MOVIMIENTO$"):
            verify(movements=({**PAYMENT, "OBLIGACION_ID": "c" * 64},))

    def test_campo_obligatorio_nulo(self):
        with self.assertRaisesRegex(InvalidData, "^NULO_NO_PERMITIDO$"):
            verify(obligations=({**OBLIGATION, "FECHA_EMISION_DECLARADA": None},))

    def test_importes_invalidos(self):
        for invalid, code in ((Decimal("8.001"), "PRECISION_DECIMAL"),
                              (Decimal("-0.01"), "IMPORTE_OBLIGACION"),
                              (Decimal("10.01"), "IMPORTE_OBLIGACION")):
            with self.subTest(importe=invalid), self.assertRaisesRegex(InvalidData, f"^{code}$"):
                verify(obligations=({**OBLIGATION, "IMPORTE_PRINCIPAL": invalid},))

    def test_categoria_desconocida(self):
        with self.assertRaisesRegex(InvalidData, "^CATEGORIA$"):
            verify(obligations=({**OBLIGATION, "USO_PREDIO": "DESCONOCIDA"},))
        with self.assertRaisesRegex(InvalidData, "^CATEGORIA$"):
            verify(movements=({**PAYMENT, "TIPO_EVENTO": "DESCONOCIDO"},))

    def test_signo_incorrecto(self):
        for category, amount in (("PAGO", -1), ("REVERSO", 1), ("ADMINISTRATIVO", 1)):
            with self.subTest(categoria=category), self.assertRaisesRegex(InvalidData, "^SIGNO_EVENTO$"):
                verify(movements=({**PAYMENT, "IMPORTE_CENT": amount, "TIPO_EVENTO": category},))

    def test_fecha_inconsistente(self):
        for day in (0, -1, 366):
            with self.subTest(dia=day), self.assertRaisesRegex(InvalidData, "^VENTANA_EVENTO$"):
                verify(movements=({**PAYMENT, "FECHA_EVENTO": ISSUED + timedelta(days=day)},))
        with self.assertRaisesRegex(InvalidData, "^COHORTE_EMISION$"):
            verify(obligations=({**OBLIGATION, "FECHA_EMISION_DECLARADA": ISSUED.replace(year=2020)},))

    def test_etiqueta_inmadura_es_nula(self):
        self.assertIsNone(evaluate([(1, 400, "PAGO")], "2024-03-31")["TARGET_NO_PAGADA_90D"])
        self.assertEqual(evaluate([(1, 400, "PAGO")], "2024-04-01")["TARGET_NO_PAGADA_90D"], 1)

    def test_saldo_con_pago_parcial_y_reverso(self):
        reversal = {**PAYMENT, "MOVIMIENTO_ID": "c" * 64, "FECHA_EVENTO": ISSUED + timedelta(days=90),
                    "IMPORTE_CENT": -150, "TIPO_EVENTO": "REVERSO"}
        verify(movements=(PAYMENT, reversal))
        obt = evaluate([(1, 400, "PAGO"), (90, -150, "REVERSO"), (91, 700, "PAGO")], "2024-04-01")
        self.assertEqual((obt["PAGADO_90_CENT"], obt["SALDO_90_CENT"], obt["N_MOVIMIENTOS"],
                          obt["TARGET_NO_PAGADA_90D"]), (250, 750, 3, 1))
        for excess in (({**PAYMENT, "IMPORTE_CENT": 1001},), (PAYMENT, {**reversal, "IMPORTE_CENT": -401})):
            with self.assertRaisesRegex(InvalidData, "^SALDO_ACUMULADO$"):
                verify(movements=excess)


if __name__ == "__main__":
    unittest.main()
