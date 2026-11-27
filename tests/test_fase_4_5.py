"""Controles de integración sin tocar el Registry ni Snowflake."""
import json
from pathlib import Path
from types import SimpleNamespace

import yaml

from src.api41 import Modelos


def test_compose_alcance_y_puertos():
    config=yaml.safe_load(Path("docker-compose.yml").read_text(encoding="utf8"))
    profiles={name for name,s in config["services"].items() if "plataforma" in s.get("profiles",[])}
    assert profiles=={"mlflow","api","tablero","produccion-lotes","monitoreo-worker","reentreno"}
    assert set(config["volumes"])>={"postgres_data","kestra_data","mlflow_backend","mlflow_artifacts"}
    for service in config["services"].values():
        assert all(x.startswith("127.0.0.1:") for x in service.get("ports",[]))


def test_api_solo_admite_challenger_nuevo_con_permiso_e_integridad():
    svc=object.__new__(Modelos)
    svc.config=json.loads(Path("tests/fixtures/fase_4_1/serving.json").read_text(encoding="utf8"))
    tags={"familia":"logistica","fase":"reentrenamiento","promocion.elegible":"true","sha256":"a"*64,
          "git.sha":"b"*40,"train.sha256":"c"*64,"ciclo":"reentreno-v1-2028-2029"}
    version=SimpleNamespace(run_id="nuevo",version="4",tags=tags)
    assert svc.autorizado(version) is None
    tags["promocion.estado"]="aprobada"
    assert svc.autorizado(version)["linaje_version"]["train_sha256"]=="c"*64
    tags["sha256"]="invalida"
    assert svc.autorizado(version) is None
