"""Relecturas de Snowflake en sesiones independientes con el rol PSet4."""
from argparse import ArgumentParser
from collections import Counter
import json
import re

import pyarrow as pa
import pyarrow.parquet as pq

from infra.exchange import GOLD, atomic_json, location, read_json
from src.contrato_datos import (
    CONTRACT, OBSERVATION_END, SOURCE_LOT, YEARS, historical_fingerprint, require, schema, source_partition,
    typed_hash, verified_population,
)
from . import snowflake_io as sf
from .worker import export_gold

LAYERS = {
    "RAW": ("OBLIGACIONES", "MOVIMIENTOS"),
    "BRONZE": ("BR_OBLIGACIONES", "BR_MOVIMIENTOS"),
    "SILVER": ("SL_OBLIGACIONES", "SL_MOVIMIENTOS"),
}
KINDS = ("obligaciones", "movimientos")
GOLD_OBJECTS = ("FCT_OBLIGACIONES", "FCT_MOVIMIENTOS", "DIM_FECHA", "DIM_CONTEXTO_SINTETICO")
LINEAGE = ("raw_ejecucion", "obt_ejecucion", "raw_at", "obt_at")


def preflight(cur):
    cur.execute(f"SHOW SCHEMAS IN DATABASE {sf.DB}")
    columns = [col[0].lower() for col in cur.description]
    found = {row[columns.index("name")] for row in cur.fetchall()}
    expected = {"RAW", "BRONZE", "SILVER", "GOLD", "OBT"}
    require(expected <= found, "ESQUEMAS_PSET4_INCOMPLETOS")
    cur.execute(f"SHOW GRANTS TO ROLE {sf.ROLE}")
    columns = [col[0].lower() for col in cur.description]
    grants = []
    for row in cur.fetchall():
        level, name, privilege = (row[columns.index(key)] for key in ("granted_on", "name", "privilege"))
        require(
            (level == "DATABASE" and name == sf.DB) or
            (level == "WAREHOUSE" and name == sf.WAREHOUSE) or
            (level in {"SCHEMA", "TABLE", "VIEW"} and name.startswith(sf.DB + ".")),
            "ROL_CON_PERMISOS_FUERA_DE_PSET4",
        )
        require(privilege in {"USAGE", "CREATE VIEW", "SELECT", "INSERT", "UPDATE", "OWNERSHIP"},
                "ROL_CON_PRIVILEGIO_INESPERADO")
        grants.append({"nivel": level, "objeto": name, "privilegio": privilege})
    require(grants, "ROL_SIN_PERMISOS")
    counts = {}
    for kind, relation in {**sf.TABLES, "ledger": sf.LEDGER}.items():
        cur.execute(f"SELECT COUNT(*) FROM {relation}")
        counts[kind] = cur.fetchone()[0]
    return {"esquemas": sorted(found & expected), "rol": sf.ROLE,
            "database": sf.DB, "warehouse": sf.WAREHOUSE, "permisos": grants, "filas": counts}


def full_table(cur, kind, relation):
    return sf.select_table(cur, kind, f"SELECT {', '.join(schema(kind).names)} FROM {relation}")


def compare_layer(values, source_hashes):
    metadata = {}
    for kind, value, expected in zip(KINDS, values, source_hashes):
        digest = typed_hash(kind, value)
        require(digest == expected, "DIFERENCIA_CAPA_FUENTE")
        keys = CONTRACT["keys"][kind]
        unique = len(set(zip(*(value[key].to_pylist() for key in keys))))
        require(unique == len(value), "CLAVE_DUPLICADA_CAPA")
        metadata[kind] = {"filas": len(value), "huella": digest}
    return metadata


def readback(cur, output):
    year = 2019
    partition, obligations, movements = source_partition(year)
    raw_hashes = [typed_hash(kind, table) for kind, table in zip(KINDS, (obligations, movements))]
    layers = {}
    for layer, names in LAYERS.items():
        values = [full_table(cur, kind, f"{sf.DB}.{layer}.{name}") for kind, name in zip(KINDS, names)]
        layers[layer] = compare_layer(values, raw_hashes)
    layers["GOLD"] = compare_layer(export_gold(cur, year), raw_hashes)
    dimensions_and_facts = {}
    for name in GOLD_OBJECTS:
        cur.execute(f"SELECT COUNT(*) FROM {sf.DB}.GOLD.{name}")
        dimensions_and_facts[name] = cur.fetchone()[0]
    require((dimensions_and_facts["FCT_OBLIGACIONES"], dimensions_and_facts["FCT_MOVIMIENTOS"])
            == (len(obligations), len(movements)), "FILAS_GOLD_FUERA_DE_COHORTE")

    obt = full_table(cur, "obt", sf.TABLES["obt"])
    keys = tuple(zip(obt["LOTE_ID"].to_pylist(), obt["OBLIGACION_ID"].to_pylist()))
    require(len(obt) == len(obligations) == len(set(keys)) and set(obt["ANIO_FISCAL"].to_pylist()) == {year},
            "COHORTE_O_GRANO_OBT")
    digest = typed_hash("obt", obt)
    historic_digest = historical_fingerprint("obt", obt)
    cur.execute(f"""
        SELECT ANIO_FISCAL, PARTITION_ID, RAW_OBL_ROWS, RAW_MOV_ROWS, OBT_ROWS,
               RAW_OBL_SHA, RAW_MOV_SHA, GOLD_OBL_SHA, GOLD_MOV_SHA, OBT_SHA, OBT_PSET3_SHA,
               RAW_EXECUTION, OBT_EXECUTION, TO_VARCHAR(RAW_AT), TO_VARCHAR(OBT_AT)
        FROM {sf.LEDGER}
    """)
    ledger = cur.fetchmany(2)
    expected = (year, partition, len(obligations), len(movements), len(obt),
                *raw_hashes, *raw_hashes, digest, historic_digest)
    require(len(ledger) == 1 and ledger[0][:11] == expected and all(ledger[0][11:]),
            "LEDGER_O_HUELLAS_DISTINTAS")
    pq.write_table(obt, output / "obt-snowflake.parquet", compression=None)
    return {
        "cohorte": year,
        "capas": layers,
        "gold_relaciones": dimensions_and_facts,
        "obt": {"filas": len(obt), "claves_distintas": len(set(keys)), "columnas": len(obt.column_names),
                "huella": digest, "huella_historica": historic_digest,
                "nulos": {name: obt[name].null_count for name in obt.column_names}},
        "ledger": {"filas": len(ledger), "particion": partition, "raw_ejecucion": ledger[0][11],
                   "obt_ejecucion": ledger[0][12], "raw_at": ledger[0][13], "obt_at": ledger[0][14]},
    }


def ledger_publications(cur):
    cur.execute(f"""
        SELECT LOTE_ID, ANIO_FISCAL, PARTITION_ID, RAW_OBL_ROWS, RAW_MOV_ROWS, OBT_ROWS,
               RAW_OBL_SHA, RAW_MOV_SHA, GOLD_OBL_SHA, GOLD_MOV_SHA, OBT_SHA, OBT_PSET3_SHA,
               RAW_EXECUTION, OBT_EXECUTION, TO_VARCHAR(RAW_AT), TO_VARCHAR(OBT_AT)
        FROM {sf.LEDGER} ORDER BY ANIO_FISCAL
    """)
    known = {}
    for lot, year, partition, raw_rows, mov_rows, obt_rows, *metadata in cur.fetchall():
        require(lot == SOURCE_LOT and year in YEARS and year not in known
                and isinstance(partition, str) and re.fullmatch(r"[0-9a-f]{64}", partition)
                and all(value is not None for value in (raw_rows, mov_rows, *metadata[:2], metadata[6], metadata[8])),
                "INVENTARIO_LEDGER_INVALIDO")
        published = metadata[-1] is not None
        publication_fields = (obt_rows, *metadata[2:6], metadata[7], metadata[9])
        require(all((value is not None) == published for value in publication_fields),
                "LEDGER_PUBLICACION_INCONSISTENTE")
        known[year] = {"particion": partition, "publicada": published,
                       "identidad": [partition, raw_rows, mov_rows, obt_rows, *metadata]}
    return known


def verification_path(publication):
    return GOLD / "estado-verificacion" / f"{publication['particion']}.json"


def verified_receipt(publication):
    if not publication["publicada"]:
        return None
    try:
        marker = read_json(verification_path(publication))
    except (FileNotFoundError, json.JSONDecodeError, UnicodeDecodeError):
        return None
    if isinstance(marker, dict) and marker.get("version") == 1 and marker.get("identidad") == publication["identidad"]:
        execution = marker.get("verificada_en_ejecucion")
        if isinstance(execution, str) and re.fullmatch(r"[A-Za-z0-9]{1,64}", execution):
            return execution
    return None


def inventory(cur):
    known = {year: {"particion": publication["particion"], "publicada": publication["publicada"],
                    "verificada": bool(verified_receipt(publication))}
             for year, publication in ledger_publications(cur).items()}
    return {"registradas": known, "pendientes_publicacion": [year for year in YEARS
            if year not in known or not known[year]["publicada"]],
            "pendientes_verificacion": [year for year in known
                                        if known[year]["publicada"] and not known[year]["verificada"]]}


def layer_period(cur, kind, layer, relation, year):
    root = f"{sf.DB}.{layer}"
    columns = ", ".join(f"t.{name}" for name in schema(kind).names)
    if kind == "movimientos":
        obligations = LAYERS[layer][0]
        scope = f"""JOIN {root}.{obligations} o
                    ON o.LOTE_ID=t.LOTE_ID AND o.OBLIGACION_ID=t.OBLIGACION_ID
                    WHERE t.LOTE_ID=? AND o.ANIO_FISCAL=?"""
    else:
        scope = "WHERE t.LOTE_ID=? AND t.ANIO_FISCAL=?"
    return sf.select_table(cur, kind, f"SELECT {columns} FROM {root}.{relation} t {scope}", (SOURCE_LOT, year))


def window(cur, year):
    partition, obligations, movements = source_partition(year)
    hashes = [typed_hash(kind, table) for kind, table in zip(KINDS, (obligations, movements))]
    layers = {layer: compare_layer(
        (layer_period(cur, kind, layer, table, year) for kind, table in zip(KINDS, tables)), hashes
    ) for layer, tables in LAYERS.items()}
    layers["GOLD"] = compare_layer(export_gold(cur, year), hashes)
    obt = sf.period_table(cur, "obt", year)
    keys = CONTRACT["keys"]["obt"]
    obt_keys = set(zip(*(obt[key].to_pylist() for key in keys)))
    require(len(obt) == len(obligations) == len(obt_keys)
            and set(obt["ANIO_FISCAL"].to_pylist()) == {year}, "COHORTE_O_GRANO_OBT")
    digest = typed_hash("obt", obt)
    historic = historical_fingerprint("obt", obt)
    cur.execute(f"""
        SELECT PARTITION_ID, RAW_OBL_ROWS, RAW_MOV_ROWS, OBT_ROWS, RAW_OBL_SHA, RAW_MOV_SHA,
               GOLD_OBL_SHA, GOLD_MOV_SHA, OBT_SHA, OBT_PSET3_SHA, RAW_EXECUTION, OBT_EXECUTION,
               TO_VARCHAR(RAW_AT), TO_VARCHAR(OBT_AT), OBSERVATION_END
        FROM {sf.LEDGER} WHERE LOTE_ID=? AND ANIO_FISCAL=?
    """, (SOURCE_LOT, year))
    rows = cur.fetchmany(2)
    expected = (partition, len(obligations), len(movements), len(obt), *hashes, *hashes, digest, historic)
    require(len(rows) == 1 and rows[0][:10] == expected and all(rows[0][10:14])
            and rows[0][14] == OBSERVATION_END, "LEDGER_O_HUELLAS_DISTINTAS")
    lineage = dict(zip(LINEAGE, rows[0][10:14]))
    return {"cohorte": year, "particion": partition, "capas": layers,
            "obt": {"filas": len(obt), "claves_distintas": len(obt_keys), "columnas": len(obt.column_names),
                    "huella": digest, "huella_historica": historic,
                    "clases": dict(Counter(str(label) for label in obt["TARGET_NO_PAGADA_90D"].to_pylist()))},
            "ledger": lineage}, obt


def verify_window(execution, year, mode):
    require(mode in ("cargar", "reconciliar"), "MODO_VERIFICACION_VENTANA")
    output = location(GOLD, execution, year) / "evidencia"
    with sf.query_evidence(output / "verificar-queries.json") as audit:
        with sf.connection(sf.load_destination(), execution, audit=audit) as cur:
            publication = ledger_publications(cur).get(year)
            if not publication or not publication["publicada"]:
                require(mode == "reconciliar", "VENTANA_SIN_PUBLICACION")
                return {"estado": "SIN_PUBLICACION"}
            checked_by = verified_receipt(publication)
            if checked_by and mode == "reconciliar":
                return {"estado": "YA_VERIFICADA", "particion": publication["particion"],
                        "verificada_en_ejecucion": checked_by}
            result, _ = window(cur, year)
            raw = result["capas"]["RAW"]
            gold = result["capas"]["GOLD"]
            obt = result["obt"]
            identity = [result["particion"], *(raw[k]["filas"] for k in KINDS), obt["filas"],
                        *(raw[k]["huella"] for k in KINDS), *(gold[k]["huella"] for k in KINDS),
                        obt["huella"], obt["huella_historica"], *(result["ledger"][key] for key in LINEAGE)]
            require(identity == publication["identidad"], "PUBLICACION_CAMBIO_DURANTE_VERIFICACION")
    atomic_json(output / "verificar-ventana.json", result)
    marker = verification_path(publication)
    marker.parent.mkdir(parents=True, exist_ok=True)
    atomic_json(marker, {"version": 1, "identidad": identity, "verificada_en_ejecucion": execution})
    return {**result, "estado": "VERIFICADA", "verificada_en_ejecucion": execution}


def population(cur, output, years):
    manifest, _, _ = verified_population()
    partitions = inventory(cur)["registradas"]
    require(set(partitions) == set(years) and all(item["publicada"] for item in partitions.values()),
            "PARTICIONES_ACUMULADAS_INESPERADAS")
    by_year, tables = {}, []
    for year in years:
        report, obt = window(cur, year)
        by_year[year] = report
        tables.append(obt)
        pq.write_table(obt, output / f"obt-{year}.parquet", compression=None)
    population_obt = pa.concat_tables(tables)
    keys = CONTRACT["keys"]["obt"]
    require(len(set(zip(*(population_obt[key].to_pylist() for key in keys)))) == len(population_obt),
            "CLAVE_OBT_DUPLICADA_ENTRE_COHORTES")
    totals = {}
    for layer, names in {**LAYERS, "GOLD": GOLD_OBJECTS[:2]}.items():
        for kind, name in zip(KINDS, names):
            cur.execute(f"SELECT COUNT(*) FROM {sf.DB}.{layer}.{name}")
            count = cur.fetchone()[0]
            require(count == sum(period["capas"][layer][kind]["filas"] for period in by_year.values()),
                    "FILAS_FUERA_DE_COHORTES")
            totals.setdefault(layer, {})[kind] = count
    cur.execute(f"SELECT COUNT(*) FROM {sf.TABLES['obt']}")
    require(cur.fetchone()[0] == len(population_obt), "FILAS_OBT_FUERA_DE_COHORTES")
    dims = {}
    for name, key in zip(GOLD_OBJECTS[2:], ("FECHA_KEY", "CONTEXTO_KEY")):
        cur.execute(f"SELECT COUNT(*), COUNT(DISTINCT {key}) FROM {sf.DB}.GOLD.{name}")
        rows, unique = cur.fetchone()
        require(rows == unique and rows > 0, "GRANO_DIMENSION")
        dims[name] = rows
    classes = dict(Counter(str(label) for label in population_obt["TARGET_NO_PAGADA_90D"].to_pylist()))
    require(set(classes) == {"0", "1"}, "ETIQUETAS_INMADURAS_O_INVALIDAS")
    historical = historical_fingerprint("obt", population_obt)
    if tuple(years) == YEARS:
        require(historical == manifest["hashes"]["obt"] and classes == {"0": 5135, "1": 6865},
                "OBT_COMPLETA_DIVERGENTE")
    pq.write_table(population_obt, output / "obt-snowflake.parquet", compression=None)
    return {"cohortes": by_year, "capas_totales": totals, "dimensiones": dims, "filas_ledger": len(partitions),
            "obt": {"filas": len(population_obt), "claves_distintas": len(population_obt),
                    "columnas": len(population_obt.column_names), "clases": classes,
                    "huella": typed_hash("obt", population_obt), "huella_historica_v1": historical}}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("preflight", "readback", "inventory", "population"))
    parser.add_argument("evidence")
    parser.add_argument("--years", nargs="+", choices=YEARS, type=int)
    args = parser.parse_args()
    if args.mode == "population" and (not args.years or sorted(set(args.years)) != args.years):
        parser.error("population requiere años únicos en orden ascendente")
    require(re.fullmatch(r"[a-zA-Z0-9]{1,50}", args.evidence) is not None, "EVIDENCIA_INVALIDA")
    output = GOLD / "verificacion" / args.evidence
    output.mkdir(parents=True, exist_ok=False)
    try:
        with sf.query_evidence(output / "queries.json") as audit:
            with sf.connection(sf.load_destination(), args.evidence, audit=audit) as cur:
                if args.mode == "population":
                    results = population(cur, output, args.years)
                elif args.mode == "readback":
                    results = readback(cur, output)
                else:
                    results = {"inventory": inventory, "preflight": preflight}[args.mode](cur)
        atomic_json(output / "resultado.json", results)
        print(f"{args.mode}: verificación completada ({args.evidence})")
    except Exception as exc:
        atomic_json(output / "error.json", {
            "tipo": type(exc).__name__, "query_id": getattr(exc, "sfqid", None),
            "errno": getattr(exc, "errno", None), "sqlstate": getattr(exc, "sqlstate", None),
        })
        raise SystemExit(f"{args.mode}: fallo {type(exc).__name__}") from None


if __name__ == "__main__":
    main()
