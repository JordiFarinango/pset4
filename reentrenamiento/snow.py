"""Eventos append-only y lotes del nuevo ciclo, serializados por el control académico."""
from contextlib import contextmanager,suppress
import json

from ingesta.snowflake_io import ROLE
from monitoreo.snow import connect
from src.api41 import huella,serializar
from src.contrato_datos import require

SCHEMA="PSET4_SINTETICO.REENTRENO_ACADEMICO"


def permissions(cur):
    cur.execute(f"SHOW GRANTS TO ROLE {ROLE}")
    cols=[col[0].lower() for col in cur.description]
    actual={}
    for row in cur.fetchall():
        obj=dict(zip(cols,row,strict=True))
        name=obj["name"]
        if name==SCHEMA or name.startswith(SCHEMA+"."):
            actual.setdefault(name,set()).add(obj["privilege"])
    expected={SCHEMA:{"USAGE"},SCHEMA+".CONTROL_ESCRITURA":{"SELECT","UPDATE"},
              SCHEMA+".EVENTOS":{"INSERT","SELECT"},SCHEMA+".LOTES":{"INSERT","SELECT"}}
    require(actual==expected,"PERMISOS_FASE44")
    return {k:sorted(v) for k,v in actual.items()}


@contextmanager
def lock(cur):
    cur.execute("BEGIN")
    try:
        cur.execute(f"UPDATE {SCHEMA}.CONTROL_ESCRITURA SET REVISION=REVISION+1 WHERE SLOT=1")
        require(cur.rowcount==1,"CONTROL_ESCRITURA")
        yield
        cur.execute("COMMIT")
    except BaseException:
        with suppress(Exception):
            cur.execute("ROLLBACK")
        raise


def read(cur,kind,cycle):
    table,key=("EVENTOS","ETAPA") if kind=="eventos" else ("LOTES","LOTE")
    execution="EJECUCION" if kind=="eventos" else "NULL"
    cur.execute(f"SELECT {key},HUELLA,DATOS,{execution} FROM {SCHEMA}.{table} WHERE CICLO=? ORDER BY {key}",(cycle,))
    values={}
    for key,signature,body,eid in cur.fetchall():
        payload=json.loads(body)
        require(key not in values and huella(payload)==signature,"RELECTURA_FASE44")
        values[key]={"datos":payload,"sha256":signature,"ejecucion":eid}
    return values


def save(cur,cycle,stage,execution,value,lot_rows=None):
    lot_rows=lot_rows or {}
    with lock(cur):
        saved=read(cur,"eventos",cycle).get(stage)
        if saved is not None:
            require(saved["datos"]==value,"EVENTO_DIVERGENTE")
        else:
            cur.execute(f"INSERT INTO {SCHEMA}.EVENTOS (CICLO,ETAPA,HUELLA,EJECUCION,DATOS) VALUES (?,?,?,?,?)",
                        (cycle,stage,huella(value),execution,serializar(value)))
            require(cur.rowcount==1,"EVENTO_NO_PERSISTIDO")
        current=read(cur,"lotes",cycle) if lot_rows else {}
        for lot,body in lot_rows.items():
            if lot in current:
                require(current[lot]["datos"]==body,"LOTE_DIVERGENTE")
                continue
            cur.execute(f"INSERT INTO {SCHEMA}.LOTES (CICLO,LOTE,HUELLA,DATOS) VALUES (?,?,?,?)",
                        (cycle,lot,huella(body),serializar(body)))
            require(cur.rowcount==1,"LOTE_NO_PERSISTIDO")
        require(read(cur,"eventos",cycle)[stage]["datos"]==value,"EVENTO_RELECTURA")
    return {"etapa":stage,"reutilizado":saved is not None,"commit_query_id":cur.sfqid}
