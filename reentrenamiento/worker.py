"""Trabajador privado para Kestra. Conserva la pausa y los eventos por ciclo."""
import argparse
from hashlib import sha256
from importlib.metadata import version
import json
import os
from pathlib import Path
import re
from socket import gethostbyname
from tempfile import TemporaryDirectory
from threading import Lock
from urllib.request import urlopen

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import FastAPI,HTTPException
import mlflow
from mlflow.models import infer_signature
import numpy as np
import pandas as pd
from pydantic import BaseModel,ConfigDict
from skops import io as skops

from infra.tracking_experimental import EXPERIMENT,REGISTRY
from reentrenamiento.snow import connect,permissions,read,save
from src.api41 import huella,serializar
from src.contrato_datos import require
from src.reentrenar import compare,detect,features,fit_same,probability

DATA=Path("/fase44/datos")
KEYS=Path("/fase44/custodia")
CFG=Path("/monconfig")
REF=Path("/referencia")
STATE=Path("/estado")
GEN="config/reentrenamiento_fase_4_4.json"
SER=Path("/app/modelos")
app=FastAPI(title="PSet4 · Reentrenamiento académico",docs_url=None,redoc_url=None,openapi_url=None)
mutex=Lock()
TRUSTED=["src.preprocesamiento.FeatureGuard","numpy.dtype"]


class Request(BaseModel):
    model_config=ConfigDict(extra="forbid")
    ejecucion: str
    origen: str | None=None
    corte: str | None=None
    aprobada: bool | None=None
    motivo: str | None=None
    por: str | None=None
    reanudada_en: str | None=None
    ejecucion_original: str | None=None


def digest(p):
    return sha256(p.read_bytes()).hexdigest()


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def context():
    plan_path=CFG/Path(GEN).name
    monitor_path=CFG/"monitoreo_fase_4_3.json"
    plan,policy,manifest=map(load,(plan_path,monitor_path,DATA/"manifiesto.json"))
    for path,field in ((plan_path,"protocolo_sha256"),(monitor_path,"politica_monitoreo_sha256"),
        (DATA/"ajuste.json","ajuste_sha256"),(DATA/"emision_holdout.json","holdout_emision_sha256"),
        (REF/"desarrollo.parquet","referencia_sha256")):
        require(digest(path)==manifest[field],"FROZEN_HASH")
    return plan,policy,manifest


def identity():
    commit=os.environ["PSET4_REENTRENO_GIT_SHA"]
    require(re.fullmatch("[a-f0-9]{40}",commit) is not None,"GIT_SHA_INVALIDO")
    return commit


def tracker():
    addr=gethostbyname("mlflow")
    uri=f"http://{addr}:5000"
    mlflow.set_tracking_uri(uri)
    mlflow.set_registry_uri(uri)
    return mlflow.MlflowClient(tracking_uri=uri,registry_uri=uri)


def download(trk,uri,folder,expected):
    file=Path(mlflow.artifacts.download_artifacts(artifact_uri=uri,dst_path=folder))/"model.skops"
    require(digest(file)==expected,"ARTEFACTO_MLFLOW_DIVERGENTE")
    return skops.load(file,trusted=TRUSTED)


def base_model(trk,folder,plan):
    base=plan["base"]
    version=trk.get_model_version(REGISTRY,base["champion"])
    require(version.run_id==base["run_id"] and version.status=="READY","CHAMPION_ORIGEN_NO_CONCILIADO")
    serv=load(SER/"serving.json")
    champion=download(trk,f"models:/{REGISTRY}/{base['champion']}",folder,serv["modelos"]["logistica"]["sha256"])
    rule=skops.load(SER/"regla.skops",trusted=[*TRUSTED,"src.comparacion.AcademicRule"])
    return champion,rule


def previous(cur):
    cur.execute("""SELECT LOTE,DATOS FROM PSET4_SINTETICO.MONITOREO_ACADEMICO.MONITOREO
                   WHERE PROTOCOLO='monitoreo-v1' ORDER BY LOTE""")
    values=cur.fetchall()
    require(len({lot for lot,_ in values})==len(values)==8,"MONITOREO_PREVIO_GRANO")
    require(not any(loads["diagnostico"]["reentrenamiento_elegible"] for _,raw in values if (loads:=json.loads(raw))),
            "REENTRENAMIENTO_PREVIO_ACTIVO")
    cur.execute("SELECT COUNT(*) FROM PSET4_SINTETICO.MONITOREO_ACADEMICO.ALERTAS WHERE PROTOCOLO='monitoreo-v1'")
    require(cur.fetchone()==(21,),"ALERTAS_PREVIAS_CONTEO")
    return {"lotes":8,"alertas":21,"activaciones":0}


def eligibility(cur,req,plan,policy,manifest):
    require(req.origen in ("desempeno","calendario") and req.corte==plan["fit_cut"],"CORTE_AJUSTE_INVALIDO")
    recorded=read(cur,"eventos",plan["id"]).get("escenario")
    if recorded:
        scenario=recorded["datos"]
    else:
        fit=load(DATA/"ajuste.json")
        require(all(r["disponible"]<=req.corte for r in fit),"FIT_INMADURO")
        trk=tracker()
        cv=load(REF/"referencia.json")["cv"]
        contract=load(CFG/"contrato_inferencia_fase_3_5.json")["input"]["properties"]
        with TemporaryDirectory() as tmp:
            base,rule=base_model(trk,tmp,plan)
            signals=detect(fit,base.predict_proba,rule.predict_proba,pd.read_parquet(REF/"desarrollo.parquet"),contract,policy,cv)
            before=probability(base.predict_proba,fit)
            references=probability(rule.predict_proba,fit)
        scenario={"previo":previous(cur),"lotes":signals,"plan":manifest["protocolo_sha256"],
                  "activado_desempeno":any(a["activado"] for a in signals),"cv":cv}
        saved={}
        for summary in signals:
            lot=summary["lote"]
            affected=[{**r,"champion":float(p),"regla_academica":float(b),"version":"1",
                       "run_id":plan["base"]["run_id"],"etapa":"vigilancia_preajuste"}
                      for r,p,b in zip(fit,before,references,strict=True) if r["lote"]==lot]
            saved[lot]={"monitoreo":summary,"predicciones":affected}
        save(cur,plan["id"],"escenario",req.ejecucion,scenario,saved)
    eligible=req.origen=="calendario" or scenario["activado_desempeno"]
    stage="disparador_"+req.origen
    stats={"origen":req.origen,"corte":req.corte,"elegible":eligible,"activado_desempeno":scenario["activado_desempeno"]}
    proof=save(cur,plan["id"],stage,req.ejecucion,stats)
    return {**stats,**proof,"lotes":len(scenario["lotes"])}


def train(cur,req,plan,manifest):
    cycle=plan["id"]
    events=read(cur,"eventos",cycle)
    origin=events.get("disparador_"+str(req.origen))
    require(origin is not None and origin["datos"]["elegible"] and req.corte==plan["fit_cut"],"DISPARADOR_AUSENTE")
    if "ajuste" in events:
        return {**events["ajuste"]["datos"],"reutilizado":True}
    fit=load(DATA/"ajuste.json")
    held=load(DATA/"emision_holdout.json")
    require(len(fit)==1600 and len(held)==400 and not ({r["obligacion"] for r in fit}&{r["obligacion"] for r in held}),
            "SPLIT_INCORRECTO")
    require(all(r["disponible"]<=req.corte for r in fit),"ETIQUETAS_AJUSTE_INMADURAS")
    trk=tracker()
    require(trk.get_registered_model(REGISTRY).aliases=={"champion":"1","challenger":"2"},"ALIASES_ORIGINALES")
    eid=trk.get_experiment_by_name(EXPERIMENT).experiment_id
    hits=trk.search_runs([eid],filter_string=f"tags.ciclo = '{cycle}'")
    require(len(hits)<=1,"CORRIDAS_CICLO_DUPLICADAS")
    with TemporaryDirectory() as tmp:
        folder=Path(tmp)
        if hits:
            run=hits[0]
            require(run.info.status=="FINISHED","AJUSTE_PREVIO_INCOMPLETO")
            rid=run.info.run_id
            receipt=load(Path(mlflow.artifacts.download_artifacts(run_id=rid,artifact_path="ajuste.json")))
            require(receipt["train_sha256"]==manifest["ajuste_sha256"] and receipt["git_sha"]==identity(),
                    "RECUPERACION_AJUSTE_DIVERGENTE")
        else:
            base,_=base_model(trk,tmp,plan)
            tags={"fase":"reentrenamiento","motivo":req.origen,"ciclo":cycle,"git.sha":identity(),
                  "mlflow.source.git.commit":identity(),"base.version":"1","train.sha256":manifest["ajuste_sha256"],
                  "protocolo.sha256":manifest["protocolo_sha256"],"kestra.execution":req.ejecucion,
                  "snapshot.snowflake.sha256":manifest["referencia_sha256"],
                  "linaje.fuente":"simulación sintética 2028 con etiquetas maduras; pipeline OBT de fase 3.5"}
            rid=trk.create_run(eid,run_name=cycle,tags=tags).info.run_id
            try:
                fitted=fit_same(base,fit)
                params=fitted.named_steps["model"].get_params()
                require(params==base.named_steps["model"].get_params(),"HIPERPARAMETROS_DISTINTOS")
                for key,value in params.items():
                    trk.log_param(rid,key,str(value))
                example=features(fit[:8])
                modeldir=folder/"candidato"
                mlflow.sklearn.save_model(fitted,str(modeldir),signature=infer_signature(example,fitted.predict_proba(example)),
                    input_example=example,serialization_format="skops",skops_trusted_types=TRUSTED,
                    pyfunc_predict_fn="predict_proba",pip_requirements=[f"{dep}=={version(dep)}" for dep in
                    ["mlflow-skinny","scikit-learn","skops","numpy","pandas","scipy","pyarrow"]])
                receipt={"ciclo":cycle,"run_id":rid,"sha256":digest(modeldir/"model.skops"),
                         "git_sha":identity(),"motivo":req.origen,"corte":req.corte,"n":len(fit),
                         "train_sha256":manifest["ajuste_sha256"],"hiperparametros":params,
                         "lotes":[p[0] for p in plan["training"]],"holdout_excluido":plan["evaluation"]["lot"]}
                trk.log_artifacts(rid,str(modeldir),"modelo")
                trk.log_dict(rid,receipt,"ajuste.json")
                trk.log_metric(rid,"n_train",len(fit))
                trk.set_terminated(rid,"FINISHED")
            except BaseException:
                trk.set_terminated(rid,"FAILED")
                raise
    save(cur,cycle,"ajuste",req.ejecucion,receipt)
    return receipt


def evaluate(cur,req,plan,manifest):
    cycle=plan["id"]
    events=read(cur,"eventos",cycle)
    if "comparacion" in events:
        return {**events["comparacion"]["datos"],"reutilizado":True}
    require("ajuste" in events and req.corte==plan["evaluation"]["mature"],"CORTE_HOLDOUT_INVALIDO")
    fit=events["ajuste"]["datos"]
    trk=tracker()
    run=trk.get_run(fit["run_id"])
    require(run.info.status=="FINISHED","AJUSTE_NO_CONGELADO")
    # Se sellan predicciones de ambos artefactos sobre emisión antes de descifrar outcomes.
    public=load(DATA/"emision_holdout.json")
    with TemporaryDirectory() as t:
        tmp=Path(t)
        base,rule=base_model(trk,t,plan)
        sub=tmp/"candidate"
        sub.mkdir()
        fitted=download(trk,f"runs:/{fit['run_id']}/modelo",str(sub),fit["sha256"])
        a,b,reference=(probability(model.predict_proba,public) for model in (base,fitted,rule))
    seal=huella([[item["obligacion"],float(x),float(y),float(z)] for item,x,y,z in zip(public,a,b,reference,strict=True)])
    proof={"huella_scores":seal,"n":len(public),"run_id":fit["run_id"],"emision_sha256":manifest["holdout_emision_sha256"]}
    save(cur,cycle,"scores_holdout",req.ejecucion,proof)
    sealed=(KEYS/"evaluacion.enc").read_bytes()
    require(sha256(sealed).hexdigest()==manifest["holdout_cifrado_sha256"],"CUSTODIA_DIVERGENTE")
    hidden=json.loads(AESGCM((KEYS/"evaluacion.key").read_bytes()).decrypt(sealed[:12],sealed[12:],cycle.encode()))
    require(huella(hidden)==manifest["lotes"][plan["evaluation"]["lot"]]["huella"],"HOLDOUT_DIVERGENTE")
    require(all(r["disponible"]<=req.corte for r in hidden),"HOLDOUT_INMADURO")
    require([r["obligacion"] for r in hidden]==[r["obligacion"] for r in public],"HOLDOUT_CLAVES")
    report,weeks=compare(hidden,a,b,reference,plan,load(REF/"referencia.json")["cv"])
    rid=fit["run_id"]
    for family in ("champion","challenger"):
        for key,value in report[family].items():
            trk.log_metric(rid,f"{family}_{key}",value)
    versions=[v for v in trk.search_model_versions(f"name = '{REGISTRY}'") if v.run_id==rid]
    require(len(versions)<=1,"VERSION_CICLO_DUPLICADA")
    v=versions[0] if versions else mlflow.register_model(f"runs:/{rid}/modelo",REGISTRY,await_registration_for=60)
    require(v.status=="READY","MODELO_NO_LISTO")
    for key,value in {"fase":"reentrenamiento","familia":"logistica","git.sha":fit["git_sha"],"motivo":fit["motivo"],
                      "sha256":fit["sha256"],"promocion.elegible":str(report["elegible"]).lower()}.items():
        trk.set_model_version_tag(REGISTRY,v.version,key,value)
    original=trk.get_registered_model(REGISTRY).aliases
    require(original.get("champion")=="1" and original.get("challenger") in ("2",v.version),"ALIASES_CAMBIARON")
    trk.set_registered_model_alias(REGISTRY,"challenger",v.version)
    report.update({"lote":plan["evaluation"]["lot"],"corte":req.corte,"champion_version":"1","challenger_version":v.version,
                   "run_id":rid,"git_sha":fit["git_sha"],"huella_scores":seal,"estado":"PENDIENTE_APROBACION",
                   "motivo":fit["motivo"],"linaje":{"ajuste_sha256":fit["train_sha256"],"manifiesto_sha256":manifest["protocolo_sha256"]}})
    trk.log_dict(rid,report,"comparacion.json")
    trk.log_dict(rid,weeks,"utilidad-semanal.json")
    predictions=[{**r,"champion":float(x),"challenger":float(y),"regla_academica":float(z),"version":"1",
                  "challenger_version":v.version,"run_id":plan["base"]["run_id"],"challenger_run_id":rid,
                  "etapa":"holdout_comparacion"} for r,x,y,z in zip(hidden,a,b,reference,strict=True)]
    save(cur,cycle,"comparacion",req.ejecucion,report,{report["lote"]:{"comparacion":report,"predicciones":predictions}})
    return report


def decision(cur,req,plan):
    cycle=plan["id"]
    events=read(cur,"eventos",cycle)
    original = req.ejecucion_original or req.ejecucion
    if original != req.ejecucion:
        require(re.fullmatch("[A-Za-z0-9]{8,50}",original) is not None and req.aprobada is None,
                "RECUPERACION_INVALIDA")
        snapshot = load(STATE/f"pausa-{original}.json")
        require(snapshot["ejecucion"]==original and snapshot["salida"]["onResume"]["aprobada"] is False,
                "RECUPERACION_SOLO_RECHAZO")
        pause=snapshot["salida"]
        req=req.model_copy(update={"aprobada":False,"motivo":pause["onResume"]["motivo"],
                                   "por":pause["resumed"].get("by"),"reanudada_en":pause["resumed"]["on"]})
    require(req.aprobada is not None and req.motivo and req.motivo.strip() and req.reanudada_en,"DECISION_HUMANA_INCOMPLETA")
    require("comparacion" in events and events["comparacion"]["ejecucion"]==original,"EJECUCION_DECISION_INVALIDA")
    report=events["comparacion"]["datos"]
    trk=tracker()
    champion=trk.get_model_version_by_alias(REGISTRY,"champion")
    candidate=report["challenger_version"]
    eligible=req.aprobada and report["elegible"]
    prior=events.get("decision")
    if prior:
        existing=prior["datos"]
        require((req.aprobada,req.motivo.strip(),req.reanudada_en)==(
            existing["aprobada"],existing["motivo"],existing["reanudada_en"]),"DECISION_DIVERGENTE")
        trk.set_tag(report["run_id"],"decision.humana",existing["estado"])
        trk.log_dict(report["run_id"],existing,"decision-humana.json")
        return existing
    if eligible:
        require(champion.version in ("1",candidate),"CHAMPION_CAMBIO_ANTES_DECISION")
        model=trk.get_model_version(REGISTRY,candidate)
        require(model.run_id==report["run_id"] and model.tags.get("promocion.elegible")=="true"
                and model.tags.get("sha256")==events["ajuste"]["datos"]["sha256"],"CANDIDATO_DIVERGENTE")
        trk.set_model_version_tag(REGISTRY,candidate,"train.sha256",events["ajuste"]["datos"]["train_sha256"])
        trk.set_model_version_tag(REGISTRY,candidate,"ciclo",cycle)
        trk.set_model_version_tag(REGISTRY,candidate,"promocion.estado","aprobada")
        try:
            trk.set_registered_model_alias(REGISTRY,"champion",candidate)
            with urlopen("http://api:8000/modelo",timeout=15) as response:
                served=json.load(response)
            require((served.get("alias"),served.get("version"),served.get("run_id"))==
                    ("champion",candidate,model.run_id),"SERVING_NO_CONCILIADO")
        except Exception:
            trk.set_registered_model_alias(REGISTRY,"champion","1")
            trk.set_model_version_tag(REGISTRY,candidate,"promocion.estado","revertida")
            raise
        result={"estado":"PROMOVIDO","champion_version":candidate,"promocion_efectiva":True}
    else:
        require(champion.version=="1","CHAMPION_CAMBIO_ANTES_DECISION")
        result={"estado":"RECHAZADO" if not req.aprobada else "APROBADO_SIN_PROMOCION_POR_CRITERIO",
                "champion_version":"1","promocion_efectiva":False}
    result.update(aprobada=req.aprobada,motivo=req.motivo.strip(),por=req.por,
                  reanudada_en=req.reanudada_en,ejecucion_original=original,
                  challenger_version=candidate,run_id=report["run_id"])
    save(cur,cycle,"decision",req.ejecucion,result)
    trk.set_tag(report["run_id"],"decision.humana",result["estado"])
    trk.log_dict(report["run_id"],result,"decision-humana.json")
    return result


@app.get("/salud")
def health():
    return {"estado":"ok"}


@app.post("/{stage}")
def trigger(stage: str,req: Request):
    require(re.fullmatch("[A-Za-z0-9]{8,50}",req.ejecucion) is not None,"EJECUCION_INVALIDA")
    plan,policy,manifest=context()
    audit=[]
    stages={"disparador":lambda c:eligibility(c,req,plan,policy,manifest),
            "ajustar":lambda c:train(c,req,plan,manifest),"evaluar":lambda c:evaluate(c,req,plan,manifest),
            "decidir":lambda c:decision(c,req,plan)}
    if stage not in stages:
        raise HTTPException(404)
    with mutex,connect(req.ejecucion,audit) as cur:
        result=stages[stage](cur)
    return {**result,"auditoria":audit}


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("paso",choices=("permisos","exportar"))
    options=parser.parse_args()
    audit=[]
    with connect("fase44-"+options.paso,audit) as cur:
        if options.paso=="permisos":
            result=permissions(cur)
        else:
            plan=load(CFG/Path(GEN).name)
            result={kind:read(cur,kind,plan["id"]) for kind in ("eventos","lotes")}
    print(serializar({"resultado":result,"auditoria":audit}))
