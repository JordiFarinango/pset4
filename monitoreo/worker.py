"""Endpoint privado para Kestra y lecturas verificables desde Snowflake."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from fastapi import FastAPI,HTTPException
import pandas as pd
from pydantic import BaseModel, ConfigDict
from snowflake.connector.errors import Error

from monitoreo.alertas import assess
from monitoreo.deriva import metrics
from monitoreo.snow import connect,inputs,permissions,persist,stored
from src.api41 import serializar
from src.contrato_datos import InvalidData,require

CONFIG=Path("/monconfig")
REF=Path("/referencia")
app=FastAPI(title="PSet4 · Monitoreo académico",docs_url=None,redoc_url=None,openapi_url=None)


class Job(BaseModel):
    model_config=ConfigDict(extra="forbid")
    ejecucion: str


def read(p):
    return json.loads(p.read_text(encoding="utf8"))


def calculate(execution,audit):
    require(re.fullmatch("[A-Za-z0-9]{8,50}",execution) is not None,"EJECUCION_INVALIDA")
    policy,context=read(CONFIG/"monitoreo_fase_4_3.json"),read(REF/"referencia.json")
    contract=CONFIG/"contrato_inferencia_fase_3_5.json"
    for file,signature in ((CONFIG/"monitoreo_fase_4_3.json",context["politica_sha256"]),
                            (REF/"desarrollo.parquet",context["desarrollo_sha256"]),
                            (contract,context["contrato_sha256"])):
        require(sha256(file.read_bytes()).hexdigest()==signature,"ARTEFACTO_FUERA_DEL_CONTRATO")
    ref=pd.read_parquet(REF/"desarrollo.parquet")
    monitor,events,streak=[],[],0
    with connect(execution,audit) as cur:
        for lot,rows,origin in inputs(cur,policy,context):
            item=metrics(lot,rows,ref,context,policy,read(contract)["input"]["properties"],origin)
            alerts,streak=assess(item,policy,streak)
            monitor.append(item)
            events.extend(alerts)
        result=persist(cur,policy["id"],execution,monitor,events)
        return {**result,"reentrenamiento_elegible":any(m["diagnostico"]["reentrenamiento_elegible"] for m in monitor),
                "buzon":[{"lote":a["lote"],"codigo":a["codigo"],"severidad":a["severidad"]} for a in events]}


@app.get("/salud")
def salud():
    return {"estado":"ok"}


@app.post("/monitorear")
def monitoring(job: Job):
    audit=[]
    try:
        result=calculate(job.ejecucion,audit)
    except (Error,OSError,InvalidData) as exc:
        import logging
        logging.getLogger("uvicorn.error").warning("monitoreo %s codigo=%s query_id=%s",type(exc).__name__,
            str(exc) if isinstance(exc,InvalidData) else getattr(exc,"errno",None),getattr(exc,"sfqid",None))
        raise HTTPException(503,"Monitoreo no confirmado") from exc
    return {**result,"auditoria":audit}


def exported():
    audit=[]
    with connect("fase43-relectura",audit) as cur:
        a,b=stored(cur,"monitoreo-v1")
    return {"monitoreo":a,"alertas":list(b.values()),"auditoria":audit}


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("paso",choices=("permisos","exportar"))
    args=parser.parse_args()
    if args.paso=="permisos":
        audit=[]
        with connect("fase43-permisos",audit) as cur:
            result=permissions(cur)
        print(serializar({"resultado":result,"auditoria":audit}))
    else:
        print(serializar(exported()))
