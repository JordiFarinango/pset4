"""Casos deterministas para PSI, corrección, escasez y reglas de alertas."""
from pathlib import Path
import json

import numpy as np
import pandas as pd
import pytest

from monitoreo.alertas import assess
from monitoreo.deriva import categorical,holm,interval_auc,numeric,psi_counts


POLICY=json.loads(Path("config/monitoreo_fase_4_3.json").read_text(encoding="utf-8"))


def test_psi_y_holm():
    assert psi_counts([40,60],[40,60],.5)==0
    assert psi_counts([40,60],[90,10],.5)>.25
    assert holm({"a":.01,"b":.03,"c":.11,"d":None})==pytest.approx({"a":.03,"b":.06,"c":.11,"d":None})


def test_numerica_discreta_y_muestra_insuficiente():
    ref=pd.Series([30]*500+[45]*250+[60]*250)
    small=pd.Series([30]*5+[60]*10+[np.nan])
    counts,stat,p,method=numeric(ref,small,POLICY,7)
    assert counts.sum(axis=1).tolist()==[1000,16]
    assert stat is None and p is None and "insuficiente" in method
    changed=pd.Series([60]*38+[45]*10)
    _,stat,p,method=numeric(ref,changed,POLICY,7)
    assert stat>.5 and p<.01 and "permutación" in method


def test_chi_categorias_raras_y_faltantes():
    ref=pd.Series(["A"]*300+["B"]*20+[None]*5)
    lot=pd.Series(["A"]*42+["X"]*5+[None])
    counts,stat,p,method=categorical(ref,lot,19,999)
    assert counts.shape==(2,4) and stat>20 and p<.05
    assert "Monte Carlo" in method


def test_auc_poca_clase_e_intervalo():
    assert interval_auc([0,0],[.1,.3],POLICY["auc"],0)==(None,None)
    assert interval_auc([0,1],[.1,.3],POLICY["auc"],0)==(1.,None)
    auc,ci=interval_auc([0]*20+[1]*20,[.2]*20+[.7]*20,POLICY["auc"],1)
    assert auc==1 and ci==[1,1]


def sample(sign=True, model_loss=False, gap=0.):
    return {"lote":"2027-s08","datos":{"LOG_AREA_M2":{"senal":sign,"psi":.4,"p_holm":.002,
             "fuera_contrato":0,"categorias_desconocidas":0}},
            "sistema":{"puntuar_http":{"5xx_no_controlados":0,"5xx_controlados":1,"4xx":0},
                       "inferencia_batch":{"n":1,"p95_ms":2000}},
            "modelo":{"bajo_cv_confirmado":model_loss,"roc_auc_ic95":[.2,.4],"cv_piso":.56},
            "negocio":{"champion":{"costo":1+gap},"regla_academica":{"costo":1}}}


def test_deriva_sola_y_error_controlado():
    record=sample()
    events,streak=assess(record,POLICY,1)
    assert {e["codigo"] for e in events}=={"DERIVA_LOG_AREA_M2","FALLO_CONTROLADO"}
    assert record["diagnostico"]["datos"]=="deriva_sin_impacto_observado"
    assert not record["diagnostico"]["reentrenamiento_elegible"] and streak==0
    assert not any(e["reentrenamiento_ejecutado"] for e in events)


def test_dos_ventanas_de_perdida_permiten_revision():
    current=sample(False,True,.10)
    first,k=assess(current,POLICY,0)
    assert k==1 and not current["diagnostico"]["reentrenamiento_elegible"]
    second,n=assess(sample(False,True,.10),POLICY,k)
    assert n==2 and "REVISAR_REENTRENAMIENTO" in [e["codigo"] for e in second]
    assert all(not e["reentrenamiento_ejecutado"] for e in first+second)
