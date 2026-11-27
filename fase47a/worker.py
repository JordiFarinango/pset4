"""Flujo real 4.7A, con identidad de origen obligatoria y registros exclusivos del ensayo."""
from copy import deepcopy
from base64 import b64encode
from os import environ
from pathlib import Path
from re import fullmatch
from socket import gethostbyname
from tempfile import TemporaryDirectory
from threading import Lock
from time import perf_counter
from urllib.parse import urlencode
from urllib.request import Request, urlopen
import json

from fastapi import FastAPI, HTTPException
import mlflow
import mlflow.sklearn
from mlflow.models import infer_signature
import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict
from skops import io as skops

from fase47a import ledger
from fase47a.protocolo import (
    BASIS, CYCLE, EVAL, PLAN_SHA, ROOT, approved, check_emission, digest, fingerprint,
    merge_labels, read, score_receipt, window, write_once,
)
from monitoreo.alertas import assess
from monitoreo.deriva import metrics
from src.contrato_datos import InvalidData, require
from src.reentrenar import compare, features, fit_same, probability, stratified_interval

DATA, SEALS, REFERENCE = Path("/datos"), Path("/sellos"), Path("/referencia")
MODELS = Path("/origen")
EXPERIMENT = "pset4-desempeno-47a"
REGISTRY = "pset4-predial-urbano-modelo"
TRUST = ["src.preprocesamiento.FeatureGuard", "numpy.dtype"]
LOCK = Lock()
app = FastAPI(title="PSet4 · Fase 4.7A aislada", docs_url=None, redoc_url=None, openapi_url=None)


class Job(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ejecucion: str
    lote: str | None = None
    corte: str | None = None
    alerta_id: str | None = None
    alerta_sha256: str | None = None
    origen_ejecucion: str | None = None
    aprobada: bool | None = None
    motivo: str | None = None
    por: str | None = None


def approved_context():
    plan = approved()
    reference = read(REFERENCE / "referencia.json")
    require(digest(REFERENCE / "desarrollo.parquet") == reference["desarrollo_sha256"]
            and reference["n_train"] == 9510, "REFERENCIA_CV_DIVERGENTE")
    require(reference["cv"]["sha256"] == "a5c540d27e6e2ba09a4984550280cc099648484dba828ce598bf838adec7e87b",
            "CV_NO_CONCILIADA")
    policy = deepcopy(read(ROOT / "config/monitoreo_fase_4_3.json"))
    policy["required_lots"] = list(BASIS)
    can = ROOT / "config/contrato_inferencia_fase_3_5.json"
    require(digest(can) == reference["contrato_sha256"], "CONTRATO_DIVERGENTE")
    manifest = read(DATA / "manifiesto.json")
    require(manifest["protocolo_sha256"] == PLAN_SHA
            and fullmatch(r"[a-f0-9]{40}", manifest["git_sha"]), "MANIFIESTO_INVALIDO")
    return plan, policy, reference, read(can)["input"]["properties"], manifest


def tracker():
    # Compose define el único destino escribible. Se exige una identidad semilla local.
    uri = f"http://{gethostbyname('mlflow')}:5000"
    mlflow.set_tracking_uri(uri)
    mlflow.set_registry_uri(uri)
    client = mlflow.MlflowClient(tracking_uri=uri, registry_uri=uri)
    exp = client.get_experiment_by_name(EXPERIMENT)
    require(exp and exp.tags.get("protocolo.sha256") == PLAN_SHA, "MLFLOW_FUERA_DEL_ENSAYO")
    return client, exp.experiment_id


def baseline(plan):
    artifact, rule = MODELS / "base/model.skops", MODELS / "regla.skops"
    orig = plan["referencias_congeladas"]
    require(digest(artifact) == orig["champion_original_skops_sha256"]
            and digest(rule) == orig["regla_skops_sha256"], "MODELOS_ORIGINALES_DIVERGENTES")
    return skops.load(artifact, trusted=TRUST), skops.load(rule, trusted=TRUST + ["src.comparacion.AcademicRule"])


def public_rows(plan, manifest, lot):
    spec = window(plan, lot)
    path = DATA / f"{lot}.json"
    require(digest(path) == manifest["lotes"][lot]["emision_sha256"], "EMISION_DIVERGENTE")
    rows = read(path)
    check_emission(rows, spec)
    return rows


def scores(plan, manifest, lot, challenger=None, candidate=None):
    file = SEALS / f"{lot}.json"
    if file.exists():
        prior = read(file)
        require(prior.get("run_candidato") == candidate, "SELLO_CANDIDATO_DIVERGENTE")
        return prior
    rows = public_rows(plan, manifest, lot)
    require((lot == EVAL) == (challenger is not None), "SELLO_PAREADO_INVALIDO")
    base, rule = baseline(plan)
    start = perf_counter()
    p, b = probability(base.predict_proba, rows), probability(rule.predict_proba, rows)
    names = ("champion", "regla_academica")
    values = [p, b]
    if challenger is not None:
        names += ("challenger",)
        values.append(probability(challenger.predict_proba, rows))
    latency = (perf_counter() - start) * 1000
    forecasts = [{"obligacion": row["obligacion"], **dict(zip(names, map(float, probs), strict=True))}
                 for row, probs in zip(rows, zip(*values, strict=True), strict=True)]
    result = score_receipt(lot, forecasts, manifest["lotes"][lot]["emision_sha256"], latencia_ms=latency,
                           run_candidato=candidate)
    write_once(file, result)
    return result


def join_released(plan, manifest, lot, cut):
    rows = public_rows(plan, manifest, lot)
    spec = window(plan, lot)
    require(cut == spec["maduros_al"], "ETIQUETA_INMADURA")
    with urlopen(f"http://custodia:8098/liberar/{lot}?{urlencode({'corte':cut})}", timeout=30) as response:
        proof = json.load(response)
    file = SEALS / f"{lot}.json"
    seal = read(file)
    require((proof["lote"], proof["corte"], proof["claves"], proof["sello_sha256"]) ==
            (lot, cut, len(rows), digest(file))
            and proof["etiquetas_sha256"] == fingerprint(proof["targets"]), "LIBERACION_DIVERGENTE")
    mature = merge_labels(rows, proof["targets"], spec, cut)
    for row, forecast in zip(mature, seal["scores"], strict=True):
        require(row["obligacion"] == forecast["obligacion"], "CLAVE_SCORE_DIVERGENTE")
    provenance = {key: proof[key] for key in ("corte", "claves", "sello_sha256", "etiquetas_sha256")}
    return mature, seal, provenance


def monitor(job, plan, policy, context, contract, manifest):
    require(job.lote in BASIS, "LOTE_MONITOREO_INVALIDO")
    lot = job.lote
    mature, score, origin = join_released(plan, manifest, lot, job.corte)
    forecasts = [
        {**row, **forecast, "decision_individual": forecast["champion"] >= .54, "version": "1",
         "latencia_lote_ms": score["latencia_ms"]}
        for row, forecast in zip(mature, score["scores"], strict=True)
    ]
    local = {**context, "telemetria": {lot: {"http_puntuar_estados": [], "http_puntuar_controlados": 0,
                                            "kestra_tarea_http_ms": []}}}
    item = metrics(lot, forecasts, pd.read_parquet(REFERENCE / "desarrollo.parquet"), local, policy, contract,
                   {"protocolo": PLAN_SHA, "model_run": plan["referencias_congeladas"]["champion_original_run_id"],
                    "telemetria_transporte": "no atribuida", **origin}, auc_interval=stratified_interval)
    with ledger.connect(job.ejecucion) as cur, ledger.locked(cur):
        previous = ledger.get(cur, "MONITOREO", BASIS[0]) if lot == BASIS[1] else None
        require(lot == BASIS[0] or previous is not None, "LOTE_ANTERIOR_AUSENTE")
        streak = previous["datos"]["diagnostico"]["racha_desempeno"] if previous else 0
        alerts, _ = assess(item, policy, streak)
        saved = ledger.put(cur, "MONITOREO", lot, job.ejecucion, item)
        dispatched = None
        for alert in alerts:
            alert["monitor_sha256"] = saved["sha256"]
            alert["monitor_previo_sha256"] = previous["sha256"] if previous else None
            identity = fingerprint(alert)
            recorded = ledger.put(cur, "ALERTAS", identity, job.ejecucion, alert)
            if alert["codigo"] == ledger.GATE_CODE and recorded["ejecucion"] == job.ejecucion:
                dispatched = {"id": identity, "sha256": recorded["sha256"], "ejecucion": recorded["ejecucion"]}
    return {"lote": lot, "alerta": dispatched, "alertas": alerts, "monitor": item,
            "reutilizado": saved["ejecucion"] != job.ejecucion, "monitor_sha256": saved["sha256"],
            "commit_query_id":cur.sfqid}


def gate(cur, job, policy, context):
    return ledger.gate(cur, alert_id=job.alerta_id, alert_sha=job.alerta_sha256, upstream=job.origen_ejecucion,
                       policy=policy, cv=context["cv"])


def kestra_read(route):
    auth = b64encode(f"{environ['KESTRA_ADMIN_EMAIL']}:{environ['KESTRA_ADMIN_PASSWORD']}".encode()).decode()
    request = Request(f"http://kestra:8080/api/v1/main/{route}", headers={"Authorization": f"Basic {auth}"})
    with urlopen(request, timeout=15) as response:
        return json.load(response)


def kestra_execution(eid):
    require(fullmatch(r"[A-Za-z0-9-]{8,60}", eid or "") is not None, "EJECUCION_INVALIDA")
    return kestra_read(f"executions/{eid}")


def verify_trigger(job):
    state = kestra_execution(job.ejecucion)
    trigger = state.get("trigger") or {}
    require(state["namespace"] == "pset4.aislado47a" and state["flowId"] == "reentrenamiento"
            and trigger.get("id") == "perdida_confirmada"
            and trigger.get("type") == "io.kestra.plugin.core.trigger.Flow"
            and trigger.get("variables", {}).get("executionId") == job.origen_ejecucion,
            "AJUSTE_SIN_DISPARO_AUTOMATICO")


def fit(job, plan, policy, context, manifest):
    require(job.corte == plan["corte_ajuste"], "CORTE_AJUSTE_INVALIDO")
    verify_trigger(job)
    with ledger.connect(job.ejecucion) as cur:
        gate(cur, job, policy, context)
        previous = ledger.get(cur, "EVENTOS", "ajuste")
        if previous:
            return {**previous["datos"], "reutilizado": True}
    source = []
    for lot in BASIS:
        rows, _, _ = join_released(plan, manifest, lot, window(plan, lot)["maduros_al"])
        source.extend(rows)
    require(len(source) == 1600 and all(r["disponible"] <= job.corte for r in source), "VENTANA_AJUSTE_INVALIDA")
    holdout = {r["obligacion"] for r in public_rows(plan, manifest, EVAL)}
    require(len({r["obligacion"] for r in source}) == len(source) and not holdout.intersection(
        r["obligacion"] for r in source), "CLAVES_SUPERPUESTAS")
    with ledger.connect(job.ejecucion) as cur, ledger.locked(cur):
        authorization = gate(cur, job, policy, context)
        previous = ledger.get(cur, "EVENTOS", "ajuste")
        if previous:
            return {**previous["datos"], "reutilizado": True}
        ledger.put(cur, "EVENTOS", "disparo_desempeno", job.ejecucion, {
            **authorization, "origen": "desempeno", "corte": job.corte,
        })
        require(ledger.get(cur, "EVENTOS", "ajuste_iniciado") is None, "AJUSTE_INICIADO_REQUIERE_CONCILIACION")
        c, experiment = tracker()
        require(not c.search_runs([experiment], filter_string=f"tags.ciclo = '{CYCLE}' and tags.fase = 'reentrenamiento'"),
                "CORRIDA_PREVIA_REQUIERE_CONCILIACION")
        tags = {"ciclo": CYCLE, "fase": "reentrenamiento", "motivo": "desempeno", "kestra.execution": job.ejecucion,
                "git.sha": manifest["git_sha"], "mlflow.source.git.commit": manifest["git_sha"],
                "train.sha256": fingerprint(source), "protocolo.sha256": PLAN_SHA, "alerta.id": job.alerta_id}
        rid = c.create_run(experiment, tags=tags, run_name=CYCLE).info.run_id
        ledger.put(cur, "EVENTOS", "ajuste_iniciado", job.ejecucion, {"run_id": rid, **tags})
    try:
        champions, _ = baseline(plan)
        candidate = fit_same(champions, source)
        params = candidate.named_steps["model"].get_params()
        require(params == champions.named_steps["model"].get_params(), "HIPERPARAMETROS_DISTINTOS")
        c.log_batch(rid, params=[mlflow.entities.Param(name, str(value)) for name, value in params.items()])
        with TemporaryDirectory() as temp:
            path = Path(temp) / "modelo"
            sample = features(source[:8])
            mlflow.sklearn.save_model(candidate, str(path), serialization_format="skops", skops_trusted_types=TRUST,
                                     input_example=sample, signature=infer_signature(sample, candidate.predict_proba(sample)),
                                     pyfunc_predict_fn="predict_proba")
            c.log_artifacts(rid, str(path), "modelo")
            signature = digest(path / "model.skops")
        receipt = {"run_id": rid, "sha256": signature, "train_sha256": tags["train.sha256"], "n_ajuste": len(source),
                   "git_sha": manifest["git_sha"], "linaje": authorization, "hiperparametros": params}
        c.log_dict(rid, receipt, "ajuste.json")
        c.log_metric(rid, "n_train", len(source))
        c.set_terminated(rid, "FINISHED")
    except BaseException:
        c.set_terminated(rid, "FAILED")
        raise
    with ledger.connect(job.ejecucion) as cur, ledger.locked(cur):
        ledger.put(cur, "EVENTOS", "ajuste", job.ejecucion, receipt)
    return receipt


def evaluate(job, plan, policy, context, manifest):
    require(job.corte == window(plan, EVAL)["maduros_al"], "CORTE_HOLDOUT_INVALIDO")
    with ledger.connect(job.ejecucion) as cur:
        trained = ledger.get(cur, "EVENTOS", "ajuste")
        previous = ledger.get(cur, "EVENTOS", "comparacion")
    require(trained is not None and trained["ejecucion"] == job.ejecucion, "AJUSTE_AUSENTE")
    if previous:
        return {**previous["datos"], "reutilizado": True}
    fitted = trained["datos"]
    c, _ = tracker()
    cid = fitted["run_id"]
    require(c.get_run(cid).info.status == "FINISHED", "CORRIDA_NO_CONCILIADA")
    with TemporaryDirectory() as temp:
        path = Path(mlflow.artifacts.download_artifacts(artifact_uri=f"runs:/{cid}/modelo", dst_path=temp)) / "model.skops"
        require(digest(path) == fitted["sha256"], "MODELO_CANDIDATO_DIVERGENTE")
        challenger = skops.load(path, trusted=TRUST)
        scores(plan, manifest, EVAL, challenger, cid)
    rows, scored, proof = join_released(plan, manifest, EVAL, job.corte)
    values = scored["scores"]
    promotion = read(ROOT / "config/reentrenamiento_fase_4_4.json")["promotion"]
    report, weekly = compare(rows, *(np.array([r[name] for r in values]) for name in ("champion", "challenger", "regla_academica")),
                             {"promotion": promotion}, context["cv"])
    versions = [m for m in c.search_model_versions(f"name = '{REGISTRY}'") if m.run_id == cid]
    require(len(versions) <= 1, "VERSION_CANDIDATA_DUPLICADA")
    version = versions[0] if versions else mlflow.register_model(f"runs:/{cid}/modelo", REGISTRY)
    for k, v in {"familia": "logistica", "fase": "reentrenamiento", "motivo": "desempeno", "sha256": fitted["sha256"],
                 "ciclo": CYCLE, "git.sha": fitted["git_sha"], "train.sha256": fitted["train_sha256"],
                 "promocion.elegible": str(report["elegible"]).lower()}.items():
        c.set_model_version_tag(REGISTRY, version.version, k, v)
    require(c.get_model_version_by_alias(REGISTRY, "champion").version == "1", "CHAMPION_CAMBIO")
    c.set_registered_model_alias(REGISTRY, "challenger", version.version)
    out = {**report, **proof, "lote": EVAL, "champion_version": "1", "challenger_version": version.version,
           "run_id": cid, "origen": "desempeno", "linaje_alerta": fitted["linaje"]}
    for label in ("champion", "challenger"):
        for name, value in report[label].items():
            c.log_metric(cid, f"{label}_{name}", value)
    c.log_dict(cid, out, "comparacion.json")
    c.log_dict(cid, {"semanas": weekly}, "utilidad-semanal.json")
    with ledger.connect(job.ejecucion) as cur, ledger.locked(cur):
        ledger.put(cur, "EVENTOS", "comparacion", job.ejecucion, out)
    return out


def decide(job):
    state = kestra_execution(job.ejecucion)
    pause = next((task for task in state.get("taskRunList", []) if task["taskId"] == "aprobacion_humana"), {})
    require((state["namespace"], state["flowId"]) == ("pset4.aislado47a", "reentrenamiento")
            and pause.get("state", {}).get("current") == "SUCCESS", "DECISION_HUMANA_AUSENTE")
    proof = kestra_read(f"outputs/tasks/{job.ejecucion}/{pause['id']}")
    human, resumed = proof.get("onResume", {}), proof.get("resumed", {})
    require(type(human.get("aprobada")) is bool and bool(human.get("motivo", "").strip())
            and bool(resumed.get("on")) and resumed.get("to") == "SUCCESS", "DECISION_HUMANA_AUSENTE")
    require((job.aprobada, job.motivo) == (human["aprobada"], human["motivo"]), "DECISION_DIVERGENTE")
    with ledger.connect(job.ejecucion) as cur, ledger.locked(cur):
        comparison = ledger.get(cur, "EVENTOS", "comparacion")
        require(comparison and comparison["ejecucion"] == job.ejecucion, "COMPARACION_AUSENTE")
        receipt = {"aprobada": human["aprobada"], "motivo": human["motivo"], "por": resumed.get("by"),
                   "reanudada_en": resumed["on"], "pausa_sha256": fingerprint(proof),
                   "comparacion_sha256": comparison["sha256"]}
        if not human["aprobada"]:
            return ledger.put(cur, "EVENTOS", "decision", job.ejecucion, receipt)
        report = comparison["datos"]
        fit_record = ledger.get(cur, "EVENTOS", "ajuste")
        require(report["elegible"] and len(report["criterios"]) == 4 and all(report["criterios"].values())
                and fit_record and fit_record["ejecucion"] == job.ejecucion, "PROMOCION_NO_ELEGIBLE")
        fit_data = fit_record["datos"]
        c, _ = tracker()
        version = c.get_model_version_by_alias(REGISTRY, "challenger")
        require((version.version, version.run_id, version.tags.get("sha256")) ==
                (report["challenger_version"], report["run_id"], fit_data["sha256"])
                and version.run_id == fit_data["run_id"] and version.status == "READY"
                and version.tags.get("promocion.elegible") == "true", "CHALLENGER_DIVERGENTE")
        old = report["champion_version"]
        receipt.update(champion_anterior=old, champion_version=version.version, run_id=version.run_id)
        current = c.get_model_version_by_alias(REGISTRY, "champion").version
        intent = ledger.get(cur, "EVENTOS", "promocion_autorizada")
        require(current == old or (current == version.version and intent and intent["datos"] == receipt),
                "CHAMPION_DIVERGENTE")
        ledger.put(cur, "EVENTOS", "promocion_autorizada", job.ejecucion, receipt)
    # El recibo de autorización queda confirmado antes de cambiar el alias en el registro separado.
    c.set_model_version_tag(REGISTRY, version.version, "promocion.estado", "aprobada")
    c.set_model_version_tag(REGISTRY, version.version, "promocion.pausa_sha256", receipt["pausa_sha256"])
    c.set_registered_model_alias(REGISTRY, "champion", version.version)
    require(c.get_model_version_by_alias(REGISTRY, "champion").run_id == version.run_id, "PROMOCION_NO_CONFIRMADA")
    with ledger.connect(job.ejecucion) as cur, ledger.locked(cur):
        return ledger.put(cur, "EVENTOS", "decision", job.ejecucion, receipt)


@app.get("/salud")
def health():
    return {"ok": True}


@app.post("/{step}")
def run(step: str, job: Job):
    with LOCK:
        try:
            require(fullmatch(r"[A-Za-z0-9-]{8,60}", job.ejecucion) is not None, "EJECUCION_INVALIDA")
            plan, policy, context, contract, manifest = approved_context()
            if step == "sellar":
                require(job.lote in BASIS, "LOTE_INVALIDO")
                out = scores(plan, manifest, job.lote)
                return {k: v for k, v in out.items() if k != "scores"}
            if step == "monitorear":
                return monitor(job, plan, policy, context, contract, manifest)
            if step == "ajustar":
                return fit(job, plan, policy, context, manifest)
            if step == "comparar":
                return evaluate(job, plan, policy, context, manifest)
            if step == "decidir":
                return decide(job)
        except InvalidData as exc:
            raise HTTPException(409, str(exc)) from exc
    raise HTTPException(404, "ETAPA_FUERA_DEL_ENSAYO")
