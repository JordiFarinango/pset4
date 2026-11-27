"""Congela referencia de desarrollo y telemetría auténtica de las fases aprobadas."""
from hashlib import sha256
import json
from pathlib import Path
import re

import pandas as pd

from infra.fase33 import load_development
from src.api41 import serializar

RUNTIME = Path(".runtime/fase_4_3")
PRIOR = Path("docs/evidencia/fase_4_2")
POLICY = Path("config/monitoreo_fase_4_3.json")
CONTRACT = Path("config/contrato_inferencia_fase_3_5.json")
CV = Path("docs/evidencia/fase_3_5/calibracion/metricas.csv")


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def telemetry(logs, children, policy):
    by_lot = {lot: {"http_puntuar_estados": [],"http_puntuar_controlados":0,
                     "kestra_tarea_http_ms":[]} for lot in policy["required_lots"]}
    lot = None
    controlled = False
    for row in logs.splitlines():
        if "score {" in row:
            assert lot is None
            lot = json.loads(row.split("score ",1)[1])["lote"]
        elif "PRUEBA_CORTE_POST_COMMIT" in row:
            controlled = True
        else:
            status = re.search(r'"POST /puntuar HTTP/[\d.]+" (\d+)', row)
            if status:
                assert lot in by_lot
                code = int(status[1])
                by_lot[lot]["http_puntuar_estados"].append(code)
                if controlled:
                    expected = policy["known_controlled_http_failure"]
                    assert (lot,code)==(expected["lot"],expected["status"])
                    by_lot[lot]["http_puntuar_controlados"]+=1
                lot, controlled = None,False
    assert lot is None and sum(len(x["http_puntuar_estados"]) for x in by_lot.values())==17
    for collection in children:
        assert len(collection)==len(by_lot)
        # La colección se exportó en orden loop_run_index y cada tarea confirmó un lote.
        for lot,row in zip(by_lot,collection,strict=True):
            assert row["estado"]=="SUCCESS"
            state=row["task"]["state"]
            duration=pd.Timestamp(state["endDate"])-pd.Timestamp(state["startDate"])
            by_lot[lot]["kestra_tarea_http_ms"].append(duration.total_seconds()*1000)
    return by_lot


def main():
    RUNTIME.mkdir(parents=True,exist_ok=True)
    manifest=RUNTIME/"referencia.json"
    if manifest.exists():
        raise SystemExit("La referencia ya está congelada")
    _,X,_=load_development()
    assert len(X)==9510
    ref=RUNTIME/"desarrollo.parquet"
    X.to_parquet(ref,index=False)
    oof=pd.read_csv(CV)
    logistic=oof[(oof.modelo=="logistica") & (oof.fold!="total")]
    assert logistic.fold.tolist()==["2021","2022","2023"]
    logs=PRIOR/"worker-query-ids.log"
    children=[PRIOR/f"kestra-{key}-lotes.json" for key in ("principal","repeticion")]
    ctx=telemetry(logs.read_text(encoding="utf-8-sig"),[read(path) for path in children],read(POLICY))
    meta={"origen":"PSET4_SINTETICO.OBT.OBT_PREDIAL", "n_train":len(X), "desarrollo_sha256":digest(ref),
          "politica_sha256":digest(POLICY),"contrato_sha256":digest(CONTRACT),
          "cv":{"auc_por_fold":dict(zip(logistic.fold,logistic.roc_auc,strict=True)),
                "media":float(logistic.roc_auc.mean()),"de":float(logistic.roc_auc.std(ddof=1)),"sha256":digest(CV)},
          "telemetria":ctx,"fuentes_telemetria":{p.name:digest(p) for p in (logs,*children)},
          "simulacion":read(PRIOR/"idempotencia.json"),"sellos":{name:digest(PRIOR/name) for name in
              ("manifiesto.json","inventario-antes.json","sello-priorizacion.json")},
          "predicciones_csv_sha256":digest(Path("docs/predicciones.csv"))}
    manifest.write_bytes((serializar(meta)+"\n").encode())
    print("Referencia auténtica",len(X),"filas y",len(ctx),"lotes. Política",meta["politica_sha256"])


if __name__=="__main__":
    main()
