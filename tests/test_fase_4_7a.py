"""Casos de contrato del ensayo, sin destinos externos ni ajuste."""
from copy import deepcopy
from datetime import date, timedelta
from types import SimpleNamespace

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import pytest
import yaml

from fase47a import ledger, worker
from fase47a.protocolo import (
    BASIS, CYCLE, EVAL, PLAN_SHA, ROOT, approved, check_emission, digest, encoded, fingerprint,
    payment_regime, released, score_receipt, write_once,
)
from src.contrato_datos import InvalidData
from src.pipeline import FEATURES

POLICY = {"auc": {"sd_multiple": 2}, "business": {"cost_gap": .05}, "retrain": {"consecutive": 2}}
CV = {"media": .57, "de": .005}


def item(upper=.55, gap=.06, *, no_interval=False):
    return {"modelo": {"roc_auc_ic95": None if no_interval else [.45, upper]},
            "negocio": {"champion": {"costo": gap}, "regla_academica": {"costo": 0}}}


def test_protocolo_congelado_y_regimen():
    plan = approved()
    apply = payment_regime(plan)
    assert apply("COMERCIAL", "Z9", 7500) == (18.56, .67)
    assert apply("RESIDENCIAL", "Z1", 9000) == (18.56, .67)
    assert apply("RESIDENCIAL", "Z9", 7500) == (84.1, .42)
    assert apply("RESIDENCIAL", "Z9", 7499) == (58, .42)
    basis = [i["filas_por_semana"] * i["semanas"] for i in plan["ventanas"]]
    assert basis == [800, 800, 650]
    assert plan["ventanas"][-1]["desde"] > plan["corte_ajuste"]


def test_destino_restringido_sin_ejecutar_fuera(monkeypatch):
    original = (ledger.ACCOUNT, ledger.LOCATOR, ledger.USER, ledger.ROLE, ledger.DATABASE, ledger.SCHEMA, ledger.WAREHOUSE)
    ledger.verify_identity(original)
    for index, dest in [(2, "PSET4_ETL_USER"), (4, "PSET4_SINTETICO"), (4, "SNOWFLAKE_LEARNING_DB"),
                        (5, "PUBLIC"), (6, "SNOWFLAKE_LEARNING_WH")]:
        context = list(original)
        context[index] = dest
        with pytest.raises(InvalidData, match="SNOWFLAKE_FUERA_DE_ALCANCE"):
            ledger.verify_identity(tuple(context))
    statements = []
    cur = SimpleNamespace(execute=lambda *args: statements.append(args))
    for table in ("PSET4_SINTETICO.PUBLIC.OBT", "SNOWFLAKE_LEARNING_DB.PUBLIC.EVENTOS", "EVENTOS; DELETE"):
        with pytest.raises(InvalidData, match="TABLA_FUERA_DEL_ENSAYO"):
            ledger.put(cur, table, "test", "ejecucion", {})
    assert statements == []


def test_racha_estricta_y_trazable(monkeypatch):
    assert ledger.confirmed(item(gap=.05), POLICY, CV)
    assert not ledger.confirmed(item(upper=CV["media"] - 2*CV["de"]), POLICY, CV)
    assert not ledger.confirmed(item(gap=.049999), POLICY, CV)
    assert not ledger.confirmed(item(no_interval=True), POLICY, CV)
    monitor = {lot: {"datos": item(), "sha256": str(i) * 64} for i, lot in enumerate(BASIS, 1)}
    body = {"codigo": ledger.GATE_CODE, "lote": BASIS[1], "valor": 2,
            "monitor_sha256": monitor[BASIS[1]]["sha256"], "monitor_previo_sha256": monitor[BASIS[0]]["sha256"]}
    ref = fingerprint(body)
    proof = {"sha256": ref, "ejecucion": "kestra-original", "datos": body}
    monkeypatch.setattr(ledger, "get", lambda _, table, key: proof if table == "ALERTAS" and key == ref
                        else monitor.get(key) if table == "MONITOREO" else None)
    args = dict(alert_id=ref, alert_sha=ref, upstream="kestra-original", policy=POLICY, cv=CV)
    assert ledger.gate(None, **args)["lotes"] == list(BASIS)
    with pytest.raises(InvalidData, match="ALERTA_NO_CONCILIADA"):
        ledger.gate(None, **(args | {"upstream": "otra-ejecucion"}))
    monitor[BASIS[0]]["datos"] = item(gap=0)
    with pytest.raises(InvalidData, match="RACHA_NO_CONCILIADA"):
        ledger.gate(None, **args)


def test_kestra_no_acepta_origen_manual_o_calendario(monkeypatch):
    flow = {"namespace": "pset4.aislado47a", "flowId": "reentrenamiento"}
    job = worker.Job(ejecucion="kestra-execution", origen_ejecucion="kestra-source")
    monkeypatch.setattr(worker, "kestra_execution", lambda _: flow)
    with pytest.raises(InvalidData, match="AJUSTE_SIN_DISPARO"):
        worker.verify_trigger(job)
    flow["trigger"] = {"id": "perdida_confirmada", "type": "io.kestra.plugin.core.trigger.Flow",
                       "variables": {"executionId": "kestra-source"}}
    worker.verify_trigger(job)
    flow["trigger"]["variables"]["executionId"] = "otra-ejecucion"
    with pytest.raises(InvalidData, match="AJUSTE_SIN_DISPARO"):
        worker.verify_trigger(job)
    path = ROOT / "kestra/reentrenamiento_47a.yml"
    assert [t["type"] for t in yaml.safe_load(path.read_text(encoding="utf-8"))["triggers"]] == [
        "io.kestra.plugin.core.trigger.Flow"]


def test_idempotencia_de_ledger_y_fallo_atomico(monkeypatch):
    class Fake:
        rowcount = 1

        def __init__(self):
            self.sql = []
            self.rows = {}

        def execute(self, sql, args=()):
            self.sql.append(sql)
            if sql.startswith("INSERT"):
                _, key, sha, execution, raw = args
                from json import loads
                self.rows[key] = {"sha256": sha, "ejecucion": execution, "datos": loads(raw)}

    cur = Fake()
    monkeypatch.setattr(ledger, "get", lambda c, _, key: c.rows.get(key))
    with ledger.locked(cur):
        first = ledger.put(cur, "EVENTOS", "ajuste", "kestra-inicial", {"run": "run-original"})
    with ledger.locked(cur):
        repeat = ledger.put(cur, "EVENTOS", "ajuste", "kestra-retry", {"run": "run-original"})
    assert first == repeat and first["ejecucion"] == "kestra-inicial"
    with pytest.raises(InvalidData, match="REINTENTO_DIVERGENTE"), ledger.locked(cur):
        ledger.put(cur, "EVENTOS", "ajuste", "kestra-retry", {"run": "otro"})
    writes = [s for s in cur.sql if s.startswith(("INSERT", "UPDATE"))]
    assert len([s for s in writes if s.startswith("INSERT")]) == 1
    assert all("PSET4_DESEMPENO_47A.ENSAYO." in s for s in writes)
    assert cur.sql[-1] == "ROLLBACK"


@pytest.mark.parametrize("lot", [BASIS[0], EVAL])
def test_custodia_solo_libera_maduro_con_sellado(lot, tmp_path):
    plan = approved()
    spec = next(s for s in plan["ventanas"] if s["id"] == lot)
    spec.update(semanas=1, filas_por_semana=1)
    issued = date.fromisoformat(spec["desde"])
    row = {"lote": lot, "obligacion": "abc", "emision": issued.isoformat(),
           "disponible": (issued + timedelta(days=91)).isoformat(), "importe": 80,
           "features": dict.fromkeys(FEATURES.features)}
    data, seals, vault = [tmp_path / name for name in ("datos", "sellos", "custodia")]
    for folder in (data, seals, vault):
        folder.mkdir()
    failing = deepcopy(row)
    failing["target"] = 1
    with pytest.raises(InvalidData, match="FUGA_O_CONTRATO"):
        check_emission([failing], spec)
    write_once(data / f"{lot}.json", [row])
    public_hash = digest(data / f"{lot}.json")
    key = AESGCM.generate_key(bit_length=256)
    nonce = bytes(12)
    payload = nonce + AESGCM(key).encrypt(nonce, encoded({"etiquetas": {"abc": 1}}), f"{PLAN_SHA}:{lot}".encode())
    cipher = vault / f"{lot}.enc"
    cipher.write_bytes(payload)
    write_once(data / "manifiesto.json", {"protocolo_sha256": PLAN_SHA, "lotes": {lot: {
        "emision_sha256": public_hash, "cifrado_sha256": digest(cipher)}}})
    with pytest.raises(InvalidData, match="ETIQUETA_INMADURA"):
        released(lot, (issued + timedelta(days=90)).isoformat(), data, seals, vault, plan)
    with pytest.raises(InvalidData, match="PREDICCIONES_NO_SELLADAS"):
        released(lot, spec["maduros_al"], data, seals, vault, plan)
    scores = {"obligacion": "abc", "champion": .1, "regla_academica": .3}
    if lot == EVAL:
        scores["challenger"] = .25
    receipt = score_receipt(lot, [scores], public_hash)
    assert receipt["ciclo"] == CYCLE
    write_once(seals / f"{lot}.json", receipt)
    (vault / "key").write_bytes(key)
    proof = released(lot, spec["maduros_al"], data, seals, vault, plan)
    assert proof["targets"] == {"abc": 1}
    assert proof["sello_sha256"] == digest(seals / f"{lot}.json")
