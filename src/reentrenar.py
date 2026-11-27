"""Ajuste del pipeline congelado, disparador aprobado y comparación pareada."""
from math import ceil

import numpy as np
import pandas as pd
from sklearn.base import clone
from sklearn.metrics import average_precision_score,brier_score_loss,roc_auc_score
from threadpoolctl import threadpool_limits

from monitoreo.deriva import feature_report,interval_auc
from src.comparacion import BUSINESS,evaluate_capacity
from src.pipeline import FEATURES


def features(rows):
    return pd.DataFrame([row["features"] for row in rows],columns=FEATURES.features)


def rank_data(rows,**scores):
    return pd.DataFrame(rows).rename(columns={"emision":"emision_utc"}).assign(fold=0,**scores)


def probability(predict,rows):
    return predict(features(rows))[:,1]


def policy_metrics(data,strategies):
    summary,weekly=evaluate_capacity(data,[*strategies,BUSINESS])
    return summary[summary.cupo_pct.eq(10)],weekly[weekly.cupo_pct.eq(10)]


def stratified_interval(y,score,policy,slot):
    # Versión por bloques de la misma fórmula de fase 4.3 para lotes mayores.
    y,score=np.asarray(y),np.asarray(score)
    pos,neg=score[y==1],score[y==0]
    if min(len(pos),len(neg))<policy["min_class"]:
        return interval_auc(y,score,policy,slot)
    rng=np.random.default_rng(policy["seed"]+slot)
    n=policy["resamples"]
    a,b=rng.choice(pos,(n,len(pos))),rng.choice(neg,(n,len(neg)))
    draws=[]
    for offset in range(0,n,32):
        diff=a[offset:offset+32,:,None]-b[offset:offset+32,None,:]
        statistic=(np.count_nonzero(diff>0,axis=(1,2))+.5*np.count_nonzero(diff==0,axis=(1,2)))/(len(pos)*len(neg))
        draws.extend(statistic)
    tail=(1-policy["confidence"])/2
    return float(roc_auc_score(y,score)),[float(v) for v in np.quantile(draws,[tail,1-tail])]


def detect(rows,base,rule,ref,contract,policy,cv):
    result,streak=[],0
    for i,(lot,x) in enumerate(rank_data(rows).groupby("lote",sort=True)):
        cases=[rows[j] for j in x.index]
        y=x.target
        p=probability(base,cases)
        data=x.assign(champion=p,regla_academica=probability(rule,cases))
        table,_=policy_metrics(data,["champion"])
        costs=table.set_index("estrategia").costo_simulado
        gap=float(costs["champion"]-costs[BUSINESS])
        auc,ci=stratified_interval(y,p,policy["auc"],i)
        floor=cv["media"]-policy["auc"]["sd_multiple"]*cv["de"]
        loss=bool(ci and ci[1]<floor and gap>=policy["business"]["cost_gap"])
        streak=streak+1 if loss else 0
        details=feature_report(ref,features(cases),contract,policy,i)
        result.append({"lote":lot,"n":len(cases),"auc":auc,"ic_auc":ci,"piso_cv":floor,
             "costo_champion":float(costs["champion"]),"costo_regla":float(costs[BUSINESS]),
             "brecha":gap,"features":details,"senales":[k for k,v in details.items() if v["senal"]],
             "perdida_confirmada":loss,"racha":streak,"activado":streak>=policy["retrain"]["consecutive"]})
    return result


def fit_same(base,rows):
    pipeline=clone(base)
    with threadpool_limits(limits=1):
        pipeline.fit(features(rows),[r["target"] for r in rows])
    return pipeline


def compare(rows,base_scores,candidate_scores,rule_scores,plan,cv):
    data=rank_data(rows,champion=base_scores,challenger=candidate_scores,regla_academica=rule_scores)
    table,weekly=policy_metrics(data,["champion","challenger"])
    costs=table.set_index("estrategia")
    y=data.target.to_numpy()
    week=weekly.pivot(index="semana_utc",columns="estrategia",values="costo_simulado")
    # Cada bloque contiene semanas contiguas. Ambos modelos comparten el remuestreo.
    dates=pd.to_datetime(data.emision_utc).dt.to_period("W-SUN").dt.start_time
    groups=[np.flatnonzero(dates.eq(label)) for label in sorted(dates.unique())]
    assert len(groups)==len(week)
    spec=plan["promotion"]
    boot=spec["bootstrap"]
    rng=np.random.default_rng(boot["seed"])
    block=boot["block_weeks"]
    n=len(groups)
    sizes=np.array([len(g) for g in groups])
    delta=(week["challenger"].to_numpy()-week["champion"].to_numpy())*sizes
    cost_draws,auc_draws=[],[]
    for _ in range(boot["replicates"]):
        starts=rng.integers(0,n,size=ceil(n/block))
        selected=((starts[:,None]+np.arange(block))%n).ravel()[:n]
        sample=np.concatenate([groups[i] for i in selected])
        cost_draws.append(float(delta[selected].sum()/sizes[selected].sum()))
        if np.unique(y[sample]).size==2:
            auc_draws.append(roc_auc_score(y[sample],candidate_scores[sample])-roc_auc_score(y[sample],base_scores[sample]))
    tail=(1-boot["confidence"])/2
    cost_ci=[float(v) for v in np.quantile(cost_draws,[tail,1-tail])]
    auc_ci=[float(v) for v in np.quantile(auc_draws,[tail,1-tail])] if auc_draws else None
    delta_cost=float(costs.at["challenger","costo_simulado"]-costs.at["champion","costo_simulado"])
    tolerance=max(spec["auc_noninferiority_floor"],spec["sd_multiplier"]*cv["de"])
    criteria={"minimo_semanas":n>=boot["min_weeks"],"mejora_costo":delta_cost<=-spec["cost_min_gain"],
              "costo_ic_superior_negativo":cost_ci[1]<spec["upper_cost_difference_exclusive"],
              "auc_no_inferior":bool(auc_ci and auc_ci[0]>=-tolerance)}
    def model(name,scores):
        item=costs.loc[name]
        return {"roc_auc":float(roc_auc_score(y,scores)),"average_precision":float(average_precision_score(y,scores)),
                "brier":float(brier_score_loss(y,scores)), "costo":float(item.costo_simulado),
                **{key:int(item[key]) for key in ("contactos","tp","fp","fn")}}
    summary={"champion":model("champion",base_scores),"challenger":model("challenger",candidate_scores),
             "regla":{"costo":float(costs.at[BUSINESS,"costo_simulado"])},
             "n":len(data),"positivas":int(y.sum()),"semanas":n,"delta_costo":delta_cost,"ic_delta_costo":cost_ci,
             "ic_delta_auc":auc_ci,"margen_auc":tolerance,"criterios":criteria,"elegible":all(criteria.values())}
    return summary,weekly.to_dict(orient="records")
