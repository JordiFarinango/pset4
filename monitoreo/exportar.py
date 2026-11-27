"""Exporta datos persistidos en Snowflake y coteja repetición y fuente."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

import pandas as pd

from monitoreo.operar import read,save,ROOT


def compact(value):
    return json.dumps(value,ensure_ascii=False,separators=(",",":"),sort_keys=True,allow_nan=False)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def main():
    original,replayed=[read(f"snowflake-{label}.json") for label in ("principal","repeticion")]
    first,reuse=[json.loads(read(f"outputs-{label}.json")["body"]) for label in ("principal","repeticion")]
    assert not first["reutilizado"] and reuse["reutilizado"]
    assert first["huellas"]==reuse["huellas"] and first["ejecuciones_originales"]==reuse["ejecuciones_originales"]
    assert original["monitoreo"]==replayed["monitoreo"] and original["alertas"]==replayed["alertas"]
    ctx=read("referencia.json")
    assert ctx["predicciones_csv_sha256"]==digest(Path("docs/predicciones.csv"))
    assert all(digest(Path("docs/evidencia/fase_4_2")/n)==h for n,h in ctx["sellos"].items())
    alerts=original["alertas"]
    rows,features=[],[]
    for lot,wrapper in original["monitoreo"].items():
        blob=wrapper["datos"]
        row={"lote":lot,"protocolo":blob["protocolo"],"ejecucion_kestra":wrapper["ejecucion"],"huella":wrapper["sha256"],
             "corte_madurez":blob["linaje"]["ledger"]["madurez"]["corte"],"linaje":compact(blob["linaje"]),
             "filas":blob["sistema"]["filas"]}
        for key,value in blob["sistema"].items():
            if isinstance(value,dict):
                row.update({f"{key}_{k}":v for k,v in value.items()})
        for key,value in blob["modelo"].items():
            row[key]=compact(value) if isinstance(value,(dict,list)) else value
        row.update({key:compact(value) if isinstance(value,(dict,list)) else value
                    for key,value in blob["diagnostico"].items()})
        for name,value in blob["negocio"].items():
            row.update({f"{name}_{k}":v for k,v in value.items()})
        for name,detail in blob["datos"].items():
            features.append({"lote":lot,"feature":name,**detail})
            row.update({f"{name}_{k}":v for k,v in detail.items()})
        rows.append(row)
    assert len(rows)==8 and len(features)==64
    alert_rows=[{key:compact(value) if isinstance(value,dict) else value for key,value in a.items()} for a in alerts]
    monitor_path=Path("docs/monitoreo.csv")
    alerts_path=Path("docs/alertas.csv")
    pd.DataFrame(rows).to_csv(monitor_path,index=False)
    pd.DataFrame(alert_rows).to_csv(alerts_path,index=False)
    pd.DataFrame(features).to_csv(ROOT/"deriva-por-feature.csv",index=False)
    verification={"lotes":len(rows),"features_lote":len(features),"alertas":len(alerts),
                  "alertas_por_lote":dict(Counter(a["lote"] for a in alerts)),"proteccion_datos_previos":True,
                  "ejecuciones_originales":first["ejecuciones_originales"],"huellas_y_alertas_repeticion_iguales":True,
                  "monitoreo_csv_sha256":digest(monitor_path),"alertas_csv_sha256":digest(alerts_path),
                  "disparadores_reentrenamiento":sum(r["reentrenamiento_elegible"] for r in rows)}
    save("verificacion-persistencia.json",verification)
    print(verification)


if __name__=="__main__":
    main()
