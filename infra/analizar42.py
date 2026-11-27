"""Sella decisiones semanales y evalúa solo después de la maduración."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

import pandas as pd
from scipy.stats import ks_2samp
from sklearn.metrics import average_precision_score, brier_score_loss, log_loss, roc_auc_score

from infra.operar42 import EVIDENCE, now, read, save
from src.comparacion import BUSINESS, evaluate_capacity, weekly_scores
from src.cupo41 import priorizar
from src.pipeline import FEATURES


CAPS=(5,10,20)
MODELS=("champion",BUSINESS,"sin_recordatorios")
KEYS=["lote","obligacion"]


def unpack(file):
    obj=read(EVIDENCE/file)["resultado"]
    data=pd.DataFrame(row for lot in obj.values() for row in lot["predicciones"])
    assert len(data)==384 and not data.duplicated(KEYS).any()
    return data.rename(columns={"emision":"emision_utc"}).assign(fold=0)


def policy(data):
    base=weekly_scores(data.assign(target=0))
    by_key={}
    for percent in CAPS:
        for strategy in MODELS:
            key=f"{strategy}_{percent}"
            if strategy=="sin_recordatorios":
                picked=set()
            elif percent==10:
                picked=set(priorizar(data.assign(score=data[strategy])).index)
            else:
                order=base.sort_values(["semana",strategy,"desempate"],ascending=[True,False,True])
                group=order.groupby("semana",sort=False)
                picked=set(order.index[group.cumcount()<group[strategy].transform("size")*percent//100])
            by_key[key]=data.index.isin(picked)
    return data[KEYS].assign(**by_key)


def seal():
    path=EVIDENCE/"priorizacion-por-clave.csv"
    manifest=EVIDENCE/"sello-priorizacion.json"
    assert not path.exists() and not manifest.exists()
    scores=unpack("scores-sin-etiquetas.json")
    assert "target" not in scores and "disponible" not in scores
    decisions=policy(scores)
    decisions.to_csv(path,index=False)
    save(manifest.name,{"utc":now(),"filas":len(decisions),"etiquetas_en_filas":False,
         "sha256_prioridad":sha256(path.read_bytes()).hexdigest(),
         "sha256_scores":sha256((EVIDENCE/"scores-sin-etiquetas.json").read_bytes()).hexdigest(),
         "cupos":list(CAPS),"costo":{"fp":1,"fn":3},"politica":{k:int(v) for k,v in decisions.drop(columns=KEYS).sum().items()}})


def analyze():
    data=unpack("exportacion-snowflake.json")
    pre=read(EVIDENCE/"inventario-antes.json")["resultado"]
    post=read(EVIDENCE/"inventario-despues.json")["resultado"]
    assert pre==post and len(pre)==8 and all(len(x["ledger"])==2 for x in pre.values())
    assert all(row["ledger"]["score"][1]==48 for row in pre.values())
    manifest=read(EVIDENCE/"manifiesto.json")
    mature=read(EVIDENCE/"maduracion.json")
    assert len(mature)==8
    assert all(v["anticipado"]["resultado"]["visibles"]==0 and v["maduracion"]["resultado"]["disponibles"]==48
               for v in mature.values())
    assert (pd.to_datetime(data.disponible)-pd.to_datetime(data.emision_utc)).dt.days.eq(91).all()
    seal_manifest=read(EVIDENCE/"sello-priorizacion.json")
    decision_file=EVIDENCE/"priorizacion-por-clave.csv"
    assert sha256(decision_file.read_bytes()).hexdigest()==seal_manifest["sha256_prioridad"]
    assert sha256((EVIDENCE/"scores-sin-etiquetas.json").read_bytes()).hexdigest()==seal_manifest["sha256_scores"]
    pd.testing.assert_frame_equal(policy(data),pd.read_csv(decision_file))
    utility, weekly=evaluate_capacity(data,["champion",BUSINESS])
    selected=utility[utility.estrategia.isin(MODELS)].copy()
    selected.to_csv(EVIDENCE/"utilidad.csv",index=False)
    weekly[weekly.estrategia.isin(MODELS)].to_csv(EVIDENCE/"utilidad-semanal.csv",index=False)
    decision_cols=policy(data).drop(columns=KEYS)
    features=pd.DataFrame(data.features.tolist(),columns=FEATURES.features)
    records=pd.concat([data.drop(columns=["features","fold"]),features,decision_cols],axis=1)
    records["linaje"]=records.linaje.map(lambda x:json.dumps(x,ensure_ascii=False,separators=(",",":"),sort_keys=True))
    records.rename(columns={"emision_utc":"emision","disponible":"etiqueta_disponible_utc"}).to_csv(
        "docs/predicciones.csv",index=False,encoding="utf-8",float_format="%.17g")
    references=records[records.regimen.eq("regular")]
    output=[]
    for lot,block in records.groupby("lote",sort=True):
        y,p=block.target,block.champion
        row={"lote":lot,"regimen":block.regimen.iloc[0],"n":len(y),"positivas":int(y.sum()),
             "prevalencia":float(y.mean()), "roc_auc":float(roc_auc_score(y,p)) if y.nunique()==2 else None,
             "average_precision":float(average_precision_score(y,p)) if y.nunique()==2 else None,
             "brier":float(brier_score_loss(y,p)),"log_loss":float(log_loss(y,p,labels=[0,1])),
             "champion_media":float(p.mean()),"contactos_champion_10":int(block.champion_10.sum()),
             "latencia_lote_ms":float(block.latencia_lote_ms.iloc[0]),"corte_evaluacion":manifest["lotes"][lot]["corte_etiquetas"]}
        for name in ("champion","LOG_AREA_M2","LOG_IMPORTE_EMISION"):
            value,reference=block[name].dropna(),references[name].dropna()
            row[f"media_{name}"]=float(value.mean())
            row[f"faltantes_{name}"]=int(block[name].isna().sum())
            row[f"ks_{name}_vs_regulares"]=float(ks_2samp(value,reference).statistic)
        for name in MODELS:
            contacts=block[name+"_10"]
            tp=int((contacts & y.eq(1)).sum())
            fp=int(contacts.sum())-tp
            fn=int(y.sum())-tp
            row["costo_10_"+name]=(fp+3*fn)/len(block)
        output.append(row)
    pd.DataFrame(output).to_csv(EVIDENCE/"monitoreo-por-lote.csv",index=False)
    save("idempotencia.json",{"lotes":len(pre),"claves_unicas":len(data),"filas_por_lote":48,"ledger_original_conservado":True,
                             "huellas_y_conteos_iguales":True,"cero_duplicados":True,
                             "ejecucion_principal":read(EVIDENCE/"kestra-principal.json")["id"],
                             "ejecucion_repeticion":read(EVIDENCE/"kestra-repeticion.json")["id"],
                             "priorizacion_antes_de_etiquetas_verificada":True})
    print(selected[["cupo_pct","estrategia","contactos","fp","fn","costo_simulado","reduccion_relativa"]].round(6).to_string(index=False))
    print(pd.DataFrame(output)[["lote","positivas","roc_auc","brier","media_LOG_AREA_M2","ks_champion_vs_regulares"]].round(5).to_string(index=False))


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("paso",choices=("sellar","evaluar"))
    args=parser.parse_args()
    (seal if args.paso=="sellar" else analyze)()
