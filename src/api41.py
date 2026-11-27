"""API de recomendación académica con resolución de champion durante la operación."""
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from hashlib import sha256
from ipaddress import IPv4Address
import json
import logging
from pathlib import Path
import re
import os
from socket import gethostbyname
from tempfile import TemporaryDirectory
from threading import Lock
from time import perf_counter
from typing import Annotated
from uuid import UUID

from fastapi import FastAPI, Header, HTTPException
import mlflow
from mlflow.exceptions import MlflowException
import pandas as pd
from skops import io as skops

from api.esquemas import Emision
from infra.tracking_experimental import REGISTRY, URI
from src.calibracion35 import TemporalSVC
from src.pipeline import FEATURES


class Conflicto(Exception):
    """La clave pertenece a otro contenido."""


class PersistenciaNoDisponible(Exception):
    """Una operación de persistencia no pudo confirmarse."""


def serializar(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def huella(value):
    return sha256(serializar(value).encode()).hexdigest()


class Modelos:
    def __init__(self, config, regla, control):
        self.config = config
        self.control = control
        self.configured_uri = os.getenv("PSET4_MLFLOW_URI", URI)
        self.uri = self.configured_uri
        self.tracker = mlflow.MlflowClient(tracking_uri=self.uri, registry_uri=self.uri)
        self.cache = None
        self.lock = Lock()
        if sha256(regla.read_bytes()).hexdigest() != config["regla"]["sha256"]:
            raise ValueError("Huella de la regla académica incorrecta")
        self.regla = skops.load(regla, trusted=["src.comparacion.AcademicRule", "src.preprocesamiento.FeatureGuard", "numpy.dtype"])

    def respaldo(self, motivo):
        return self.regla.predict_proba, {
            "alias": "respaldo", "version": None, "familia": "regla_academica",
            "run_id": self.config["regla"]["run_id"], "git_sha": self.config["git_sha"],
            "tipo_score": "score_regla_academica", "umbral": .5, "motivo_respaldo": motivo,
        }

    def autorizado(self, version):
        tags = version.tags
        family = tags.get("familia")
        allowed = self.config["modelos"].get(family)
        if allowed and (version.run_id, version.version, tags.get("git.sha")) == (
                allowed["run_id"], allowed["version"], self.config["git_sha"]):
            return allowed
        if (family == "logistica" and tags.get("fase") == "reentrenamiento"
                and tags.get("promocion.estado") == "aprobada"
                and tags.get("promocion.elegible") == "true"
                and re.fullmatch(r"[a-f0-9]{64}", tags.get("sha256", ""))
                and re.fullmatch(r"[a-f0-9]{40}", tags.get("git.sha", ""))
                and re.fullmatch(r"[a-f0-9]{64}", tags.get("train.sha256", ""))
                and re.fullmatch(r"[a-z0-9-]{8,45}", tags.get("ciclo", ""))):
            return {"sha256": tags["sha256"], "tipo_score": "probabilidad_logistica_nativa", "umbral": .54,
                    "linaje_version": {"tabla": "PSET4_SINTETICO.REENTRENO_ACADEMICO.LOTES",
                                       "ciclo": tags["ciclo"], "train_sha256": tags["train.sha256"],
                                       "pipeline_base": self.config["linaje"]}}
        return None

    def resolver(self):
        if os.getenv("PSET4_MODO_RESPALDO") == "1" or self.control.is_file():
            return self.respaldo("manual")
        try:
            with self.lock:
                # MLflow permite hosts privados por defecto. Se conserva esa protección.
                if self.configured_uri == "http://mlflow:5000":
                    addr = IPv4Address(gethostbyname("mlflow"))
                    if not addr.is_private:
                        return self.respaldo("host_mlflow_fuera_del_contrato")
                    uri = f"http://{addr}:5000"
                    if uri != self.uri:
                        self.uri, self.cache = uri, None
                        self.tracker = mlflow.MlflowClient(tracking_uri=uri, registry_uri=uri)
                version = self.tracker.get_model_version_by_alias(REGISTRY, "champion")
                family = version.tags.get("familia")
                allowed = self.autorizado(version)
                if not allowed or version.status != "READY":
                    return self.respaldo("version_fuera_del_contrato")
                identity = (version.version, version.run_id)
                if self.cache is None or self.cache[0] != identity:
                    # La lectura por alias puede coincidir con una promoción concurrente.
                    mlflow.set_tracking_uri(self.uri)
                    mlflow.set_registry_uri(self.uri)
                    with TemporaryDirectory() as local:
                        path = Path(mlflow.artifacts.download_artifacts(
                            artifact_uri=f"models:/{REGISTRY}@champion", dst_path=local,
                            tracking_uri=self.uri, registry_uri=self.uri))
                        if sha256((path / "model.skops").read_bytes()).hexdigest() != allowed["sha256"]:
                            return self.respaldo("artefacto_fuera_del_contrato")
                        # Ejecuta las clases locales aprobadas sin importar código del paquete remoto.
                        types = ["src.preprocesamiento.FeatureGuard", "numpy.dtype"]
                        if family == "svc":
                            types.append(f"{TemporalSVC.__module__}.{TemporalSVC.__name__}")
                        package = skops.load(path / "model.skops", trusted=types)
                    live = self.tracker.get_model_version_by_alias(REGISTRY, "champion")
                    if (live.version, live.run_id) != identity:
                        return self.respaldo("alias_en_transicion")
                    self.cache = (identity, package)
                return self.cache[1].predict_proba, {
                    "alias": "champion", "version": version.version, "familia": family, "run_id": version.run_id,
                    "git_sha": version.tags["git.sha"], "tipo_score": allowed["tipo_score"],
                    "umbral": allowed["umbral"], "motivo_respaldo": None,
                    **({"linaje_version": allowed["linaje_version"]} if "linaje_version" in allowed else {}),
                }
        except (MlflowException, OSError, ImportError, ValueError) as exc:
            logging.getLogger("uvicorn.error").warning("MLflow fallback tipo=%s", type(exc).__name__)
            return self.respaldo("mlflow_no_disponible")


def create_app(modelos=None, persistencia=None):
    @asynccontextmanager
    async def lifespan(app):
        if modelos is None:
            runtime = Path(os.getenv("PSET4_MODELOS_DIR", "tests/fixtures/fase_4_1"))
            config = json.loads((runtime / "serving.json").read_text(encoding="utf-8"))
            control = Path(os.getenv("PSET4_RESPALDO_SWITCH", "/control/respaldo"))
            app.state.modelos = Modelos(config, runtime / "regla.skops", control)
        else:
            app.state.modelos = modelos
        app.state.persistencia = persistencia
        if persistencia is None and os.getenv("PSET4_PERSISTIR_SNOWFLAKE") == "1":
            from ingesta.predicciones41 import SnowflakePredicciones
            app.state.persistencia = SnowflakePredicciones()
        yield

    app = FastAPI(title="PSet #4 · Predial sintético", version="1.0", lifespan=lifespan)

    @app.get("/salud")
    def salud():
        _, info = app.state.modelos.resolver()
        return {"estado": "ok", "modelo_cargado": info["alias"] == "champion", "persistencia": "snowflake" if app.state.persistencia else "deshabilitada",
                "operacion_real_habilitada": False}

    @app.get("/modelo")
    def modelo():
        _, info = app.state.modelos.resolver()
        return {"nombre": REGISTRY, **info, "operacion_real_habilitada": False}

    @app.post("/predecir")
    def predecir(emision: Emision, idempotency_key: Annotated[UUID, Header()]):
        entrada = emision.model_dump()
        fingerprint = huella(entrada)
        pred_id = str(idempotency_key)
        store = app.state.persistencia
        try:
            if store and (saved := store.get(pred_id, fingerprint)) is not None:
                return saved
            service = app.state.modelos
            start = perf_counter()
            predict, model = service.resolver()
            features = pd.DataFrame([entrada], columns=FEATURES.features)
            try:
                value = float(predict(features)[0, 1])
                if not 0 <= value <= 1:
                    raise ValueError("Score fuera de rango")
            except (MlflowException, ValueError, OSError):
                predict, model = service.respaldo("fallo_de_inferencia")
                value = float(predict(features)[0, 1])
            respaldo = model["alias"] == "respaldo"
            result = {
                "prediccion_id": pred_id, "probabilidad": None if respaldo else value, "score": value,
                "decision": "revisar" if value >= model["umbral"] else "sin_recomendacion",
                "politica": "umbral_individual", "cupo_semanal_aplicado": False, "respaldo": respaldo,
                "prediccion_utc": datetime.now(timezone.utc).isoformat(), "operacion_real_habilitada": False,
                "latencia_ms": (perf_counter() - start) * 1000, "linaje": model.get("linaje_version", service.config["linaje"]), **model,
            }
            return store.put(pred_id, fingerprint, entrada, result) if store else result
        except Conflicto as exc:
            raise HTTPException(409, "La clave de idempotencia corresponde a otra entrada") from exc
        except PersistenciaNoDisponible as exc:
            raise HTTPException(503, "Persistencia no confirmada. Reintente con la misma clave") from exc

    return app


app = create_app()
