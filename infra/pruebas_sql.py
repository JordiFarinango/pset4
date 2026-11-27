"""Ejecuta controles dbt sobre CTE sintéticas en Snowflake, con el gate cerrado."""
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
import json
import re

from infra.compose_local import ROOT, compose

DIRECTORY = ROOT / "dbt/tests"
RENDER = re.compile(r"\{\{\s*(?:ref\('([a-z_]+)'\)|source\('eventos_sinteticos', '([a-z_]+)'\))\s*\}\}")
OBLIGATION = {
    "lote_id": "'lote-cte'", "obligacion_id": "'o1'", "contexto_key": "'c1'",
    "fecha_emision_key": "'2020-01-01'::DATE", "fecha_emision_declarada": "'2020-01-01 00:00:00 +00:00'::TIMESTAMP_TZ",
    "anio_fiscal": "2020", "data_classification": "'SYNTHETIC'", "generator_version": "'mc-eventos-v1'",
    "total_cent": "1000", "total_obligacion_declarado": "10.00", "importe_principal": "8.00",
    "avaluo_simulado": "100.00", "area_m2": "NULL::NUMBER(16,2)", "plazo_dias_simulado": "30",
}
MOVEMENT = {
    "lote_id": "'lote-cte'", "obligacion_id": "'o1'", "movimiento_id": "'m1'",
    "fecha_evento_key": "'2020-01-02'::DATE", "fecha_evento": "'2020-01-02 00:00:00 +00:00'::TIMESTAMP_TZ",
    "importe_decimal": "4.00", "importe_cent": "400", "tipo_evento": "'PAGO'",
}
CONTEXT = {"contexto_key": "'c1'", "zona_simulada": "'Z1'", "uso_predio": "'MIXTO'",
           "canal_notificacion": "NULL::VARCHAR"}
DATES = ("SELECT '2020-01-01'::DATE AS fecha_key UNION ALL "
         "SELECT '2020-01-02'::DATE AS fecha_key")


def row(values):
    return "SELECT " + ", ".join(f"{value} AS {column}" for column, value in values.items())


def cases(calidad, conciliacion):
    def quality(name, expected=(), *, obligations=None, movements=None, context=None):
        ctes = {"fct_obligaciones": obligations or row(OBLIGATION), "fct_movimientos": movements or row(MOVEMENT),
                "dim_contexto_sintetico": context or row(CONTEXT), "dim_fecha": DATES}
        return render_case(name, calidad, ctes, expected)

    def reconcile(name, expected=(), *, orphan=False, lost=False, ledger="1"):
        movement = row({**MOVEMENT, "obligacion_id": "'otro'"}) if orphan else row(MOVEMENT)
        count = row({"lote_id": "'lote-cte'", "anio_fiscal": "2020", "raw_obl_rows": "1",
                     "raw_mov_rows": ledger, "raw_at": "'2020-01-04'::DATE"})
        filtered = f"{movement} WHERE FALSE" if lost else movement
        ctes = {"obligaciones": row(OBLIGATION), "movimientos": movement, "ledger_particiones": count,
                "br_obligaciones": row(OBLIGATION), "br_movimientos": movement,
                "sl_obligaciones": row(OBLIGATION), "sl_movimientos": filtered,
                "fct_obligaciones": row(OBLIGATION), "fct_movimientos": movement}
        return render_case(name, conciliacion, ctes, expected)

    return [
        quality("calidad_control_valido"),
        quality("obligacion_duplicada", (("obligacion_duplicada", "o1"),),
                obligations=f"{row(OBLIGATION)} UNION ALL {row(OBLIGATION)}"),
        quality("movimiento_duplicado", (("movimiento_duplicado", "m1"),),
                movements=f"{row(MOVEMENT)} UNION ALL {row(MOVEMENT)}"),
        quality("importe_obligacion_invalido", (("atributo_obligacion", "o1"),),
                obligations=row({**OBLIGATION, "total_cent": "-1000"})),
        quality("precision_movimiento", (("atributo_movimiento", "m1"),),
                movements=row({**MOVEMENT, "importe_decimal": "4.001"})),
        quality("categoria_desconocida", (("atributo_obligacion", "o1"),),
                context=row({**CONTEXT, "uso_predio": "'DESCONOCIDO'"})),
        quality("clasificacion_obligatoria_nula", (("atributo_obligacion", "o1"),),
                obligations=row({**OBLIGATION, "data_classification": "NULL::VARCHAR"})),
        quality("tipo_evento_obligatorio_nulo", (("atributo_movimiento", "m1"),),
                movements=row({**MOVEMENT, "tipo_evento": "NULL::VARCHAR"})),
        quality("signo_incorrecto", (("atributo_movimiento", "m1"),),
                movements=row({**MOVEMENT, "tipo_evento": "'REVERSO'"})),
        quality("fecha_de_evento_invalida", (("atributo_movimiento", "m1"),),
                movements=row({**MOVEMENT, "fecha_evento": OBLIGATION["fecha_emision_declarada"],
                               "fecha_evento_key": OBLIGATION["fecha_emision_key"]})),
        quality("relacion_dimension_ausente", (("atributo_obligacion", "o1"),),
                context=row({**CONTEXT, "contexto_key": "'otro'"})),
        reconcile("conciliacion_control_valido"),
        reconcile("huérfano_raw", (("raw_movimiento_huerfano", "m1"),
                                   ("ledger_no_concilia_raw", "lote-cte:2020")), orphan=True),
        reconcile("pérdida_en_silver", (("conteos_capa", "silver"),), lost=True),
        reconcile("ledger_divergente", (("ledger_no_concilia_raw", "lote-cte:2020"),
                                        *(("conteos_capa", layer) for layer in ("raw", "bronze", "silver", "gold"))),
                  ledger="2"),
    ]


def render_case(name, compiled, relations, expected):
    sql = RENDER.sub(lambda match: "cte_" + (match[1] or match[2]), compiled.strip())
    if not sql.startswith("with ") or "{{" in sql or ";" in sql:
        raise ValueError(f"SQL inesperado en {name}")
    definitions = ",\n".join(f"cte_{label} AS ({query})" for label, query in relations.items())
    return {"nombre": name, "sql": f"WITH {definitions},\n{sql[5:]}", "esperado": sorted(expected)}


REMOTE = '''
from datetime import datetime, timezone
import json
import os
import sys
from ingesta import snowflake_io as sf

job = json.load(sys.stdin)
if os.getenv("PSET4_ENABLE_SNOWFLAKE") != "0" or os.getenv("PSET4_WRITE_COHORTS", ""):
    raise SystemExit("La prueba requiere el gate de escritura cerrado")
auditoria, resultados = [], []
with sf.connection(sf.load_destination(), job["tag"], audit=auditoria) as cur:
    for case in job["casos"]:
        row = {"caso": case["nombre"], "esperado": case["esperado"]}
        try:
            cur.execute(case["sql"])
            row["observado"] = sorted(list(item) for item in cur.fetchall())
            row["coincide"] = row["observado"] == row["esperado"]
        except Exception as exc:
            row.update({"coincide": False, "error": type(exc).__name__, "errno": getattr(exc, "errno", None)})
        row["query_id"] = cur.sfqid
        resultados.append(row)
out = {"ejecutado_en_utc": datetime.now(timezone.utc).isoformat(), "fuentes_sha256": job["fuentes_sha256"],
       "gate_escritura": False, "destino": sf.DB, "rol": sf.ROLE, "resultados": resultados, "auditoria": auditoria}
print(json.dumps(out, ensure_ascii=False))
'''


def main():
    filenames = ("calidad_y_grano.sql", "conciliacion_capas.sql")
    sources = [(DIRECTORY / name).read_bytes() for name in filenames]
    stamp = datetime.now(timezone.utc).strftime("fase25ctes%Y%m%d%H%M%S")
    job = {"tag": stamp, "fuentes_sha256": dict(zip(filenames, (sha256(sql).hexdigest() for sql in sources))),
           "casos": cases(*(sql.decode("utf-8") for sql in sources))}
    payload = json.dumps(job).encode("utf-8")
    evidence = json.loads(compose("exec", "-T", "bridge", "python3", "-B", "-c", REMOTE, payload=payload))
    counts = Counter(row["coincide"] for row in evidence["resultados"])
    evidence["resumen"] = {"coincidentes": counts[True], "diferentes": counts[False]}
    print(json.dumps(evidence, ensure_ascii=False, indent=2))
    raise SystemExit(bool(counts[False]))


if __name__ == "__main__":
    main()
