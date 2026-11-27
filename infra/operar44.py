"""Operación verificable de la Fase 4.4 hasta la pausa humana."""
import argparse
from datetime import datetime,timedelta,timezone
import json
from pathlib import Path
from time import monotonic,sleep

from infra.operar42 import kestra,run,safe,sample
from infra.prepare_schedule import render

ROOT=Path("docs/evidencia/fase_4_4")
FLOW=Path("kestra/reentrenamiento.yml")
ROUTE="pset4.sintetico/reentrenamiento"
EXEC="executions/"+ROUTE
DOCKER=["docker","compose","-f","docker-compose.reentrenamiento.yml","exec","-T","reentreno"]


def save(path,obj):
    ROOT.mkdir(parents=True,exist_ok=True)
    (ROOT/path).write_bytes((json.dumps(obj,indent=2,ensure_ascii=False,allow_nan=False)+"\n").encode())


def read(path):
    return json.loads((ROOT/path).read_text(encoding="utf-8-sig"))


def put(source,create=False):
    data=source.encode()
    options=["-H","Content-Type: application/x-yaml","--data-binary","@-"]
    validation=kestra("flows/validate",["-X","POST",*options],data)
    save("validacion.json",validation)
    result=kestra("flows" if create else "flows/"+ROUTE,["-X","POST" if create else "PUT",*options],data)
    assert result["id"]=="reentrenamiento"
    return result


def watch(eid,label):
    started=last=monotonic()
    trace=[]
    pressure=0
    while monotonic()-started<480:
        job=kestra("executions/"+eid)
        state=job["state"]["current"]
        if state in {"PAUSED","SUCCESS","FAILED","KILLED","CANCELLED","WARNING"}:
            save(f"kestra-{label}.json",job)
            for t in job["taskRunList"]:
                if t["taskId"] in ("disparador","ajustar","comparar","registrar_decision") and t["state"]["current"]=="SUCCESS":
                    raw=kestra(f"outputs/tasks/{eid}/{t['id']}")
                    save(f"{label}-{t['taskId']}.json",json.loads(raw["body"]))
            save(f"recursos-{label}.json",trace)
            print(label,eid,state,flush=True)
            return job
        if monotonic()-last>=25:
            health=sample()
            trace.append(health)
            pressure=pressure+1 if any(s["memoria_pct"]>90 for s in health["servicios"]) else 0
            safe(health,pressure)
            save(f"recursos-{label}.json",trace)
            last=monotonic()
        sleep(6)
    raise TimeoutError(eid)


def authorize_start():
    snapshot=sample()
    safe(snapshot,0)
    assert snapshot["ram_libre_bytes"]>=5*2**30,"PREFLIGHT_RAM"
    save("preflight-ejecucion.json",snapshot)


def gate():
    authorize_start()
    job=kestra(EXEC,["-X","POST","-F","origen=desempeno"])
    save("inicio-desempeno.json",job)
    job=watch(job["id"],"desempeno")
    result=read("desempeno-disparador.json")
    if result["elegible"]:
        assert job["state"]["current"]=="PAUSED"
    else:
        assert job["state"]["current"]=="SUCCESS"
        assert not any(row["taskId"]=="ajustar" and row["state"]["current"]=="SUCCESS" for row in job["taskRunList"])


def calendar():
    authorize_start()
    assert not read("desempeno-disparador.json")["elegible"]
    source=FLOW.read_text(encoding="utf8")
    instant=(datetime.now(timezone.utc)+timedelta(minutes=3)).replace(second=0,microsecond=0)
    demo=render(source,instant)
    (ROOT/"flujo-demostracion.yml").write_bytes(demo.encode())
    save("calendario-real.json",{"utc_planificado":instant.isoformat(),"corte_virtual":"2029-04-02","cron_original":"15 3 1 * *"})
    save("flujo-demostracion.json",put(demo))
    print("Demo programada UTC",instant.isoformat(),flush=True)
    until=monotonic()+300
    while monotonic()<until:
        records=kestra("executions/search?namespace=pset4.sintetico&flowId=reentrenamiento&size=20")["results"]
        job=next((v for v in records if (v.get("trigger") or {}).get("id")=="demostracion_acotada"
                  and v.get("inputs",{}).get("origen")=="calendario"),None)
        if job is not None:
            save("inicio-calendario.json",job)
            final=watch(job["id"],"calendario")
            save("flujo-restaurado.json",put(source))
            assert final["state"]["current"]=="PAUSED"
            return
        sleep(8)
    save("flujo-restaurado.json",put(source))
    raise TimeoutError("No apareció la ejecución del calendario")


def export(label):
    result=json.loads(run([*DOCKER,"python","-m","reentrenamiento.worker","exportar"]))
    save(f"snowflake-{label}.json",result)
    print(label,sorted(result["resultado"]["eventos"]),len(result["resultado"]["lotes"]),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("paso",choices=("desplegar","desempeno","calendario","exportar","monitor"))
    p.add_argument("--label",default="calendario")
    args=p.parse_args()
    if args.paso=="desplegar":
        save("flujo-base.json",put(FLOW.read_text(encoding="utf8"),create=True))
    elif args.paso=="desempeno":
        gate()
    elif args.paso=="calendario":
        calendar()
    elif args.paso=="monitor":
        watch(read(f"inicio-{args.label}.json")["id"],args.label)
    else:
        export(args.label)
