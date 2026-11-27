"""Pruebas de aceptación contra la API de Docker y el Registry auténtico."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
from pathlib import Path
from threading import Barrier
from uuid import uuid4

import httpx

from infra.tracking_experimental import REGISTRY, client

OUT = Path("docs/evidencia/fase_4_1")
CONTROL = Path(".runtime/fase_4_1/control/respaldo")
PAYLOAD = Path("tests/fixtures/fase_4_1/muestra.json")


def record(name, value):
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / name).write_bytes((json.dumps(value, indent=2, ensure_ascii=False) + "\n").encode())


def get(http, path):
    response = http.get(path)
    response.raise_for_status()
    return response.json()


def versions(http, payload):
    tracker = client()
    original = tracker.get_registered_model(REGISTRY).aliases
    assert original == {"champion": "1", "challenger": "2"}, original
    cycles = []
    try:
        for version in ("1", "2", "1"):
            if version != "1" or cycles:
                tracker.set_registered_model_alias(REGISTRY, "champion", version)
            loaded = get(http, "/modelo")
            assert loaded["alias"] == "champion" and loaded["version"] == version, loaded
            cycles.append(loaded)
        tracker.delete_registered_model_alias(REGISTRY, "champion")
        automatic = get(http, "/modelo")
        assert automatic["motivo_respaldo"] == "mlflow_no_disponible", automatic
    finally:
        if tracker.get_registered_model(REGISTRY).aliases.get("champion") != original["champion"]:
            tracker.set_registered_model_alias(REGISTRY, "champion", original["champion"])
        assert tracker.get_registered_model(REGISTRY).aliases == original
    with CONTROL.open("x"):
        pass
    try:
        manual = get(http, "/modelo")
        assert manual["motivo_respaldo"] == "manual"
        response = http.post("/predecir", json=payload, headers={"Idempotency-Key": str(uuid4())})
        response.raise_for_status()
        manual_prediction = response.json()
        assert manual_prediction["respaldo"] and manual_prediction["probabilidad"] is None
    finally:
        CONTROL.unlink()
    recovered = get(http, "/modelo")
    assert recovered["version"] == "1"
    record("aliases-y-respaldo.json", {"secuencia": cycles, "automatico": automatic, "manual": manual,
                                       "prediccion_manual": manual_prediction, "restaurado": recovered, "aliases_finales": original})


def persistence(http, payload):
    pred_id = str(uuid4())
    record("identificador-persistencia.json", {"prediccion_id": pred_id})
    header = {"Idempotency-Key": pred_id}
    barrier = Barrier(3)

    def send(_):
        barrier.wait()
        return http.post("/predecir", json=payload, headers=header)

    with ThreadPoolExecutor(max_workers=3) as pool:
        concurrent = list(pool.map(send, range(3)))
    for response in concurrent:
        response.raise_for_status()
    first = concurrent[0].json()
    assert all(response.json() == first for response in concurrent)
    repeated = http.post("/predecir", json=payload, headers=header)
    assert repeated.status_code == 200 and repeated.json() == first
    invalid = http.post("/predecir", json={**payload, "ZONA_SIMULADA": "Z4"}, headers=header)
    conflict = http.post("/predecir", json={**payload, "LOG_IMPORTE_EMISION": payload["LOG_IMPORTE_EMISION"] + 1},
                         headers=header)
    assert conflict.status_code == 409 and invalid.status_code == 422
    assert first["version"] == "1" and first["prediccion_id"] == pred_id and not first["respaldo"]
    record("api-persistencia.json", {"utc": datetime.now(timezone.utc).isoformat(),
                                    "salud": get(http, "/salud"), "entrada": payload, "respuesta": first,
                                    "concurrentes_http": [r.status_code for r in concurrent],
                                    "reintento_http": repeated.status_code, "igualdad_respuestas": True,
                                    "conflicto_http": conflict.status_code, "invalida_http": invalid.status_code})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paso", choices=("aliases", "snowflake"))
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    args = parser.parse_args()
    with httpx.Client(base_url=args.url, timeout=180) as http:
        payload = json.loads(PAYLOAD.read_text(encoding="utf8"))[0]
        if args.paso == "aliases":
            versions(http, payload)
        else:
            persistence(http, payload)
    print(f"{args.paso}: verificado")
