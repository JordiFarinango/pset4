"""Escenario de verificación real en un segundo proyecto Compose, sin publicar OBT."""
from datetime import datetime,timezone
import json
from pathlib import Path
import subprocess
from time import monotonic,sleep

from infra.arrancar import environment
from infra.preflight_experimental import safe_start,sample
from infra.operar42 import run

OUT=Path("docs/evidencia/fase_4_5")
PROJECT="pset4-aislado45"
OVERRIDE=Path(".runtime/fase_4_5/aislado.yml")
LABEL="fase45AisladoSpark"
NAMESPACE="pset4.sintetico"


def save(name,value):
    (OUT/name).write_bytes((json.dumps(value,indent=2,ensure_ascii=False,default=str)+"\n").encode())


def prepare():
    env=environment()
    env["PSET4_HTTP_PORT"]="18085"
    env["PSET4_ENABLE_SNOWFLAKE"]="0"
    env["PSET4_WRITE_COHORTS"]=""
    snapshot=sample()
    reasons=safe_start(snapshot)
    save("preflight-aislado.json",{**snapshot,"impedimentos":reasons})
    assert not reasons,reasons
    OVERRIDE.parent.mkdir(parents=True,exist_ok=True)
    OVERRIDE.write_bytes(b"""services:
  bridge:
    image: pset4-synthetic-auditoria:fase25
    volumes:
      - ./dbt:/app/dbt:ro
      - ./ingesta/worker.py:/app/ingesta/worker.py:ro
      - ./infra/prueba_dbt45.py:/app/infra/prueba_dbt45.py:ro
  spark:
    image: pset4-synthetic-spark:latest
""")
    return env


def compose(env,*args,timeout=330,payload=None):
    result=subprocess.run(["docker","compose","-p",PROJECT,"-f","docker-compose.yml","-f",str(OVERRIDE),*args],
                          env=env,input=payload,capture_output=True,timeout=timeout,check=False)
    if result.returncode:
        raise RuntimeError((result.stderr+result.stdout).decode(errors="replace")[-3000:])
    return result.stdout


def kestra(env,route,options=(),data=None):
    shell='curl --silent --show-error --fail-with-body --max-time 30 -u "$KESTRA_ADMIN_EMAIL:$KESTRA_ADMIN_PASSWORD" "$@"'
    call=["docker","exec","-i",PROJECT+"-kestra-1","sh","-c",shell,"sh",*options,
          "http://127.0.0.1:8080/api/v1/main/"+route]
    return json.loads(run(call,data,timeout=38))


def run_flow(env,label,years):
    req=kestra(env,f"executions/{NAMESPACE}/ingesta",["-X","POST","-F","modo=reconciliar","-F","cohortes="+json.dumps(years)])
    save(f"ingesta-{label}-inicio.json",req)
    deadline=monotonic()+240
    while monotonic()<deadline:
        event=kestra(env,"executions/"+req["id"])
        state=event["state"]["current"]
        if state in ("SUCCESS","FAILED","WARNING","CANCELLED","KILLED"):
            save(f"ingesta-{label}.json",event)
            assert state=="SUCCESS",state
            break
        sleep(5)
    else:
        raise TimeoutError(req["id"])
    ids=compose(env,"exec","-T","postgres","psql","-U","kestra","-d","kestra","-Atc",
       f"SELECT id FROM executions WHERE parent_id='{req['id']}' ORDER BY loop_run_index").decode().splitlines()
    assert len(ids)==len(years)
    actual=[]
    for eid in ids:
        execution=kestra(env,"executions/"+eid)
        task=next(t for t in execution["taskRunList"] if t["taskId"]=="verificar")
        value=kestra(env,f"outputs/tasks/{eid}/{task['id']}")
        response=json.loads(value["body"])
        actual.append({"id":eid,"tareas":[(t["taskId"],t["state"]["current"]) for t in execution["taskRunList"]],
                       "respuesta":response})
    save(f"ingesta-{label}-recibos.json",actual)
    print(label,req["id"],[r["respuesta"]["estado"] for r in actual],flush=True)
    return actual


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    env=prepare()
    compose(env,"config","--quiet")
    compose(env,"up","--no-build","--no-recreate","-d","--wait")
    yaml=Path("kestra/ingesta.yml").read_bytes()
    call=["-X","POST","-H","Content-Type: application/x-yaml","--data-binary","@-"]
    save("ingesta-yaml-validado.json",kestra(env,"flows/validate",call,yaml))
    save("ingesta-yaml-desplegado.json",kestra(env,"flows",call,yaml))
    assert all(r["respuesta"]["estado"]=="VERIFICADA" for r in run_flow(env,"reconciliar",list(range(2019,2025))))
    assert run_flow(env,"repetir",[2019])[0]["respuesta"]["estado"]=="YA_VERIFICADA"
    proof=json.loads(compose(env,"exec","-T","bridge","python","-m","infra.prueba_dbt45","build"))
    save("dbt-build-aislado.json",proof)
    print("dbt",len(proof["resultado"]["dbt_resultados"]),"nodos",flush=True)
    spark_verify(env)


def spark_verify(env):
    body=json.dumps({"ejecucion":LABEL,"cohorte":2019,"modo":"cargar"}).encode()
    spark=json.loads(compose(env,"exec","-T","kestra","curl","--silent","--show-error","--fail-with-body","--max-time","220","-X","POST",
        "http://spark:8090/spark","--header","Content-Type: application/json","--data-binary","@-",payload=body))
    save("spark-aislado.json",spark)
    parity=json.loads(compose(env,"exec","-T","bridge","python","-m","infra.prueba_dbt45","verify"))
    save("paridad-aislada.json",parity)
    print("Spark",parity["resultado"],flush=True)


if __name__=="__main__":
    main()
