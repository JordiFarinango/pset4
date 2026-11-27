"""Alta y reproducción por alias de pipelines ya evaluados."""
import mlflow
from mlflow.exceptions import MlflowException
from mlflow.models import Model
import numpy as np
import pandas as pd

from infra.seleccion35 import OUT, export, read, record, revealed_data, safe_load
from infra.tracking_experimental import REGISTRY, client
from src.analitica import TARGET
from src.calibracion35 import measure
from src.contrato_datos import file_hash, require
from src.pipeline import FEATURES


def load_for_inference(alias):
    """Devuelve el predictor y metadatos para un futuro adaptador HTTP."""
    require(alias in {"champion", "challenger"}, "ALIAS_NO_ADMITIDO")
    tracker = client()
    try:
        value = tracker.get_model_version_by_alias(REGISTRY, alias)
        package = mlflow.pyfunc.load_model(f"models:/{REGISTRY}@{alias}")
    except (MlflowException, OSError):
        seal = read(OUT / "modelos-congelados.json")
        path = OUT / "pipelines/regla_academica.skops"
        require(file_hash(path) == seal["finalistas"]["regla_academica"]["sha256"], "RESPALDO_DIVERGENTE")
        return safe_load(path).predict_proba, {"alias": "respaldo", "version_modelo": None,
            "run_id": seal["calibracion_run"], "tipo_score": "score_regla_academica", "tags": seal["tags"],
            "operacion_real_habilitada": False}
    return package.predict, {"alias": alias, "version_modelo": value.version, "run_id": value.run_id,
        "tipo_score": "probabilidad_logistica_nativa" if value.tags.get("familia") == "logistica" else "probabilidad_svc_sigmoide_temporal",
        "tags": value.tags, "operacion_real_habilitada": False}


def register_and_reproduce():
    result = read(OUT / "decision-academica.json")
    data, trained = revealed_data()
    tracker = client()
    current = tracker.get_registered_model(REGISTRY)
    expected = {trained["finalistas"][name]["run_id"] for name in result["decision"].values()}
    prior = list(tracker.search_model_versions(f"name = '{REGISTRY}'"))
    require(all(item.run_id in expected for item in prior), "REGISTRY_AJENO")
    require(all(key in result["decision"] for key in current.aliases), "ALIAS_AJENO")
    emission = pd.read_parquet(OUT / "emision-reservada.parquet")
    require(emission[["LOTE_ID", "OBLIGACION_ID"]].equals(data[["LOTE_ID", "OBLIGACION_ID"]]), "CLAVES_ALIAS")
    X = emission[list(FEATURES.features)]
    assigned = {}
    for alias, family in result["decision"].items():
        rid = trained["finalistas"][family]["run_id"]
        items = [item for item in prior if item.run_id == rid]
        require(len(items) <= 1, "VERSION_DUPLICADA")
        uri = f"runs:/{rid}/modelo"
        app = mlflow.pyfunc.load_model(uri)
        np.testing.assert_allclose(app.predict(X)[:, 1], data[family], rtol=0, atol=1e-12)
        model_version = items[0] if items else mlflow.register_model(uri, REGISTRY)
        require(model_version.run_id == rid, "VERSION_RUN")
        if alias in current.aliases:
            require(current.aliases[alias] == model_version.version, "ALIAS_EXISTENTE_DISTINTO")
        for key, value in {"git.sha": trained["tags"]["git.sha"], "fuente": trained["tags"]["fuente"],
                           "snowflake.query_id": trained["tags"]["snowflake.query_id"], "evaluacion.run_id": result["run_id"],
                           "snapshot.sha256": trained["tags"]["snapshot.sha256"],
                           "operacion_real_habilitada": "false", "familia": family}.items():
            tracker.set_model_version_tag(REGISTRY, model_version.version, key, value)
        assigned[alias] = {"familia": family, "version": model_version.version, "run_id": rid}
    for alias, value in assigned.items():
        tracker.set_registered_model_alias(REGISTRY, alias, value["version"])
    for alias, value in assigned.items():
        uri = f"models:/{REGISTRY}@{alias}"
        actual = tracker.get_model_version_by_alias(REGISTRY, alias)
        require(actual.version == value["version"] and actual.run_id == value["run_id"] and actual.status == "READY", "ALIAS_DIVERGENTE")
        package = mlflow.pyfunc.load_model(uri)
        signature = package.metadata.signature
        example = package.metadata.saved_input_example_info
        require(signature is not None and example is not None and signature.inputs.input_names() == list(FEATURES.features),
                "FIRMA_O_EJEMPLO_AUSENTE")
        pulled = mlflow.artifacts.download_artifacts(artifact_uri=f"runs:/{actual.run_id}/modelo/MLmodel")
        require(Model.load(pulled).signature == signature, "FIRMA_DIVERGENTE")
        scores = package.predict(X)[:, 1]
        family = value["familia"]
        difference = float(np.max(np.abs(scores - data[family])))
        require(difference <= 1e-12, "SCORES_ALIAS_DIVERGENTES")
        metrics = measure(data[TARGET], scores, trained["umbrales"][family])
        run = tracker.get_run(actual.run_id)
        for key, metric in metrics.items():
            require(abs(result["metricas"][family][key] - metric) <= 1e-12
                    and abs(run.data.metrics[f"independiente_{key}"] - metric) <= 1e-12, "METRICAS_REGISTRY_DIVERGENTES")
        value.update({"uri": uri, "firma": signature.to_dict(), "ejemplo": example, "git_sha": run.data.tags["git.sha"],
                      "fuente": run.data.tags["fuente"], "score_delta_max": difference, "filas": len(data),
                      "metricas_reproducidas": metrics, "run_artifacts": [item.path for item in tracker.list_artifacts(actual.run_id)]})
    receipt = {"registro": REGISTRY, "aliases": assigned, "operacion_real_habilitada": False,
               "ajustes_repetidos": 0, "respaldo": result["respaldo"], "evaluacion_run_id": result["run_id"]}
    record(OUT / "registro-y-reproduccion.json", receipt)
    tracker.log_artifact(result["run_id"], str(OUT / "registro-y-reproduccion.json"))
    export(tracker)
    print(f"Aliases reproducidos desde MLflow: {sorted(assigned)}.", flush=True)

