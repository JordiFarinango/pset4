"""Acciones reproducibles de fase 4.2, con recibos locales y Kestra autenticado."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from time import monotonic, sleep

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import psutil

from infra.preflight_experimental import sample_services
from infra.tracking_experimental import REGISTRY, client

EVIDENCE = Path("docs/evidencia/fase_4_2")
RUNTIME = Path(".runtime/fase_4_2")
FLOW = Path("kestra/produccion_lotes.yml")
NAMESPACE = "pset4.sintetico"
ID = "produccion_lotes"
COMPOSE = ["docker","compose","-f","docker-compose.produccion.yml","exec","-T","produccion-lotes"]
ROUTE = "http://127.0.0.1:8080/api/v1/main/"


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def save(name, data):
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    (EVIDENCE / name).write_bytes((json.dumps(data,indent=2,ensure_ascii=False,allow_nan=False)+"\n").encode())


def now():
    return datetime.now(timezone.utc).isoformat()


def run(args, payload=None, timeout=240):
    child=subprocess.run(args,input=payload,capture_output=True,timeout=timeout,check=False)
    if child.returncode:
        raise RuntimeError((child.stderr+child.stdout).decode(errors="replace")[-2000:])
    return child.stdout


def kestra(route, options=(), payload=None):
    shell='curl --silent --show-error --fail-with-body --max-time 25 -u "$KESTRA_ADMIN_EMAIL:$KESTRA_ADMIN_PASSWORD" "$@"'
    args=["docker","exec","-i","pset4-synthetic-kestra-1","sh","-c",shell,"sh",*options,ROUTE+route]
    return json.loads(run(args,payload,timeout=32))


def snow(step,*args,payload=None):
    return json.loads(run([*COMPOSE,"python","-m","ingesta.produccion42",step,*args],payload,timeout=210))


def deploy():
    yaml=FLOW.read_bytes()
    validate=kestra("flows/validate",["-X","POST","-H","Content-Type: application/x-yaml","--data-binary","@-"],yaml)
    save("kestra-validacion.json",validate)
    created=kestra("flows",["-X","POST","-H","Content-Type: application/x-yaml","--data-binary","@-"],yaml)
    assert (created["id"],created["namespace"])==(ID,NAMESPACE)
    save("kestra-flujo.json",created)


def sample():
    services=sample_services()
    status=run(["docker","inspect","pset4-simulacion-produccion-lotes-1","pset4-tracking-api-1",
                "--format","{{json .State}}"]).splitlines()
    extras=[json.loads(s) for s in status]
    return {"utc":now(),"ram_libre_bytes":psutil.virtual_memory().available,"servicios":services,
            "extras":[{"health":s["Health"]["Status"],"oom":s["OOMKilled"]} for s in extras]}


def safe(snapshot, highs):
    assert snapshot["ram_libre_bytes"]>=2**30
    assert all(s["salud"]=="healthy" and not s["oom"] for s in snapshot["servicios"])
    assert all(s["health"]=="healthy" and not s["oom"] for s in snapshot["extras"])
    assert highs<2,"PRESION_CONSECUTIVA_DOCKER"


def execute(label):
    receipt_name=f"kestra-{label}-inicio.json"
    assert not (EVIDENCE/receipt_name).exists()
    tracker=client()
    assert tracker.get_registered_model(REGISTRY).aliases=={"champion":"1","challenger":"2"}
    baseline=sample()
    safe(baseline,0)
    assert baseline["ram_libre_bytes"]>=5*2**30,"PREFLIGHT_RAM"
    started=kestra(f"executions/{NAMESPACE}/{ID}",["-X","POST","-F","prueba_retry="+str(label=="principal").lower()])
    save(receipt_name,started)
    monitor(started["id"],label,baseline)


def monitor(execution,label,baseline=None):
    began=last=monotonic()
    trace=[] if baseline is None else [baseline]
    highs=0
    while monotonic()-began<900:
        state=kestra(f"executions/{execution}")
        current=state["state"]["current"]
        if current in {"SUCCESS","FAILED","WARNING","KILLED","CANCELLED"}:
            save(f"kestra-{label}.json",state)
            save(f"recursos-{label}.json",trace)
            if current!="SUCCESS":
                raise RuntimeError(f"{execution} terminó {current}")
            outputs=kestra(f"outputs/tasks/{execution}")
            save(f"kestra-{label}-outputs.json",outputs)
            print(f"{label}: {execution} SUCCESS",flush=True)
            return
        if monotonic()-last>=30:
            entry=sample()
            trace.append(entry)
            save(f"recursos-{label}.json",trace)
            highs=highs+1 if any(s["memoria_pct"]>90 for s in entry["servicios"]) else 0
            safe(entry,highs)
            last=monotonic()
        sleep(8)
    raise TimeoutError(execution)


def inventory(label):
    save(f"inventario-{label}.json",snow("inventario"))


def mature():
    public=read(RUNTIME/"publico/manifiesto.json")
    assert (EVIDENCE/"sello-priorizacion.json").is_file(),"PRIORIDAD_SIN_SELLAR"
    first,info=next(iter(public["lotes"].items()))
    try:
        snow("madurar","--lote",first,"--corte",info["corte_score"],payload=b"{}")
    except RuntimeError as exc:
        assert "ETIQUETA_AUN_RESERVADA" in str(exc)
        save("prueba-bloqueo.json",{"utc":now(),"lote":first,"corte":info["corte_score"],
                                   "rechazo":"ETIQUETA_AUN_RESERVADA","custodia_abierta":False})
    else:
        raise RuntimeError("El servidor aceptó una publicación anticipada")
    reports={}
    for lot,batch in public["lotes"].items():
        early=snow("puerta","--lote",lot,"--corte",batch["corte_score"])
        assert early["resultado"]["visibles"]==0 and not early["resultado"]["habilitado"]
        reports[lot]={"anticipado":early}
    save("maduracion.json",reports)
    for lot,batch in public["lotes"].items():
        cutoff=batch["corte_etiquetas"]
        after=snow("puerta","--lote",lot,"--corte",cutoff)
        assert after["resultado"]["habilitado"]
        sealed=(RUNTIME/"custodia"/f"{lot}.aes").read_bytes()
        assert sha256(sealed).hexdigest()==batch["custodia_sha256"]
        key=(RUNTIME/"custodia/custodia.key").read_bytes()
        labels=AESGCM(key).decrypt(sealed[:12],sealed[12:],lot.encode())
        assert sha256(labels).hexdigest()==batch["etiquetas_sha256"]
        active=snow("madurar","--lote",lot,"--corte",cutoff,payload=labels)
        assert active["resultado"]["disponibles"]==batch["filas"]
        reports[lot].update({"al_corte":after,"maduracion":active})
        save("maduracion.json",reports)
        print(f"{lot}: 0 anticipadas, {active['resultado']['disponibles']} al corte",flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paso",choices=("desplegar","principal","repeticion","antes","despues","madurar","scores","exportar","monitor"))
    parser.add_argument("--label",default="principal")
    args=parser.parse_args()
    if args.paso=="desplegar":
        deploy()
    elif args.paso in ("principal","repeticion"):
        execute(args.paso)
    elif args.paso in ("antes","despues"):
        inventory(args.paso)
    elif args.paso=="madurar":
        mature()
    elif args.paso=="scores":
        save("scores-sin-etiquetas.json",snow("scores"))
    elif args.paso=="exportar":
        save("exportacion-snowflake.json",snow("exportar"))
    else:
        monitor(read(EVIDENCE/f"kestra-{args.label}-inicio.json")["id"],args.label)


if __name__=="__main__":
    main()
