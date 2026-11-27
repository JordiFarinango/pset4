"""Validación de split, parámetros, remuestreo y señal de desempeño."""
from pathlib import Path
from hashlib import sha256
import json

import numpy as np
from sklearn.base import clone

from monitoreo.deriva import interval_auc
from src.comparacion import candidate
from src.reentrenar import compare,fit_same,stratified_interval


PLAN=json.loads(Path("config/reentrenamiento_fase_4_4.json").read_text(encoding="utf-8"))
POLICY=json.loads(Path("config/monitoreo_fase_4_3.json").read_text(encoding="utf-8"))


def demo_rows():
    from datetime import date,timedelta
    start=date(2029,4,2)
    return [{"lote":"fixture","obligacion":sha256(str(i).encode()).hexdigest(),
             "emision":(start+timedelta(days=(i//10)*7)).isoformat(),"target":int(i%2==1),"importe":100+i,
             "features":{"LOG_IMPORTE_EMISION":4+i/100,"LOG_AREA_M2":5.,
                         "PLAZO_DIAS_SIMULADO":30,"MES_EMISION_SIN":.5,"MES_EMISION_COS":.5,
                         "ZONA_SIMULADA":"Z1","USO_PREDIO":"MIXTO","CANAL_NOTIFICACION":"PAPEL"}}
            for i in range(100)]


def test_champion_no_cambia_al_reajustar():
    model=candidate("logistica",17)[0]
    fitted=fit_same(model,demo_rows())
    assert clone(model).named_steps["model"].get_params()==fitted.named_steps["model"].get_params()
    assert not hasattr(model.named_steps["model"],"coef_") and hasattr(fitted.named_steps["model"],"coef_")


def test_auc_por_bloques_equivale_a_metodo_aprobado():
    rng=np.random.default_rng(292)
    y=np.tile([0,1],24)
    p=rng.uniform(size=len(y))
    assert stratified_interval(y,p,POLICY["auc"],0)==interval_auc(y,p,POLICY["auc"],0)


def test_empate_de_costo_impide_promocion_aunque_auc_no_caiga():
    rows=demo_rows()
    score=np.array([.8 if x["target"] else .2 for x in rows])
    result,_=compare(rows,score,score,.5*np.ones(len(rows)),PLAN,{"de":.002})
    assert result["n"]==100 and result["semanas"]==10
    assert result["delta_costo"]==0 and result["ic_delta_costo"]==[0,0]
    assert not result["elegible"] and result["criterios"]["auc_no_inferior"]


def test_ventana_madura_y_holdout_disjunto_por_fecha():
    from datetime import date,timedelta
    for _,start,end,maturity in PLAN["training"]:
        assert date.fromisoformat(maturity)>=date.fromisoformat(end)+timedelta(days=90)
        assert end<PLAN["evaluation"]["start"]
    assert PLAN["promotion"]["human_required"] and PLAN["calendar"]["regular_disabled"]
