"""Preflight, bootstrap local y operación reproducible del Kestra aislado."""
from datetime import datetime, timezone
from secrets import token_hex
from shutil import copy2, copytree
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from urllib.request import urlopen
import argparse
import json
import os
import subprocess

import psutil

from fase47a.protocolo import PLAN_SHA, ROOT, approved, digest, window, write_once

RUNTIME = ROOT / ".runtime/fase_4_7a"
EVIDENCE = ROOT / "docs/evidencia/fase_4_7a"
NAMESPACE = "pset4.aislado47a"
COMPOSE = ["compose", "-f", "docker-compose.fase47a.yml"]
OPTIONS = ["-H", "Content-Type: application/x-yaml", "--data-binary", "@-"]
TRACKING = "http://127.0.0.1:15047"
ORIGINAL = {"champion": "1", "challenger": "3"}
REGISTRY = "pset4-predial-urbano-modelo"
EXPERIMENT = "pset4-desempeno-47a"
STOPPABLE = ("pset4-monitoreo-tablero-1", "pset4-monitoreo-monitoreo-worker-1",
             "pset4-simulacion-produccion-lotes-1", "pset4-reentreno-reentreno-1")
ACTIVE = {"CREATED", "RUNNING", "PAUSED", "RESTARTED", "RETRYING", "QUEUED", "KILLING"}


def now():
    return datetime.now(timezone.utc).isoformat()


def save(name, value):
    (EVIDENCE / name).write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                                 encoding="utf-8")


def docker(*args, payload=None, timeout=50):
    env = {**os.environ, "DOCKER_CONFIG": str(ROOT / ".runtime/docker-client")}
    run = subprocess.run(["docker", *args], cwd=ROOT, env=env, check=False, input=payload,
                         capture_output=True, timeout=timeout)
    if run.returncode:
        raise RuntimeError((run.stderr + run.stdout).decode(errors="replace")[-2500:])
    return run.stdout


def kestra(route, options=(), payload=None, *, original=False):
    name = "pset4-synthetic-kestra-1" if original else "pset4-aislado47a-kestra-1"
    cmd = 'curl -sS --fail-with-body --max-time 30 -u "$KESTRA_ADMIN_EMAIL:$KESTRA_ADMIN_PASSWORD" "$@"'
    endpoint = "http://127.0.0.1:8080/api/v1/main/" + route
    return json.loads(docker("exec", "-i", name, "sh", "-c", cmd, "sh", *options, endpoint, payload=payload))


def snapshot(stats=False):
    names = docker("ps", "--filter", "name=pset4-", "--format", "{{.Names}}").decode().split()
    info = docker("inspect", *names, "--format",
                  '{{json .Name}} {{json .Id}} {{json .State}} {{json .Mounts}}').decode()
    out = {}
    for line in info.splitlines():
        raw = json.JSONDecoder()
        fields = []
        for _ in range(4):
            value, end = raw.raw_decode(line.lstrip())
            line = line.lstrip()[end:]
            fields.append(value)
        name, identity, state, mounts = fields
        out[name[1:]] = {"id": identity, "estado": state["Status"], "salud": state.get("Health", {}).get("Status"),
                         "oom": state["OOMKilled"], "mounts": sorted(m["Name"] for m in mounts if m["Type"] == "volume")}
    memory = {}
    if stats:
        memory = dict(line.split() for line in docker("stats", "--no-stream", "--format",
                                                     "{{.Name}} {{.MemPerc}}", timeout=30).decode().splitlines()
                      if line.startswith("pset4-"))
    guest = docker("exec", "pset4-synthetic-kestra-1", "cat", "/proc/meminfo").decode().splitlines()
    guest_available = next(int(line.split()[1]) * 1024 for line in guest if line.startswith("MemAvailable:"))
    return {"utc": now(), "ram_disponible_bytes": psutil.virtual_memory().available,
            "ram_docker_disponible_bytes": guest_available, "servicios": out, "memoria_pct": memory}


def original():
    uri = f"http://127.0.0.1:5004/api/2.0/mlflow/registered-models/get?name={REGISTRY}"
    with urlopen(uri, timeout=15) as response:
        state = json.load(response)
    aliases = {entry["alias"]: entry["version"] for entry in state["registered_model"]["aliases"]}
    assert aliases == ORIGINAL, aliases
    return aliases


def copy_original():
    import mlflow
    from infra.tracking_experimental import client as original_client

    plan = approved()["referencias_congeladas"]
    target = RUNTIME / "origen"
    target.mkdir(exist_ok=True)
    original()
    model = original_client().get_model_version(REGISTRY, "1")
    assert model.run_id == plan["champion_original_run_id"]
    baseline = target / "base"
    if not baseline.is_dir():
        with TemporaryDirectory(dir=RUNTIME) as tmp:
            source = mlflow.artifacts.download_artifacts(artifact_uri=f"models:/{REGISTRY}/1", dst_path=tmp)
            copytree(source, baseline)
    rule = target / "regla.skops"
    if not rule.exists():
        copy2(ROOT / "tests/fixtures/fase_4_1/regla.skops", rule)
    assert digest(baseline / "model.skops") == plan["champion_original_skops_sha256"]
    assert digest(rule) == plan["regla_skops_sha256"]
    return {"version": model.version, "run_id": model.run_id, "skops_sha256": digest(baseline / "model.skops"),
            "regla_sha256": digest(rule)}


def prepare():
    (RUNTIME / "sellos").mkdir(exist_ok=True)
    for filename, keys in {"postgres.env": {"POSTGRES_PASSWORD": token_hex(24)},
                           "kestra.env": {"KESTRA_ADMIN_EMAIL": "aislado47a@pset4.local",
                                          "KESTRA_ADMIN_PASSWORD": "Aa1" + token_hex(24)}}.items():
        path = RUNTIME / filename
        if not path.exists():
            with path.open("x", encoding="utf-8") as file:
                file.writelines(f"{k}={v}\n" for k, v in keys.items())
    save("artefacto-original.json", copy_original())
    docker(*COMPOSE, "config", "--quiet")


def isolated_client():
    import mlflow

    mlflow.set_tracking_uri(TRACKING)
    mlflow.set_registry_uri(TRACKING)
    return mlflow.MlflowClient(tracking_uri=TRACKING, registry_uri=TRACKING)


def seed_registry():
    import mlflow

    c = isolated_client()
    old = c.get_experiment_by_name(EXPERIMENT)
    tags = {"protocolo.sha256": PLAN_SHA}
    os.environ["MLFLOW_ENABLE_ARTIFACTS_PROGRESS_BAR"] = "false"
    eid = old.experiment_id if old else c.create_experiment(EXPERIMENT, tags=tags)
    assert c.get_experiment(eid).tags["protocolo.sha256"] == PLAN_SHA
    replicas = c.search_runs([eid], filter_string="tags.fase = 'replica_original'")
    assert len(replicas) <= 1
    basis = approved()["referencias_congeladas"]
    if replicas:
        rid = replicas[0].info.run_id
        status = replicas[0].info.status
        assert status in {"RUNNING", "FINISHED"}
        if status == "RUNNING":
            with TemporaryDirectory(dir=RUNTIME) as tmp:
                artifact = c.download_artifacts(rid, "modelo/model.skops", tmp)
                assert digest(ROOT / artifact) == basis["champion_original_skops_sha256"]
            c.set_terminated(rid, "FINISHED")
            assert c.get_run(rid).info.status == "FINISHED"
            save("mlflow-recuperacion-replica.json", {"run_id": rid, "estado_previo": status,
                 "estado_final": "FINISHED", "artefacto_reutilizado": True,
                 "skops_sha256": basis["champion_original_skops_sha256"]})
    else:
        rid = c.create_run(eid, run_name="replica-verificada-v1",
                           tags={**tags, "fase": "replica_original", "run.original": basis["champion_original_run_id"]}).info.run_id
        c.log_artifacts(rid, str(RUNTIME / "origen/base"), "modelo")
        c.set_terminated(rid, "FINISHED")
    versions = c.search_model_versions(f"name = '{REGISTRY}'")
    if versions:
        replica = next(v for v in versions if v.run_id == rid)
    else:
        replica = mlflow.register_model(f"runs:/{rid}/modelo", REGISTRY)
    assert replica.version == "1"
    c.set_model_version_tag(REGISTRY, "1", "run.original", basis["champion_original_run_id"])
    c.set_model_version_tag(REGISTRY, "1", "sha256", basis["champion_original_skops_sha256"])
    aliases = c.get_registered_model(REGISTRY).aliases
    if not aliases.get("champion"):
        c.set_registered_model_alias(REGISTRY, "champion", "1")
    assert c.get_model_version_by_alias(REGISTRY, "champion").version == "1"
    with TemporaryDirectory(dir=RUNTIME) as tmp:
        replica_path = mlflow.artifacts.download_artifacts(artifact_uri=f"models:/{REGISTRY}/1", dst_path=tmp)
        assert digest(ROOT / replica_path / "model.skops") == basis["champion_original_skops_sha256"]
    save("mlflow-replica.json", {"experiment_id": eid, "run_id": rid, "version": "1", "uri": TRACKING, **tags})


def deploy():
    for flow in ["reentrenamiento", "monitoreo"]:
        body = (ROOT / f"kestra/{flow}_47a.yml").read_bytes()
        validation = kestra("flows/validate", ["-X", "POST", *OPTIONS], body)
        save(f"kestra-validacion-{flow}.json", validation)
        assert not any(v.get("constraints") for v in validation)
        path = EVIDENCE / f"kestra-flujo-{flow}.json"
        if path.exists():
            created = kestra(f"flows/{NAMESPACE}/{flow}")
            stored = json.loads(path.read_text(encoding="utf-8"))
            assert created["revision"] == stored["revision"], "REVISION_KESTRA_DIVERGENTE"
        else:
            created = kestra("flows", ["-X", "POST", *OPTIONS], body)
        assert (created["id"], created["namespace"]) == (flow, NAMESPACE)
        save(path.name, created)


def healthy(item):
    return item["salud"] == "healthy" and not item["oom"]


def guard_during(active_label, stopped):
    samples = snapshot(stats=True)
    isolated = {k: v for k, v in samples["servicios"].items() if k.startswith("pset4-aislado47a-")}
    core = {f"pset4-aislado47a-{name}-1" for name in ("postgres", "kestra", "mlflow", "worker", "custodia")}
    assert core <= isolated.keys() and all(healthy(s) for s in isolated.values()), "SERVICIO_AISLADO_NO_SALUDABLE"
    assert min(samples["ram_disponible_bytes"], samples["ram_docker_disponible_bytes"]) >= 2**30, "PREFLIGHT_RAM_CRITICA"
    samples["servicios_pausados"] = stopped
    previous = EVIDENCE / f"recursos-{active_label}.json"
    trace = json.loads(previous.read_text(encoding="utf-8")) if previous.exists() else []
    trace.append(samples)
    save(previous.name, trace)
    for name in isolated:
        recent = [float(s["memoria_pct"].get(name, "0%").rstrip("%")) for s in trace[-2:]]
        assert len(recent) < 2 or min(recent) <= 90.0, f"PRESION_CONSECUTIVA_{name}"


def wait_execution(eid, name, stopped, timeout=600):
    began, sampled = monotonic(), 0
    while monotonic() - began < timeout:
        state = kestra(f"executions/{eid}")
        current = state["state"]["current"]
        if current == "PAUSED" or current not in ACTIVE:
            save(f"kestra-{name}.json", state)
            result = kestra(f"outputs/tasks/{eid}")
            save(f"salidas-{name}.json", result)
            return state
        if monotonic() - sampled >= 31:
            guard_during(name, stopped)
            sampled = monotonic()
        sleep(3)
    raise RuntimeError(f"Kestra {eid} sin estado final ni pausa en {timeout}s")


def execute(lot, stopped, *, repeat=False):
    label = f"{lot}-reintento" if repeat else lot
    prior = EVIDENCE / f"inicio-{label}.json"
    if prior.exists():
        started = json.loads(prior.read_text(encoding="utf-8"))
    else:
        spec = window(approved(), lot)
        started = kestra(f"executions/{NAMESPACE}/monitoreo",
                         ["-X", "POST", "-F", f"lote={lot}", "-F", f"corte={spec['maduros_al']}"])
        save(prior.name, started)
    final = wait_execution(started["id"], label, stopped)
    assert final["state"]["current"] == "SUCCESS"
    return final


def children():
    found = kestra(f"executions/search?namespace={NAMESPACE}&size=50")["results"]
    return [item for item in found if (item["namespace"], item["flowId"]) == (NAMESPACE, "reentrenamiento")]


def watch_automatic(last, stopped):
    outputs = kestra(f"outputs/executions/{last['id']}")
    has_alert = outputs["reentrenamiento_elegible"]
    deadline = monotonic() + (45 if has_alert else 12)
    found = children()
    while not found and monotonic() < deadline:
        sleep(3)
        found = children()
    assert len(found) == (1 if has_alert else 0), "CANTIDAD_DE_DISPAROS_DIVERGENTE"
    if not has_alert:
        save("disparador.json", {"alerta_autorizante": False, "ejecuciones_descendientes": found,
                                "monitoreo_ejecucion": last["id"], "verificado_utc": now()})
        return
    start = found[0]
    assert start["trigger"]["id"] == "perdida_confirmada"
    assert start["trigger"]["variables"]["executionId"] == last["id"]
    save("disparador.json", start)
    final = wait_execution(start["id"], "reentrenamiento", stopped)
    assert final["state"]["current"] == "PAUSED" and final["taskRunList"][-1]["taskId"] == "aprobacion_humana"


def inactive(container):
    flow = {"pset4-monitoreo-monitoreo-worker-1": "monitoreo", "pset4-simulacion-produccion-lotes-1": "produccion_lotes",
            "pset4-reentreno-reentreno-1": "reentrenamiento"}.get(container)
    if not flow:
        return True
    results = kestra(f"executions/search?namespace=pset4.sintetico&flowId={flow}&size=50", original=True)["results"]
    return not any(x["state"]["current"] in ACTIVE for x in results)


def hashes_previous():
    names = ("predicciones", "monitoreo", "alertas", "reentrenamientos", "corridas")
    return {file: digest(ROOT / file) for file in [f"docs/{n}.csv" for n in names]}


def reconcile(initial, later, expected_children):
    evidence = json.loads(docker(*COMPOSE, "exec", "-T", "worker", "python", "-m", "fase47a.conciliar", timeout=150))
    save("relectura-snowflake.json", evidence)
    persisted = evidence["snowflake"]
    monitors = persisted["MONITOREO"]
    assert monitors["filas"] == monitors["claves_distintas"] == 2
    assert monitors["items"]["2031-v01"]["ejecucion"] == initial["id"] != later["id"]
    alerts = persisted["ALERTAS"]["items"]
    count = sum(row["datos"]["codigo"] == "REVISAR_REENTRENAMIENTO" for row in alerts.values())
    assert count == expected_children
    events = persisted["EVENTOS"]["items"]
    assert ("ajuste" in events) == bool(count) and "decision" not in events
    save("idempotencia.json", {"inicial": initial["id"], "reintento": later["id"],
                               "monitor_sha256": monitors["items"]["2031-v01"]["sha256"],
                               "monitoreos": monitors["filas"], "alertas": len(alerts), "disparos": count,
                               "eventos": len(events), "duplicados": 0})


def run():
    before = snapshot(stats=True)
    before["aliases"] = original()
    before["exportaciones_sha256"] = hashes_previous()
    info = json.loads(docker("info", "--format", "{{json .}}"))
    before["docker"] = {"cpus": info["NCPU"], "ram_bytes": info["MemTotal"]}
    before["disco_disponible_bytes"] = psutil.disk_usage(str(ROOT)).free
    save("preflight-inicial.json", before)
    assert info["NCPU"] >= 4 and info["MemTotal"] >= 4*2**30 and before["disco_disponible_bytes"] >= 10*2**30
    assert len([v for k, v in before["servicios"].items() if not k.startswith("pset4-aislado47a-")]) == 10
    assert all(healthy(v) for v in before["servicios"].values()), "SERVICIO_INICIAL_NO_SALUDABLE"
    stopped = []
    try:
        for container in STOPPABLE:
            if psutil.virtual_memory().available >= 5*2**30:
                break
            assert inactive(container), f"TRABAJO_ACTIVO_{container}"
            docker("stop", "-t", "20", container)
            stopped.append(container)
        # WSL2 puede tardar en devolver páginas al host tras una parada.
        deadline = monotonic() + 120
        while psutil.virtual_memory().available < 5*2**30 and monotonic() < deadline:
            sleep(10)
        latest = snapshot(stats=True)
        latest["servicios_pausados"] = stopped
        save("preflight-antes-arranque.json", latest)
        # El protocolo admite margen específico como alternativa a la recomendación de 8 GiB.
        # Los límites suman 3.5 GiB. Se exige ese margen en el host y Docker más 1 GiB de reserva.
        assert latest["ram_disponible_bytes"] >= 5*2**30, "PREFLIGHT_HOST_INSUFICIENTE"
        assert latest["ram_docker_disponible_bytes"] >= 4.5*2**30, "PREFLIGHT_DOCKER_INSUFICIENTE"
        current = {n: v for n, v in latest["memoria_pct"].items()
                   if n not in stopped and n != "pset4-synthetic-kestra-1"}
        assert all(float(v.rstrip("%")) < 90 for v in current.values()), "PRESION_EN_PLATAFORMA"
        docker(*COMPOSE, "up", "-d", "--wait", "--wait-timeout", "145", "--no-build", timeout=170)
        guard_during("arranque", stopped)
        seed_registry()
        deploy()
        first = execute("2031-v01", stopped)
        final = execute("2031-v02", stopped)
        watch_automatic(final, stopped)
        repeat = execute("2031-v01", stopped, repeat=True)
        expected = int(kestra(f"outputs/executions/{final['id']}")["reentrenamiento_elegible"])
        assert len(children()) == expected
        reconcile(first, repeat, expected)
    finally:
        # Un ensayo detenido conserva contenedores y volúmenes para la investigación. Una pausa humana
        # permanece disponible en Kestra. Solo se restauran los servicios originales que paramos.
        if stopped:
            docker("start", *stopped)
            for _ in range(25):
                check = snapshot()
                if all(healthy(check["servicios"].get(n, {"salud":None})) for n in stopped):
                    break
                sleep(4)
        after = snapshot(stats=True)
        after["aliases"] = original()
        after["exportaciones_sha256"] = hashes_previous()
        after["servicios_restaurados"] = stopped
        save("preservacion.json", after)
        assert after["exportaciones_sha256"] == before["exportaciones_sha256"]
        for name, prior in before["servicios"].items():
            if not name.startswith("pset4-aislado47a-"):
                new = after["servicios"][name]
                assert healthy(new) and (new["id"], new["mounts"]) == (prior["id"], prior["mounts"]), name


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("accion", choices=("preparar", "ejecutar"))
    action = ap.parse_args().accion
    prepare() if action == "preparar" else run()
