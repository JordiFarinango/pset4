"""Contrato y reproducción offline con el champion real exportado."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from threading import Barrier, Lock
from types import SimpleNamespace
from uuid import uuid4

from fastapi.testclient import TestClient
import mlflow
from mlflow.exceptions import MlflowException
import numpy as np
import pandas as pd
import pytest
from skops import io as skops

from ingesta.predicciones41 import CONTROL, TABLA, SnowflakePredicciones
from src.api41 import Modelos, PersistenciaNoDisponible, create_app
from src.calibracion35 import measure
from src.cupo41 import priorizar
from src.pipeline import FEATURES

FIXTURE = Path(__file__).parent / "fixtures/fase_4_1"
CONFIG = json.loads((FIXTURE / "serving.json").read_text(encoding="utf8"))
PAYLOAD = json.loads((FIXTURE / "muestra.json").read_text(encoding="utf8"))[0]


@pytest.fixture(scope="session")
def package():
    return mlflow.pyfunc.load_model(str(FIXTURE / "modelo"))


def fake_version(family):
    config = CONFIG["modelos"][family]
    return SimpleNamespace(version=config["version"], run_id=config["run_id"], status="READY",
                           tags={"familia": family, "git.sha": CONFIG["git_sha"]})


@pytest.fixture
def service(tmp_path, monkeypatch):
    svc = Modelos(CONFIG, FIXTURE / "regla.skops", tmp_path / "respaldo")
    tracker = SimpleNamespace(version=fake_version("logistica"), falla=False)

    def alias(*_):
        if tracker.falla:
            raise MlflowException("fixture: MLflow no disponible")
        return tracker.version

    tracker.get_model_version_by_alias = alias
    svc.tracker = tracker

    def download(**kwargs):
        assert kwargs["artifact_uri"].endswith("@champion")
        return str(FIXTURE / "modelo")

    monkeypatch.setattr("src.api41.mlflow.artifacts.download_artifacts", download)
    return svc, tracker


@pytest.fixture
def sql_store(tmp_path, monkeypatch):
    """Motor local con la tabla de predicciones sin restricciones de unicidad."""
    monkeypatch.setattr("ingesta.predicciones41.sleep", lambda _: None)
    path = tmp_path / "test.sqlite"
    with sqlite3.connect(path) as conn:
        conn.executescript("""
            CREATE TABLE control (slot INT, revision INT);
            INSERT INTO control VALUES (1, 0);
            CREATE TABLE predicciones (prediccion_id TEXT, huella_entrada TEXT, entrada_json TEXT,
                 resultado_json TEXT, version_modelo TEXT, run_id TEXT, git_sha TEXT,
                 latencia_ms REAL, respaldo INT, linaje_json TEXT);
        """)
    state = SimpleNamespace(fail_commit=False, inserts=0, guard=Lock(), path=path)

    class Cursor:
        sfqid = "offline"

        def __init__(self, conn):
            self.cur = conn.cursor()

        def execute(self, command, parameters=()):
            self.cur.execute(command.replace(CONTROL, "control").replace(TABLA, "predicciones"), parameters)
            if command.lstrip().startswith("INSERT"):
                with state.guard:
                    state.inserts += 1
            if command == "COMMIT" and state.fail_commit:
                state.fail_commit = False
                raise OSError("confirmación perdida después del commit")

        def fetchmany(self, size):
            return self.cur.fetchmany(size)

        @property
        def rowcount(self):
            return self.cur.rowcount

    @contextmanager
    def connect():
        conn = sqlite3.connect(path, isolation_level=None)
        try:
            yield Cursor(conn)
        finally:
            conn.close()

    return SnowflakePredicciones(connect), state


def post(client, payload=PAYLOAD, key=None):
    return client.post("/predecir", headers={"Idempotency-Key": str(key or uuid4())}, json=payload)


def test_reproduce_metricas(package):
    fixture = pd.read_parquet(FIXTURE / "evaluacion.parquet")
    contract = json.loads((FIXTURE / "metricas.json").read_text(encoding="utf8"))
    assert len(fixture) == contract["filas"] == 4000
    observed = package.predict(fixture[list(FEATURES.features)])[:, 1]
    np.testing.assert_allclose(observed, fixture.score, rtol=0, atol=1e-12)
    assert measure(fixture.target, observed, .54) == pytest.approx(contract["metricas_fase_3_5"], abs=1e-12)


@pytest.mark.parametrize("bad", [
    {**PAYLOAD, "TARGET_NO_PAGADA_90D": 1}, {**PAYLOAD, "LOG_AREA_M2": -1},
    {**PAYLOAD, "PLAZO_DIAS_SIMULADO": 30.0}, {**PAYLOAD, "CANAL_NOTIFICACION": "INVALIDO"},
    {k: v for k, v in PAYLOAD.items() if k != "LOG_AREA_M2"},
    {**PAYLOAD, "LOG_IMPORTE_EMISION": "3.2"},
])
def test_contrato_422(service, bad):
    with TestClient(create_app(service[0])) as client:
        assert post(client, bad).status_code == 422
        assert client.post("/predecir", json=PAYLOAD).status_code == 422


def test_recomendacion_individual(service):
    svc, _ = service
    # El paquete offline proviene del mismo modelo, reserializado por save_model.
    svc.cache = (("1", CONFIG["modelos"]["logistica"]["run_id"]),
                 skops.load(FIXTURE / "modelo/model.skops", trusted=["src.preprocesamiento.FeatureGuard", "numpy.dtype"]))
    with TestClient(create_app(svc)) as client:
        assert client.get("/salud").json()["estado"] == "ok"
        assert client.get("/modelo").json()["version"] == "1"
        for payload in (PAYLOAD, {**PAYLOAD, "LOG_AREA_M2": None, "CANAL_NOTIFICACION": None}):
            response = post(client, payload)
            assert response.status_code == 200
            body = response.json()
            assert body["decision"] == ("revisar" if body["probabilidad"] >= .54 else "sin_recomendacion")
            assert body["cupo_semanal_aplicado"] is False
            assert body["git_sha"] == CONFIG["git_sha"] and body["latencia_ms"] >= 0
            assert body["operacion_real_habilitada"] is False


def test_cupo_semanal_y_empates():
    data = pd.DataFrame({"lote": "A", "obligacion": [str(i) for i in range(24)],
                         "emision_utc": ["2027-01-04"] * 9 + ["2027-01-11"] * 15, "score": .7})
    out = priorizar(data)
    assert len(out) == 1
    assert (out.emision_utc == "2027-01-11").all()
    assert out.equals(priorizar(data.sample(frac=1, random_state=22)))


def test_respaldo_manual_y_automatico(service):
    svc, tracker = service
    with TestClient(create_app(svc)) as client:
        svc.control.touch()
        manual = post(client).json()
        svc.control.unlink()
        tracker.falla = True
        auto = post(client).json()
    assert manual["motivo_respaldo"] == "manual"
    assert auto["motivo_respaldo"] == "mlflow_no_disponible"
    assert manual["score"] == auto["score"]
    assert auto["probabilidad"] is None and auto["respaldo"]


def test_cambio_alias_y_rollback(service, monkeypatch):
    svc, tracker = service
    fake_hash = sha256((FIXTURE / "modelo/model.skops").read_bytes()).hexdigest()
    options = {name: {**model, "sha256": fake_hash} for name, model in CONFIG["modelos"].items()}
    monkeypatch.setattr(svc, "config", {**CONFIG, "modelos": options})
    with TestClient(create_app(svc)) as client:
        versions = []
        for family in ("logistica", "svc", "logistica"):
            tracker.version = fake_version(family)
            versions.append(client.get("/modelo").json()["version"])
    assert versions == ["1", "2", "1"]


def test_persistencia_reintento_y_conflicto(service, sql_store):
    store, state = sql_store
    svc, _ = service
    svc.control.touch()
    key = uuid4()
    state.fail_commit = True
    with TestClient(create_app(svc, store)) as client:
        first = post(client, key=key)
    with TestClient(create_app(svc, store)) as client:
        second = post(client, key=key)
        conflict = post(client, {**PAYLOAD, "LOG_IMPORTE_EMISION": 1.1}, key)
    assert first.status_code == second.status_code == 200 and first.json() == second.json()
    assert state.inserts == 1 and conflict.status_code == 409
    with sqlite3.connect(state.path) as db:
        assert db.execute("SELECT COUNT(*) FROM predicciones").fetchone() == (1,)


def test_escritura_concurrente_serializada(sql_store):
    store, state = sql_store
    barrier = Barrier(6)
    key = str(uuid4())

    def worker(number):
        barrier.wait()
        result = {"version": "1", "run_id": "run", "git_sha": "sha", "latencia_ms": number,
                  "respaldo": False, "linaje": {"obt": "fixture"}}
        return store.put(key, "huella", PAYLOAD, result)

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(worker, range(6)))
    assert all(result == results[0] for result in results)
    assert state.inserts == 1
    with sqlite3.connect(state.path) as db:
        assert db.execute("SELECT COUNT(*) FROM predicciones").fetchone() == (1,)

def test_rechaza_duplicados_preexistentes(sql_store):
    store, state = sql_store
    key = str(uuid4())
    with sqlite3.connect(state.path) as db:
        db.executemany("INSERT INTO predicciones (prediccion_id, huella_entrada, resultado_json) VALUES (?, ?, ?)",
                       [(key, "huella", "{}")] * 2)
    with pytest.raises(PersistenciaNoDisponible):
        store.get(key, "huella")
    assert state.inserts == 0
