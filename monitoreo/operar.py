"""Despliegue de Kestra, recibos y exportación de las tablas del monitoreo."""
import argparse
import json
from pathlib import Path
from time import monotonic,sleep

from infra.operar42 import kestra,run,safe,sample

ROOT=Path("docs/evidencia/fase_4_3")
YAML=Path("kestra/monitoreo.yml")
FLOW="pset4.sintetico/monitoreo"
COMPOSE=["docker","compose","-f","docker-compose.monitoreo.yml"]


def save(name,data):
    ROOT.mkdir(parents=True,exist_ok=True)
    (ROOT/name).write_bytes((json.dumps(data,indent=2,ensure_ascii=False,allow_nan=False)+"\n").encode())


def read(name):
    return json.loads((ROOT/name).read_text(encoding="utf-8-sig"))


def deploy():
    args=["-X","POST","-H","Content-Type: application/x-yaml","--data-binary","@-"]
    raw=YAML.read_bytes()
    save("kestra-validacion.json",kestra("flows/validate",args,raw))
    created=kestra("flows",args,raw)
    assert created["id"]=="monitoreo" and created["namespace"]=="pset4.sintetico"
    save("kestra-flujo.json",created)


def monitor(eid,label,baseline=None):
    trace=[] if baseline is None else [baseline]
    start=last=monotonic()
    pressure=0
    while monotonic()-start<450:
        current=kestra(f"executions/{eid}")
        if current["state"]["current"] in {"SUCCESS","FAILED","KILLED","CANCELLED","WARNING"}:
            save(f"kestra-{label}.json",current)
            save(f"recursos-{label}.json",trace)
            assert current["state"]["current"]=="SUCCESS",(eid,current["state"]["current"])
            task=next(row for row in current["taskRunList"] if row["taskId"]=="calcular_y_publicar")
            save(f"outputs-{label}.json",kestra(f"outputs/tasks/{eid}/{task['id']}"))
            print(label,eid,"SUCCESS",flush=True)
            return
        if monotonic()-last>=30:
            measure=sample()
            pressure=pressure+1 if any(row["memoria_pct"]>90 for row in measure["servicios"]) else 0
            trace.append(measure)
            save(f"recursos-{label}.json",trace)
            safe(measure,pressure)
            last=monotonic()
        sleep(6)
    raise TimeoutError(eid)


def execute(label):
    assert not (ROOT/f"inicio-{label}.json").is_file()
    baseline=sample()
    safe(baseline,0)
    assert baseline["ram_libre_bytes"]>=5*2**30,"PREFLIGHT_RAM"
    started=kestra(f"executions/{FLOW}",["-X","POST","-F","confirmar=true"])
    save(f"inicio-{label}.json",started)
    monitor(started["id"],label,baseline)


def export(label):
    result=json.loads(run([*COMPOSE,"exec","-T","monitoreo-worker","python","-m","monitoreo.worker","exportar"]))
    save(f"snowflake-{label}.json",result)
    print(label,len(result["monitoreo"]),len(result["alertas"]),flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("paso",choices=("desplegar","ejecutar","monitor","exportar"))
    parser.add_argument("--label",choices=("principal","repeticion"),default="principal")
    cfg=parser.parse_args()
    if cfg.paso=="desplegar":
        deploy()
    elif cfg.paso=="ejecutar":
        execute(cfg.label)
    elif cfg.paso=="monitor":
        monitor(read(f"inicio-{cfg.label}.json")["id"],cfg.label)
    else:
        export(cfg.label)
