from tests.test_fase_4_1 import CONFIG, FIXTURE, PAYLOAD, service, post
import pandas as pd
from fastapi.testclient import TestClient
from skops import io as skops
from src.api41 import create_app
from src.cupo41 import priorizar


def test_recomendacion_individual(service):
    svc, _ = service
    # El paquete offline proviene del mismo modelo, reserializado por save_model.
    svc.cache = (("1", CONFIG["modelos"]["logistica"]["run_id"]),
                 skops.load(FIXTURE / "modelo/model.skops", trusted=["src.preprocesamiento.FeatureGuard", "numpy.dtype"]))
    with TestClient(create_app(svc)) as client:
        assert client.get("/salud").json()["modelo_cargado"] is True
        assert client.get("/modelo").json()["version"] == "1"
        assert client.get("/modelo").json()["nombre"] == "pset4-predial-urbano-modelo"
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
