"""Relectura sin escrituras del ledger y de los controles de maduración."""
from urllib.error import HTTPError
from urllib.request import urlopen
import json

from fase47a import ledger
from fase47a.protocolo import CYCLE, PLAN_SHA


def custody_negative_checks():
    states = []
    expected = [
        ("2031-v01", "2031-05-04", "ETIQUETA_INMADURA"),
        ("2031-e01", "2031-12-07", "ETIQUETA_INMADURA"),
    ]
    for lot, cut, code in expected:
        with_error = f"http://custodia:8098/liberar/{lot}?corte={cut}"
        try:
            with urlopen(with_error, timeout=10):
                raise AssertionError("CUSTODIA_LIBERO_ETIQUETAS_INMADURAS")
        except HTTPError as exc:
            result = json.load(exc)
            assert exc.code == 409 and result == {"detail": code}
            states.append({"lote": lot, "corte": cut, "http": exc.code, "respuesta": result})
    return states


def readback():
    result = {}
    with ledger.connect("conciliacion-47a") as cursor:
        for table, field in ledger.TABLES.items():
            cursor.execute(f"SELECT {field}, COUNT(*) FROM {ledger.PREFIX}.{table} "
                           f"WHERE CICLO=? GROUP BY {field} ORDER BY {field}", (CYCLE,))
            groups = cursor.fetchall()
            assert all(count == 1 for _, count in groups), "DUPLICADOS"
            result[table] = {"filas": sum(c for _, c in groups), "claves_distintas": len(groups), "items": {},
                             "query_id": cursor.sfqid}
            for key, _ in groups:
                result[table]["items"][key] = ledger.get(cursor, table, key)
        cursor.execute(f"SELECT REVISION FROM {ledger.PREFIX}.CONTROL_ESCRITURA WHERE CICLO=? AND PROTOCOLO_SHA256=?",
                       (CYCLE, PLAN_SHA))
        result["CONTROL_ESCRITURA"] = {"revision": cursor.fetchone()[0], "query_id": cursor.sfqid}
    return result


if __name__ == "__main__":
    print(json.dumps({"destino": ledger.PREFIX, "custodia": custody_negative_checks(), "snowflake": readback()},
                     ensure_ascii=False, allow_nan=False))
