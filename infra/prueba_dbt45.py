"""Build físico en la base de auditoría y releer Gold/OBT sin publicar."""
import argparse
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import pyarrow.parquet as pq

from infra.exchange import GOLD,SPARK_OUT,atomic_json,digest_file,location
from ingesta import snowflake_io as sf
from ingesta.worker import export_gold,source_details,verify_obt
from src.contrato_datos import historical_fingerprint,read_typed,require,typed_hash

TARGET="PSET4_VALIDACION_AISLADA"
YEAR=2019
LABEL="fase45AisladoSpark"


def before(cur):
    return [sf.read_ledger(cur,year) for year in range(2019,2025)]


def capture(destination,audit):
    with sf.connection(destination,"fase45-control",audit=audit) as cur:
        ledger=before(cur)
        cur.execute(f"SELECT TABLE_SCHEMA,TABLE_NAME,LAST_ALTERED FROM {sf.DB}.INFORMATION_SCHEMA.TABLES "
                    "WHERE TABLE_SCHEMA IN ('RAW','BRONZE','SILVER','GOLD','OBT') ORDER BY TABLE_SCHEMA,TABLE_NAME")
        objects=[[a,b,c.isoformat()] for a,b,c in cur.fetchall()]
    return {"ledger":ledger,"objetos":objects}


def build(destination,audit):
    original=capture(destination,audit)
    password=sf.key_password()
    with TemporaryDirectory() as tmp:
        run=subprocess.run(["dbt","--no-use-colors","build","--target","aislado45","--project-dir","/app/dbt",
            "--profiles-dir","/app/dbt","--target-path",tmp,"--log-path",tmp,"--no-partial-parse"],
            env={**os.environ,"PSET4_DBT_ACCOUNT":destination.account,"PSET4_DBT_QUERY_TAG":"pset4:fase45:dbt-aislado",
                 "DBT_ENV_SECRET_PRIVATE_KEY_PATH":str(sf.SECRETS/"private_key.p8"),
                 "DBT_ENV_SECRET_PRIVATE_KEY_PASSPHRASE":password,"DBT_SEND_ANONYMOUS_USAGE_STATS":"false"},
            capture_output=True,timeout=300,check=False)
        clean=(run.stdout+run.stderr).decode(errors="replace").replace(password,"[REDACTADO]")
        require(run.returncode==0,clean[-3000:])
        results=json.loads((Path(tmp)/"run_results.json").read_text())
        manifest=json.loads((Path(tmp)/"manifest.json").read_text(encoding="utf8"))
    models=[node for node in manifest["nodes"].values() if node["resource_type"]=="model"]
    require(len(models)==8 and all(node["database"].upper()==TARGET for node in models),"DBT_ESCRITURA_FUERA_DEL_DESTINO")
    require(all(node["database"].upper()==sf.DB for node in manifest["sources"].values()),"DBT_FUENTE_DIVERGENTE")
    require(len(results["results"])==17 and all(n["status"] in ("success","pass") for n in results["results"]),"DBT_RESULTADOS")
    final=capture(destination,audit)
    require(original==final,"CAMBIO_EN_OBJETOS_ORIGINALES")
    with sf.connection(destination,"fase45-relectura-aislada",audit=audit) as cur:
        cur.execute(f"SELECT (SELECT COUNT(*) FROM {TARGET}.GOLD.FCT_OBLIGACIONES),"
                    f"(SELECT COUNT(*) FROM {TARGET}.GOLD.FCT_MOVIMIENTOS)")
        counts=cur.fetchone()
        require(counts==(12000,18988),"CONTEOS_GOLD")
        expected,*_=source_details(YEAR)
        obligations,movements=export_gold(cur,YEAR,database=TARGET)
        require((typed_hash("obligaciones",obligations),typed_hash("movimientos",movements))==expected[1:3],"PARIDAD_GOLD")
    root=location(GOLD,LABEL,YEAR)
    root.mkdir(parents=True,exist_ok=True)
    hashes={}
    for name,data in (("obligaciones",obligations),("movimientos",movements)):
        f=root/(name+".parquet")
        pq.write_table(data,f,compression=None)
        hashes[name]=digest_file(f)
    atomic_json(root/"gold.json",{"ejecucion":LABEL,"cohorte":YEAR,"particion":expected[0],
                                 "filas_obligaciones":len(obligations),"archivos":hashes})
    return {"destino":TARGET,"gold_conteos":counts,"relaciones":[n["relation_name"] for n in models],
            "dbt_resultados":results["results"],"consola":clean,"originales_intactos":True,
            "estado_antes":original,"estado_despues":final,"parquet_gold":hashes}


def verify(destination,audit):
    f=location(SPARK_OUT,LABEL,YEAR)/"obt.parquet"
    table=read_typed("obt",f)
    expected,o,m=source_details(YEAR)
    verify_obt(table,o,m)
    with sf.connection(destination,"fase45-contraste-obt",audit=audit) as cur:
        ledger=sf.read_ledger(cur,YEAR)
    require(historical_fingerprint("obt",table)==ledger[-2],"HUELLA_OBT")
    return {"cohorte":YEAR,"filas":len(table),"columnas":len(table.column_names),
            "huella_historica":historical_fingerprint("obt",table),"sha256_parquet":digest_file(f)}


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("paso",choices=("build","verify"))
    args=parser.parse_args()
    audit=[]
    result=(build if args.paso=="build" else verify)(sf.load_destination(),audit)
    print(json.dumps({"resultado":result,"auditoria":audit},ensure_ascii=False,default=str))
