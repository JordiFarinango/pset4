"""Estadísticos por lote contra el desarrollo congelado del champion."""
import numpy as np
import pandas as pd
from scipy.stats import chi2_contingency, ks_2samp, MonteCarloMethod
from sklearn.metrics import roc_auc_score, average_precision_score, brier_score_loss

from src.comparacion import BUSINESS
from src.cupo41 import priorizar
from src.pipeline import CATEGORICAL, NUMERIC, FEATURES


def psi_counts(a,b,smoothing):
    p,q=[(x+smoothing)/(x.sum()+smoothing*len(x)) for x in (np.asarray(a),np.asarray(b))]
    return float(np.sum((q-p)*np.log(q/p)))


def holm(p):
    order=sorted((v,k) for k,v in p.items() if v is not None)
    result=dict.fromkeys(p)
    maximum=0.0
    for index,(value,key) in enumerate(order):
        maximum=min(1.,max(maximum,(len(order)-index)*value))
        result[key]=maximum
    return result


def categorical(ref, lot, seed, n_draws):
    missing="__FALTANTE__"
    a,b=[x.fillna(missing).value_counts() for x in (ref,lot)]
    names=sorted(set(a.index)|set(b.index))
    matrix=np.asarray([a.reindex(names,fill_value=0),b.reindex(names,fill_value=0)])
    if len(names)<2:
        return matrix,None,None,"Chi-cuadrado degenerado"
    expected=np.outer(matrix.sum(axis=1),matrix.sum(axis=0))/matrix.sum()
    if expected.min()<5:
        method=MonteCarloMethod(n_resamples=n_draws,rng=np.random.default_rng(seed))
        result=chi2_contingency(matrix,correction=False,method=method)
        description="Chi-cuadrado Monte Carlo (márgenes fijos)"
    else:
        result=chi2_contingency(matrix,correction=False)
        description="Chi-cuadrado Pearson"
    return matrix,float(result.statistic),float(result.pvalue),description


def numeric(ref, lot, policy, seed):
    a,b=ref.dropna().to_numpy(),lot.dropna().to_numpy()
    edges=np.unique(np.quantile(a,policy["psi"]["quantiles"]))
    counts=lambda x: np.bincount(np.searchsorted(edges,x,side="left"),minlength=len(edges)+1)
    matrix=np.array([np.r_[counts(a),ref.isna().sum()],np.r_[counts(b),lot.isna().sum()]])
    if min(len(a),len(b))<policy["tests"]["min_nonmissing"]:
        return matrix,None,None,"KS muestra insuficiente"
    support=np.unique(np.r_[a,b])
    if len(support)<=32:
        n_ref,n_lot=len(a),len(b)
        ref_counts=np.bincount(np.searchsorted(support,a),minlength=len(support))
        lot_counts=np.bincount(np.searchsorted(support,b),minlength=len(support))
        total=ref_counts+lot_counts
        draws=np.random.default_rng(seed).multivariate_hypergeometric(total,n_lot,size=policy["tests"]["resamples"])
        observed=float(np.max(np.abs(np.cumsum(ref_counts)/n_ref-np.cumsum(lot_counts)/n_lot)))
        null=np.max(np.abs(np.cumsum(total-draws,axis=1)/n_ref-np.cumsum(draws,axis=1)/n_lot),axis=1)
        p=float((1+np.count_nonzero(null>=observed-1e-12))/(1+len(null)))
        return matrix,observed,p,"KS permutación condicional (soporte discreto)"
    result=ks_2samp(a,b,method="exact")
    return matrix,float(result.statistic),float(result.pvalue),"KS exacto (p aproximada con empates)"


def feature_report(ref, lot, contract, policy, slot):
    rows={}
    for index,key in enumerate(FEATURES.features):
        ref_col,lot_col=ref[key],lot[key]
        seed=policy["tests"]["seed"]+16*slot+index
        rule=contract[key]
        if key in NUMERIC:
            matrix,stat,p,test=numeric(ref_col,lot_col,policy,seed)
            values=lot_col.dropna()
            outside_ref=int((~values.between(ref_col.min(),ref_col.max())).sum())
            invalid=int((~values.isin(rule["enum"])).sum()) if "enum" in rule else int(
                (~values.between(rule.get("minimum",-np.inf),rule.get("maximum",np.inf))).sum())
            unknown=0
        else:
            matrix,stat,p,test=categorical(ref_col,lot_col,seed,policy["tests"]["resamples"])
            values=lot_col.dropna()
            invalid=int((~values.isin(rule["enum"])).sum())
            unknown=int((~values.isin(set(ref_col.dropna()) & set(rule["enum"]))).sum())
            outside_ref=0
        rows[key]={"psi":psi_counts(*matrix,policy["psi"]["smoothing"]),"metodo":test,"estadistico":stat,
                   "p":p if len(lot)>=policy["tests"]["min_lot"] else None,"faltantes":int(lot_col.isna().sum()),
                   "fuera_contrato":invalid,"fuera_rango_entrenamiento":outside_ref,"categorias_desconocidas":unknown,
                   "n":len(lot),"n_referencia":len(ref)}
    adjusted=holm({k:v["p"] for k,v in rows.items()})
    for key,detail in rows.items():
        p=detail["p_holm"]=adjusted[key]
        detail["senal"]=bool(p is not None and p<policy["tests"]["alpha"] and detail["psi"]>=policy["psi"]["alarm"])
        detail["banda_psi"]="alta" if detail["psi"]>=policy["psi"]["alarm"] else (
            "vigilancia" if detail["psi"]>=policy["psi"]["watch"] else "baja")
    return rows


def interval_auc(labels,scores,policy,slot):
    y,score=np.asarray(labels),np.asarray(scores)
    pos,neg=score[y==1],score[y==0]
    if not len(pos) or not len(neg):
        return None,None
    auc=float(roc_auc_score(y,score))
    if min(len(pos),len(neg))<policy["min_class"]:
        return auc,None
    rng=np.random.default_rng(policy["seed"]+slot)
    n=policy["resamples"]
    a,b=rng.choice(pos,(n,len(pos))),rng.choice(neg,(n,len(neg)))
    diff=a[:,:,None]-b[:,None,:]
    draws=(np.count_nonzero(diff>0,axis=(1,2))+.5*np.count_nonzero(diff==0,axis=(1,2)))/(len(pos)*len(neg))
    tail=(1-policy["confidence"])/2
    return auc,[float(v) for v in np.quantile(draws,[tail,1-tail])]


def ms(values):
    return {"n":len(values),"p50_ms":float(np.quantile(values,.5)) if values else None,
            "p95_ms":float(np.quantile(values,.95)) if values else None}


def metrics(lot, forecasts, ref, context, policy, contract, origin, *, auc_interval=interval_auc):
    slot=policy["required_lots"].index(lot)
    data=pd.DataFrame(forecasts).rename(columns={"emision":"emision_utc"}).assign(lote=lot)
    target=data.target.astype(int)
    prob=data.champion
    model_roc,ci=auc_interval(target,prob,policy["auc"],slot)
    counts,edges=np.histogram(prob,bins=np.linspace(0,1,11))
    feature=pd.DataFrame(data.features.tolist(),columns=FEATURES.features)
    cv=context["cv"]
    limit=cv["media"]-policy["auc"]["sd_multiple"]*cv["de"]
    sys=context["telemetria"][lot]
    codes=sys["http_puntuar_estados"]
    errors=sum(500<=s<600 for s in codes)
    business={}
    for strategy in ("champion",BUSINESS,"sin_recordatorios"):
        selected=data.index.isin(priorizar(data.assign(score=data[strategy])).index) if strategy in data else np.zeros(len(data),dtype=bool)
        tp=int((selected & target.eq(1)).sum())
        fp=int(selected.sum())-tp
        fn=int(target.sum())-tp
        business[strategy]={"contactos":tp+fp,"tp":tp,"fp":fp,"fn":fn,
             "costo":(policy["business"]["fp"]*fp+policy["business"]["fn"]*fn)/len(data)}
    return {"lote":lot,"protocolo":policy["id"],"linaje":origin,
        "sistema":{"filas":len(data),"inferencia_batch":ms(list(dict.fromkeys(data.latencia_lote_ms))),
           "kestra_http_tarea":ms(sys["kestra_tarea_http_ms"]),"puntuar_http":{"n":len(codes),
               "4xx":sum(400<=s<500 for s in codes),"5xx":errors,"5xx_controlados":sys["http_puntuar_controlados"],
               "5xx_no_controlados":errors-sys["http_puntuar_controlados"]},
           "api_predecir":{"solicitudes_atribuidas":0,"p50_ms":None,"p95_ms":None,"4xx":None,"5xx":None}},
        "modelo":{"roc_auc":model_roc,"roc_auc_ic95":ci,"cv_media":cv["media"],"cv_de":cv["de"],"cv_piso":limit,
           "diferencia_cv":float(model_roc-cv["media"]) if model_roc is not None else None,
           "average_precision":float(average_precision_score(target,prob)) if target.nunique()==2 else None,
           "brier":float(brier_score_loss(target,prob)),"positivas":int(target.sum()),"prevalencia":float(target.mean()),
           "score_media":float(prob.mean()),"score_p10":float(prob.quantile(.1)),"score_p90":float(prob.quantile(.9)),
           "score_hist":{"bordes":edges.tolist(),"conteos":counts.tolist()},
           "recomendaciones_individuales":int(data.decision_individual.sum()),"version":str(data.version.iloc[0]),
           "bajo_cv_confirmado":bool(ci is not None and ci[1]<limit)},
        "negocio":business,"datos":feature_report(ref,feature,contract,policy,slot)}
