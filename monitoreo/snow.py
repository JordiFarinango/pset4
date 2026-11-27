"""Lectura del origen aprobado y escritura serializada en el esquema nuevo."""
from contextlib import contextmanager,suppress
from datetime import date,timedelta
import json

from ingesta.snowflake_io import ROLE,connection,load_destination
from src.api41 import huella,serializar
from src.contrato_datos import require

SOURCE="PSET4_SINTETICO.SIMULACION_ACADEMICA"
SCHEMA="PSET4_SINTETICO.MONITOREO_ACADEMICO"


def connect(execution,audit=None):
    return connection(load_destination(),execution,audit=audit)


def permissions(cur):
    cur.execute(f"SHOW GRANTS TO ROLE {ROLE}")
    cols=[col[0].lower() for col in cur.description]
    found={}
    for raw in cur.fetchall():
        row=dict(zip(cols,raw,strict=True))
        obj=row.get("name","")
        if obj==SCHEMA or obj.startswith(SCHEMA+"."):
            found.setdefault(obj,set()).add(row["privilege"])
    expected={SCHEMA:{"USAGE"},SCHEMA+".CONTROL_ESCRITURA":{"SELECT","UPDATE"},
              SCHEMA+".MONITOREO":{"SELECT","INSERT"},SCHEMA+".ALERTAS":{"SELECT","INSERT"}}
    require(found==expected,"PERMISOS_FASE43")
    return {key:sorted(value) for key,value in found.items()}


def inputs(cur,policy,context):
    cur.execute(f"""SELECT LOTE,ETAPA,TO_CHAR(CORTE_UTC,'YYYY-MM-DD'),FILAS,HUELLA,EJECUCION
                   FROM {SOURCE}.LEDGER WHERE ETAPA IN ('score','madurez') ORDER BY LOTE,ETAPA""")
    rows=cur.fetchall()
    slots=policy["required_lots"]
    require(len(rows)==2*len(slots),"LEDGER_ORIGEN_INCOMPLETO")
    indexed={(lot,stage):{"corte":cut,"filas":n,"sha256":sha,"ejecucion":eid} for lot,stage,cut,n,sha,eid in rows}
    require(set(indexed)=={(lot,stage) for lot in slots for stage in ("score","madurez")},"LEDGER_ORIGEN_GRANO")
    cur.execute(f"""SELECT p.LOTE,p.OBLIGACION,p.DATOS::STRING,y.TARGET,TO_CHAR(y.DISPONIBLE_UTC,'YYYY-MM-DD')
                    FROM {SOURCE}.PREDICCIONES p JOIN {SOURCE}.ETIQUETAS y USING (LOTE,OBLIGACION)
                    ORDER BY p.LOTE,p.OBLIGACION""")
    group={lot:([],[]) for lot in slots}
    for lot,oid,serialized,target,available in cur.fetchall():
        p=json.loads(serialized)
        cutoff=indexed[(lot,"madurez")]["corte"]
        require(oid==p["obligacion"] and target in (0,1),"ORIGEN_PREDICCION_GRANO")
        require(p["version"]=="1" and p["run_id"]=="460a2ac4d2a84f6bae55cce0639177dc","CAMBIO_DE_CHAMPION")
        require((date.fromisoformat(p["emision"])+timedelta(days=91)).isoformat()==available<=cutoff,
                "ETIQUETAS_NO_MADURAS")
        group[lot][0].append(p)
        group[lot][1].append({"obligacion":oid,"disponible":available,"target":target})
    for lot,(pred,labels) in group.items():
        ledgers={stage:indexed[(lot,stage)] for stage in ("score","madurez")}
        require(len({p["obligacion"] for p in pred})==len(pred)==48,"LOTE_ORIGEN_DUPLICADO")
        for stage,content in (("score",pred),("madurez",labels)):
            require(huella(content)==ledgers[stage]["sha256"] and len(content)==ledgers[stage]["filas"],"ORIGEN_DIVERGENTE")
        require(ledgers["score"]["ejecucion"]==context["simulacion"]["ejecucion_principal"],"EJECUCION_ORIGEN_DIVERGENTE")
        yield lot,[{**p,"target":y["target"]} for p,y in zip(pred,labels,strict=True)],{
            "tablas":[SOURCE+".PREDICCIONES",SOURCE+".ETIQUETAS",SOURCE+".LEDGER"],
            "ledger":ledgers,"politica_sha256":context["politica_sha256"],
            "desarrollo_sha256":context["desarrollo_sha256"],"cv_sha256":context["cv"]["sha256"],
            "snapshot_predicciones_sha256":context["predicciones_csv_sha256"]}


@contextmanager
def lock(cur):
    cur.execute("BEGIN")
    try:
        cur.execute(f"UPDATE {SCHEMA}.CONTROL_ESCRITURA SET REVISION=REVISION+1 WHERE SLOT=1")
        require(cur.rowcount==1,"CONTROL_INVALIDO")
        yield
        cur.execute("COMMIT")
    except BaseException:
        with suppress(Exception):
            cur.execute("ROLLBACK")
        raise


def stored(cur,protocol):
    cur.execute(f"SELECT LOTE,EJECUCION_KESTRA,HUELLA,DATOS FROM {SCHEMA}.MONITOREO WHERE PROTOCOLO=? ORDER BY LOTE",(protocol,))
    monitoring={}
    for lot,eid,sha,raw in cur.fetchall():
        data=json.loads(raw)
        require(lot not in monitoring and data["lote"]==lot and data["protocolo"]==protocol and huella(data)==sha,
                "MONITOREO_DIVERGENTE")
        monitoring[lot]={"ejecucion":eid,"sha256":sha,"datos":data}
    cur.execute(f"SELECT LOTE,CODIGO,SEVERIDAD,DATOS FROM {SCHEMA}.ALERTAS WHERE PROTOCOLO=? ORDER BY LOTE,CODIGO",(protocol,))
    alerts={}
    for lot,code,severity,raw in cur.fetchall():
        row=json.loads(raw)
        key=(lot,code)
        require(key not in alerts and (row["lote"],row["codigo"],row["severidad"])==(lot,code,severity) and lot in monitoring,
                "ALERTA_DIVERGENTE")
        alerts[key]=row
    return monitoring,alerts


def persist(cur,protocol,execution,monitoring,alerts):
    expected={item["lote"]:item for item in monitoring}
    events={(a["lote"],a["codigo"]):a for a in alerts}
    require(len(expected)==len(monitoring) and len(events)==len(alerts),"GRANO_MONITOREO")
    with lock(cur):
        history,mailbox=stored(cur,protocol)
        reused=bool(history)
        if reused:
            require({lot:r["datos"] for lot,r in history.items()}==expected and mailbox==events,
                    "REPETICION_MONITOREO_DIVERGENTE")
        else:
            records=[{"lote":lot,"sha":huella(item),"datos":serializar(item)} for lot,item in expected.items()]
            cur.execute(f"""INSERT INTO {SCHEMA}.MONITOREO (LOTE,PROTOCOLO,EJECUCION_KESTRA,HUELLA,DATOS)
                SELECT VALUE:lote::STRING,?,?,VALUE:sha::STRING,VALUE:datos::STRING
                FROM TABLE(FLATTEN(INPUT=>PARSE_JSON(?)))""",(protocol,execution,serializar(records)))
            require(cur.rowcount==len(records),"INSERT_MONITOREO_INCOMPLETO")
            if alerts:
                body=[{"lote":a["lote"],"codigo":a["codigo"],"severidad":a["severidad"],"datos":serializar(a)} for a in alerts]
                cur.execute(f"""INSERT INTO {SCHEMA}.ALERTAS (LOTE,PROTOCOLO,CODIGO,SEVERIDAD,DATOS)
                    SELECT VALUE:lote::STRING,?,VALUE:codigo::STRING,VALUE:severidad::STRING,VALUE:datos::STRING
                    FROM TABLE(FLATTEN(INPUT=>PARSE_JSON(?)))""",(protocol,serializar(body)))
                require(cur.rowcount==len(body),"INSERT_ALERTAS_INCOMPLETO")
            history,mailbox=stored(cur,protocol)
            require({lot:r["datos"] for lot,r in history.items()}==expected and mailbox==events,"RELECTURA_MONITOREO")
    return {"lotes":len(history),"alertas":len(mailbox),"reutilizado":reused,
            "ejecuciones_originales":sorted({r["ejecucion"] for r in history.values()}),
            "huellas":{lot:r["sha256"] for lot,r in history.items()},"commit_query_id":cur.sfqid}
