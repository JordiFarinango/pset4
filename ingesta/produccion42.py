"""Carga, puntuación y publicación académica con un ledger inmutable."""
import argparse
from contextlib import contextmanager, suppress
from datetime import date, timedelta
from functools import lru_cache
import json
import logging
from pathlib import Path
import re
import sys
from time import perf_counter, sleep

from fastapi import FastAPI, HTTPException
import pandas as pd
from pydantic import BaseModel, ConfigDict
from snowflake.connector.errors import Error

from ingesta.snowflake_io import ROLE, connection, load_destination
from src.api41 import Emision, Modelos, huella, serializar
from src.contrato_datos import InvalidData, require
from src.pipeline import FEATURES

SCHEMA = "PSET4_SINTETICO.SIMULACION_ACADEMICA"
PUBLIC = Path("/publico")
APP = Path("/app/modelos")
MANIFEST = PUBLIC / "manifiesto.json"
TABLES = {"carga": "EMISIONES", "score":"PREDICCIONES", "madurez":"ETIQUETAS"}
SORT = "ORDER BY OBLIGACION"
app = FastAPI(title="PSet4 · Simulación académica")


class Job(BaseModel):
    model_config = ConfigDict(extra="forbid")
    lote: str
    ejecucion: str
    prueba_retry: bool = False


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


@lru_cache
def model():
    return Modelos(read(APP/"serving.json"), APP/"regla.skops", Path("/dev/null/respaldo"))


def meta(lote):
    batch = read(MANIFEST)["lotes"]
    require(lote in batch, "LOTE_NO_CONGELADO")
    return batch[lote]


@contextmanager
def serialized(cur):
    cur.execute("BEGIN")
    try:
        cur.execute(f"UPDATE {SCHEMA}.CONTROL_ESCRITURA SET REVISION=REVISION+1 WHERE SLOT=1")
        require(cur.rowcount == 1,"MUTEX_SIMULACION_INVALIDO")
        yield
        cur.execute("COMMIT")
    except BaseException:
        with suppress(Exception):
            cur.execute("ROLLBACK")
        raise


def table_rows(cur, stage, lot):
    name = TABLES[stage]
    if stage == "madurez":
        cur.execute(f"SELECT OBLIGACION, TO_CHAR(DISPONIBLE_UTC,'YYYY-MM-DD'), TARGET FROM {SCHEMA}.{name} WHERE LOTE=? {SORT}", (lot,))
        rows = [{"obligacion": oid,"disponible": day,"target": y} for oid,day,y in cur.fetchall()]
    else:
        cur.execute(f"SELECT OBLIGACION, DATOS::STRING FROM {SCHEMA}.{name} WHERE LOTE=? {SORT}", (lot,))
        pairs = cur.fetchall()
        rows = [json.loads(body) for _,body in pairs]
        require(all(oid==row["obligacion"] for (oid,_),row in zip(pairs,rows,strict=True)), "CLAVE_FISICA_DIVERGENTE")
    require(len(rows)==len({row["obligacion"] for row in rows}), "CLAVES_DUPLICADAS")
    return rows


def ledger(cur, stage, lot):
    cur.execute(f"SELECT TO_CHAR(CORTE_UTC,'YYYY-MM-DD'), FILAS, HUELLA, EJECUCION FROM {SCHEMA}.LEDGER WHERE LOTE=? AND ETAPA=?", (lot,stage))
    values = cur.fetchmany(2)
    require(len(values)<=1,"LEDGER_DUPLICADO")
    return values[0] if values else None


def read_committed(cur, stage, lot):
    info = ledger(cur,stage,lot)
    if info is None:
        return None
    rows = table_rows(cur,stage,lot)
    require((len(rows),huella(rows))==info[1:3],"CONCILIACION_LEDGER")
    return rows,info


def insert_rows(cur, stage, lot, rows, execution):
    source = "FROM TABLE(FLATTEN(INPUT => PARSE_JSON(?)))"
    body = serializar(rows)
    require(len(body.encode())<850_000, "LOTE_DEMASIADO_GRANDE")
    if stage == "carga":
        body = serializar([{"obligacion":r["obligacion"], "emision":r["emision"], "body":serializar(r)} for r in rows])
        cur.execute(f"""INSERT INTO {SCHEMA}.EMISIONES
            SELECT ?, VALUE:obligacion::STRING, TO_DATE(VALUE:emision::STRING),
            TO_VARIANT(VALUE:body::STRING) {source}""", (lot,body))
    elif stage == "score":
        # JSON interior como texto canónico para cotejar sus bytes sin coerción de VARIANT.
        body = serializar([{"obligacion": row["obligacion"],"version": row["version"],
                           "run_id": row["run_id"],"git_sha": row["git_sha"],"body": serializar(row)} for row in rows])
        require(len(body.encode())<850_000,"LOTE_DEMASIADO_GRANDE")
        cur.execute(f"""INSERT INTO {SCHEMA}.PREDICCIONES
            SELECT ?, VALUE:obligacion::STRING, VALUE:version::STRING, VALUE:run_id::STRING,
            VALUE:git_sha::STRING, ?, TO_VARIANT(VALUE:body::STRING) {source}""",(lot,execution,body))
    else:
        cur.execute(f"""INSERT INTO {SCHEMA}.ETIQUETAS
            SELECT ?, VALUE:obligacion::STRING, TO_DATE(VALUE:disponible::STRING), VALUE:target::INTEGER {source}""",(lot,body))
    require(cur.rowcount==len(rows),"INSERT_INCOMPLETO")


def publish(cur, stage, lot, cutoff, rows, execution):
    signature = huella(rows)
    with serialized(cur):
        old = read_committed(cur,stage,lot)
        if old:
            require((cutoff,len(rows),signature)==old[1][:3],"REPETICION_DIVERGENTE")
            return {"lote":lot,"etapa":stage,"filas":len(rows),"sha256":signature,"original":old[1][3],"reutilizado":True}
        require(not table_rows(cur,stage,lot), "FILAS_HUERFANAS")
        insert_rows(cur,stage,lot,rows,execution)
        insert_id = cur.sfqid
        require(huella(table_rows(cur,stage,lot))==signature, "HUELLA_RELECTURA")
        cur.execute(f"INSERT INTO {SCHEMA}.LEDGER (LOTE,ETAPA,CORTE_UTC,FILAS,HUELLA,EJECUCION) VALUES (?,?,TO_DATE(?),?,?,?)",
                    (lot,stage,cutoff,len(rows),signature,execution))
    return {"lote":lot,"etapa":stage,"filas":len(rows),"sha256":signature,"original":execution,
            "reutilizado":False,"insert_query_id":insert_id,"commit_query_id":cur.sfqid}


def score(cur, job):
    batch = meta(job.lote)
    require(re.fullmatch(r"[A-Za-z0-9_-]{8,50}",job.ejecucion) is not None,"EJECUCION_INVALIDA")
    existing = read_committed(cur,"score",job.lote)
    if existing:
        _,info=existing
        return {"lote":job.lote,"etapa":"score","filas":info[1],"sha256":info[2],"original":info[3],"reutilizado":True}
    origin = read_committed(cur,"carga",job.lote)
    require(origin is not None, "EMISIONES_SIN_LEDGER")
    rows,_ = origin
    source_query = cur.sfqid
    require(len(rows)==batch["filas"] and huella(rows)==batch["emisiones_sha256"],"EMISIONES_DIVERGENTES")
    require(all(batch["inicio"]<=r["emision"]<batch["corte_score"] for r in rows), "EMISION_FUERA_DE_CORTE")
    serving = model()
    predict, version = serving.resolver()
    require((version["version"],version["run_id"])==("1","460a2ac4d2a84f6bae55cce0639177dc") and version["alias"]=="champion",
            "CHAMPION_NO_CONGELADO")
    ref,_ = serving.respaldo("comparador")
    inputs = pd.DataFrame([Emision.model_validate(r["features"]).model_dump() for r in rows],columns=FEATURES.features)
    start=perf_counter()
    scores = predict(inputs)[:,1]
    latency = (perf_counter()-start)*1000
    baseline = ref(inputs)[:,1]
    lineage = {"fuente_emision":SCHEMA+".EMISIONES","query_id_emision":source_query,
               "emisiones_sha256":batch["emisiones_sha256"],"lote_generador":batch["lote_generador"],
               "entrenamiento":serving.config["linaje"]}
    output = [{**row,"champion":float(p),"regla_academica":float(b),"latencia_lote_ms":latency,
               "decision_individual":bool(p>=version["umbral"]),"version":version["version"],"run_id":version["run_id"],
               "git_sha":version["git_sha"],"corte_score":batch["corte_score"],"linaje":lineage,
               "ejecucion_kestra":job.ejecucion,"operacion_real_habilitada":False}
              for row,p,b in zip(rows,scores,baseline,strict=True)]
    result = publish(cur,"score",job.lote,batch["corte_score"],output,job.ejecucion)
    return {**result,"query_id_emisiones":source_query,"version":version["version"]}


def retry(job, audit, work):
    for attempt in range(3):
        try:
            with connection(load_destination(),job,audit=audit) as cur:
                return work(cur)
        except (Error,OSError) as exc:
            if attempt==2:
                raise
            sleep(.5*(attempt+1))


@app.get("/salud")
def salud():
    return {"estado":"ok","operacion_real_habilitada":False}


@app.post("/puntuar")
def puntuar(job: Job):
    audit = []
    try:
        result=retry(job.ejecucion,audit,lambda cur:score(cur,job))
    except (Error,InvalidData,OSError) as exc:
        logging.getLogger("uvicorn.error").warning("score fallo=%s codigo=%s query_id=%s",type(exc).__name__,
            str(exc) if isinstance(exc, InvalidData) else getattr(exc,"errno",None),getattr(exc,"sfqid",None))
        raise HTTPException(503,"No se confirmó el lote") from exc
    logging.getLogger("uvicorn.error").info("score %s",serializar(result))
    if job.prueba_retry and job.lote=="2027-s01" and not result["reutilizado"]:
        logging.getLogger("uvicorn.error").warning("PRUEBA_CORTE_POST_COMMIT %s",job.ejecucion)
        raise HTTPException(503,"Fallo transitorio controlado tras COMMIT")
    return {**result,"auditoria":audit}


def grants(cur):
    cur.execute(f"SHOW GRANTS TO ROLE {ROLE}")
    cols=[col[0].lower() for col in cur.description]
    actual={}
    for row in cur.fetchall():
        obj=dict(zip(cols,row,strict=True))
        name=obj.get("name","")
        if name==SCHEMA or name.startswith(SCHEMA+"."):
            actual.setdefault(name,set()).add(obj["privilege"])
    expected={SCHEMA:{"USAGE"},SCHEMA+".CONTROL_ESCRITURA":{"UPDATE","SELECT"}}
    expected.update({SCHEMA+"."+name:{"INSERT","SELECT"} for name in (*TABLES.values(),"LEDGER")})
    require(actual==expected,"PERMISOS_SIMULACION_DIVERGENTES")
    return {name:sorted(values) for name,values in sorted(actual.items())}


def gate(cur,lot,cutoff):
    info=meta(lot)
    date.fromisoformat(cutoff)
    committed=read_committed(cur,"score",lot)
    require(committed is not None and committed[1][0]==info["corte_score"],"SCORE_NO_SELLADO")
    cur.execute(f"SELECT COUNT(*) FROM {SCHEMA}.ETIQUETAS WHERE LOTE=? AND DISPONIBLE_UTC<=TO_DATE(?)",(lot,cutoff))
    visible=int(cur.fetchone()[0])
    elapsed=cutoff>=info["corte_etiquetas"]
    if not elapsed:
        require(cutoff>=info["corte_score"] and visible==0,"CORTE_INCOHERENTE")
    return {"lote":lot,"corte":cutoff,"corte_madurez":info["corte_etiquetas"],"visibles":visible,
            "score_sha256":committed[1][2],"habilitado":elapsed}


def action(cur,args):
    if args.paso=="cierre":
        cur.execute(f"""SELECT e.LOTE, COUNT(*), COUNT(DISTINCT e.OBLIGACION),
                    COUNT_IF(y.DISPONIBLE_UTC=DATEADD(day,91,e.EMISION_UTC)),
                    COALESCE(COUNT_IF(y.DISPONIBLE_UTC<=DATEADD(day,90,e.EMISION_UTC)),0),
                    COUNT_IF(p.VERSION_MODELO='1' AND p.RUN_ID='460a2ac4d2a84f6bae55cce0639177dc'),
                    COUNT(DISTINCT p.EJECUCION_KESTRA)
                    FROM {SCHEMA}.EMISIONES e
                    JOIN {SCHEMA}.PREDICCIONES p USING (LOTE,OBLIGACION)
                    JOIN {SCHEMA}.ETIQUETAS y USING (LOTE,OBLIGACION)
                    GROUP BY e.LOTE ORDER BY e.LOTE""")
        rows=cur.fetchall()
        require(len(rows)==8 and all(row[1:]==(48,48,48,0,48,1) for row in rows),"CIERRE_CONCILIACION")
        result={lot:dict(zip(("filas","claves","maduras_en_d91","visibles_en_d90","champion_v1","ejecuciones_originales"),counts))
                for lot,*counts in rows}
        cur.execute(f"""SELECT
                    (SELECT COUNT(*) FROM {SCHEMA}.EMISIONES),
                    (SELECT COUNT(*) FROM {SCHEMA}.PREDICCIONES),
                    (SELECT COUNT(*) FROM {SCHEMA}.ETIQUETAS),
                    (SELECT COUNT(*) FROM {SCHEMA}.LEDGER)""")
        require(cur.fetchone()==(384,384,384,24),"CONTEOS_GLOBALES")
        return result
    if args.paso=="permisos":
        return grants(cur)
    if args.paso=="carga":
        grants(cur)
        results=[]
        for lot, batch in read(MANIFEST)["lotes"].items():
            rows=read(PUBLIC/f"{lot}.json")
            require(huella(rows)==batch["emisiones_sha256"],"ARCHIVO_EMISION_DIVERGENTE")
            results.append(publish(cur,"carga",lot,batch["corte_score"],rows,"fase42-fuente"))
        return results
    if args.paso=="puerta":
        return gate(cur,args.lote,args.corte)
    if args.paso=="madurar":
        check=gate(cur,args.lote,args.corte)
        batch=meta(args.lote)
        require(check["habilitado"] and args.corte==batch["corte_etiquetas"],"ETIQUETA_AUN_RESERVADA")
        labels=json.load(sys.stdin)
        require(huella(labels)==batch["etiquetas_sha256"],"HUELLA_CUSTODIA")
        data=read_committed(cur,"score",args.lote)[0]
        require(len(labels)==len(data)==batch["filas"],"GRANO_ETIQUETAS")
        for a,b in zip(labels,data,strict=True):
            available=(date.fromisoformat(b["emision"])+timedelta(days=91)).isoformat()
            require((a["obligacion"],a["disponible"])==(b["obligacion"],available)
                    and a["target"] in (0,1) and available<=args.corte,"MADURACION_INVALIDA")
        result=publish(cur,"madurez",args.lote,args.corte,labels,"fase42-corte-"+args.corte)
        return {**result,"disponibles":gate(cur,args.lote,args.corte)["visibles"]}
    results={}
    for lot, batch in read(MANIFEST)["lotes"].items():
        stages=("carga","score") if args.paso=="scores" else TABLES
        pack={stage:read_committed(cur,stage,lot) for stage in stages}
        require(pack["carga"] is not None and pack["score"] is not None,"LOTE_INCOMPLETO")
        results[lot]={"ledger":{stage:result[1] for stage,result in pack.items() if result is not None}}
        if args.paso=="scores":
            results[lot]["predicciones"]=[{**p,"lote":lot,"regimen":batch["regimen"]} for p in pack["score"][0]]
        if args.paso=="exportar":
            require(pack["madurez"] is not None,"MADURACION_INCOMPLETA")
            a,b=pack["score"][0],pack["madurez"][0]
            require(len(a)==len(b)==batch["filas"],"CONTEO_EXPORTACION")
            require([p["obligacion"] for p in a]==[y["obligacion"] for y in b],"CLAVES_EXPORTACION")
            results[lot]["predicciones"]=[{**p,**y,"lote":lot,"regimen":batch["regimen"]}
                                          for p,y in zip(a,b,strict=True)]
    return results


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("paso",choices=("permisos","carga","puerta","madurar","inventario","scores","exportar","cierre"))
    parser.add_argument("--lote")
    parser.add_argument("--corte")
    args=parser.parse_args()
    audit=[]
    result=retry("fase42-"+args.paso,audit,lambda cur:action(cur,args))
    print(serializar({"resultado":result,"auditoria":audit}))
