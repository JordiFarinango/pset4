"""Exportaciones acumuladas desde Snowflake y MLflow sin cambiar las filas anteriores."""
from collections import Counter
import csv
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from shutil import copyfile

import pandas as pd

from infra.experimentar import export_runs
from infra.operar44 import ROOT,read,save
from infra.tracking_experimental import EXPERIMENT,REGISTRY,client

PRE=ROOT/"previos"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def csv_parts(path):
    with path.open(encoding="utf-8-sig",newline="") as stream:
        reader=csv.DictReader(stream)
        return list(reader.fieldnames),list(reader)


def cell(value):
    if isinstance(value,(list,dict)):
        return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"))
    return "" if value is None else value


def combined(name,added,manifest):
    live=Path("docs",name)
    archived=PRE/name
    if not archived.exists():
        assert digest(live)==manifest["previos_sha256"][name]
        copyfile(live,archived)
    assert digest(archived)==manifest["previos_sha256"][name]
    cols,prior=csv_parts(archived)
    columns=list(dict.fromkeys([*cols,*(k for row in added for k in row)]))
    output=StringIO(newline="")
    writer=csv.DictWriter(output,fieldnames=columns,lineterminator="\n")
    writer.writeheader()
    writer.writerows(prior)
    writer.writerows({k:cell(v) for k,v in row.items()} for row in added)
    live.write_bytes(output.getvalue().encode())
    _,result=csv_parts(live)
    assert [{k:r[k] for k in cols} for r in result[:len(prior)]]==prior
    return {"previas":len(prior),"nuevas":len(added),"sha256_actual":digest(live),"sha256_previo":digest(archived)}


def main():
    PRE.mkdir(exist_ok=True)
    manifest=read("manifiesto.json")
    sf=read("snowflake-calendario.json")["resultado"]
    events={k:v["datos"] for k,v in sf["eventos"].items()}
    assert events["escenario"]["previo"]=={"lotes":8,"alertas":21,"activaciones":0}
    assert len(sf["lotes"])==5 and "comparacion" in events
    assert not events["disparador_desempeno"]["elegible"] and events["disparador_calendario"]["elegible"]
    assert sf["eventos"]["escenario"]["ejecucion"]==read("kestra-desempeno.json")["id"]
    original=events["comparacion"]
    stage=events.get("decision",{})
    pred,monitor,alerts=[],[],[]
    monitor_policy=json.loads(Path("config/monitoreo_fase_4_3.json").read_text(encoding="utf8"))
    for lot,wrapper in sf["lotes"].items():
        bundle=wrapper["datos"]
        for row in bundle["predicciones"]:
            item={k:v for k,v in row.items() if k not in {"features","disponible"}}
            pred.append({**item,**row["features"],"etiqueta_disponible_utc":row["disponible"],
                         "regimen":"deriva_persistente","linaje":{"origen":"PSET4_SINTETICO.REENTRENO_ACADEMICO.LOTES",
                         "sha256":wrapper["sha256"],"ciclo":events["ajuste"]["ciclo"]}})
        if "monitoreo" not in bundle:
            continue
        m=bundle["monitoreo"]
        monitor.append({"lote":lot,"protocolo":"monitoreo-v1","filas":m["n"],"roc_auc":m["auc"],"roc_auc_ic95":m["ic_auc"],
                        "cv_piso":m["piso_cv"],"champion_costo":m["costo_champion"],"regla_academica_costo":m["costo_regla"],
                        "brecha_costo":m["brecha"],"features_senal":m["senales"],"version":"1","huella":wrapper["sha256"],
                        "racha_desempeno":m["racha"],"reentrenamiento_elegible":m["activado"],
                        **{f"{f}_{n}":v for f,d in m["features"].items() for n,v in d.items()}})
        for feature in m["senales"]:
            d=m["features"][feature]
            alerts.append({"lote":lot,"codigo":"DERIVA_"+feature,"metrica":"PSI y p de Holm",
                           "valor":{"psi":d["psi"],"p_holm":d["p_holm"]},"umbral":{"psi_min":.25,"p_holm_menor":.05},
                           "ventana":"un lote maduro","severidad":"aviso","destinatario":monitor_policy["recipients"]["data"],
                           "accion":"Investigar distribución y estacionalidad en las próximas ventanas","reentrenamiento_ejecutado":False})
        if m["brecha"]>=monitor_policy["business"]["cost_gap"]:
            alerts.append({"lote":lot,"codigo":"COSTO_SOBRE_REGLA","metrica":"costo champion menos regla",
                           "valor":m["brecha"],"umbral":monitor_policy["business"]["cost_gap"],"ventana":"un lote maduro",
                           "severidad":"aviso","destinatario":monitor_policy["recipients"]["model"],
                           "accion":"Revisar priorización y errores por segmento","reentrenamiento_ejecutado":False})
    assert len(pred)==2000 and len({r["obligacion"] for r in pred})==2000
    totals={name:combined(name,rows,manifest) for name,rows in (
        ("predicciones.csv",pred),("monitoreo.csv",monitor),("alertas.csv",alerts))}
    assert totals["alertas.csv"]["previas"]==21 and totals["monitoreo.csv"]["previas"]==8
    info={"ciclo":events["ajuste"]["ciclo"],"estado":stage.get("estado",original["estado"]),"run_id":original["run_id"],
          "git_sha":original["git_sha"],"origen":original["motivo"],"lote_validacion":original["lote"],"n_ajuste":events["ajuste"]["n"],
          "n_evaluacion":original["n"],"champion_version":original["champion_version"],"challenger_version":original["challenger_version"],
          "auc_champion":original["champion"]["roc_auc"],"auc_challenger":original["challenger"]["roc_auc"],
          "costo_champion":original["champion"]["costo"],"costo_challenger":original["challenger"]["costo"],
          "delta_costo":original["delta_costo"],"ic_delta_costo":cell(original["ic_delta_costo"]),
          "ic_delta_auc":cell(original["ic_delta_auc"]),"elegible_promocion":original["elegible"],
          "decision_humana":stage.get("motivo"),"ejecucion_kestra":sf["eventos"]["comparacion"]["ejecucion"]}
    pd.DataFrame([info]).to_csv("docs/reentrenamientos.csv",index=False,encoding="utf8")
    old=PRE/"corridas.csv"
    if not old.exists():
        assert digest(Path("docs/corridas.csv"))==manifest["previos_sha256"]["corridas.csv"]
        copyfile("docs/corridas.csv",old)
    assert digest(old)==manifest["previos_sha256"]["corridas.csv"]
    trk=client()
    export_runs(trk,trk.get_experiment_by_name(EXPERIMENT).experiment_id)
    before=pd.read_csv(old).set_index("run_id").sort_index()
    after=pd.read_csv("docs/corridas.csv").set_index("run_id")
    pd.testing.assert_frame_equal(before,after.loc[before.index,before.columns],check_dtype=False,rtol=1e-13,atol=1e-15)
    assert set(after.index)-set(before.index)=={original["run_id"]}, "CORRIDAS_ADICIONALES"
    aliases=trk.get_registered_model(REGISTRY).aliases
    assert aliases["challenger"]==original["challenger_version"]
    if not stage:
        assert aliases["champion"]=="1"
    result={"archivos":totals,"corridas_previas":len(before),"corridas_totales":len(after),
            "estados_mlflow":dict(Counter(after.status)),"aliases":aliases,
            "eventos_unicos":len(events),"lotes_nuevos":len(sf["lotes"]),"decision_pendiente":not bool(stage)}
    save("verificacion-exports.json",result)
    print(result)


if __name__=="__main__":
    main()
