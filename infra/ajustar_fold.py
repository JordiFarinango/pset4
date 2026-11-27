"""Worker local para un único ajuste versionado sobre train histórico."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
from time import perf_counter
import warnings

import mlflow
from mlflow.models import infer_signature
import numpy as np
import psutil
from skops.io import dumps, get_untrusted_types
from threadpoolctl import threadpool_limits

from infra.tracking_experimental import client
from src.analitica import TARGET, load_snapshot, validate_temporal_population
from src.comparacion import MODEL_TYPES, SEED, candidate, metrics, score
from src.pipeline import emission_features


def trusted_artifact_types(owned_pipeline):
    """Reconoce tipos del pipeline recién ajustado y de dependencias fijadas."""
    owned_types = {"src.preprocesamiento.FeatureGuard", "src.comparacion.AcademicRule"}
    kinds = get_untrusted_types(data=dumps(owned_pipeline))
    if any(kind not in owned_types and not kind.startswith(("numpy.", "sklearn.", "scipy.")) for kind in kinds):
        raise ValueError(f"El artefacto contiene tipos fuera del contrato: {kinds}")
    return kinds


def run_fold(name, number, run_id, folder):
    tracker = client()
    folder.mkdir(exist_ok=True)
    start = perf_counter()
    try:
        table, _, receipt = load_snapshot()
        data, folds, temporal = validate_temporal_population(table, receipt, save_report=False)
        fold = folds[number]
        train = data.iloc[fold['train']]
        validation = data.iloc[fold['validation']]
        X_train, X_valid = emission_features(train), emission_features(validation)
        y_train, y_valid = train[TARGET].astype(int), validation[TARGET].astype(int)
        pipeline, parameters = candidate(name, SEED + number)
        tracker.log_dict(run_id, parameters, "parametros.json")
        for key, value in parameters["efectivos"].items():
            tracker.log_param(run_id, f"modelo__{key}", value)
        tracker.log_param(run_id, "semilla_fold", SEED + number)
        tracker.log_param(run_id, "n_train", len(train))
        tracker.log_param(run_id, "n_validacion", len(validation))
        tracker.log_param(run_id, "particiones_sha256", temporal["particiones_sha256"])

        with threadpool_limits(limits=2), warnings.catch_warnings(record=True) as observed:
            warnings.simplefilter("always")
            before = perf_counter()
            pipeline.fit(X_train, y_train)
            fit_seconds = perf_counter() - before
            before = perf_counter()
            valid_scores = score(pipeline, X_valid)
            valid_decisions = pipeline.predict(X_valid)
            inference_seconds = perf_counter() - before
            quantities = {"train": metrics(y_train, score(pipeline, X_train), pipeline.predict(X_train)),
                          "validation": metrics(y_valid, valid_scores, valid_decisions)}
            example = X_train.dropna().head(3).copy()
            method = "decision_function" if name == "svc" else "predict_proba"
            output = getattr(pipeline, method)(example)
            signature = infer_signature(example, output)

        tracker.log_dict(run_id, [{"categoria": warning.category.__name__, "mensaje": str(warning.message)}
                                  for warning in observed], "advertencias.json")
        tracker.set_tag(run_id, "tipo_score", "margen_no_calibrado" if name == "svc" else "score_clase_1")
        predictions = validation[["LOTE_ID", "OBLIGACION_ID", "FECHA_EMISION_DECLARADA", TARGET,
                                  "TOTAL_OBLIGACION_DECLARADO"]].copy()
        predictions.columns = ["lote", "obligacion", "emision_utc", "target", "importe"]
        predictions = predictions.assign(fold=2021 + number, candidato=name, score=valid_scores,
                                         decision_predeterminada=valid_decisions, run_id=run_id)
        predictions.to_csv(folder / "oof.csv", index=False)
        tracker.log_artifact(run_id, str(folder / "oof.csv"))

        trusted = trusted_artifact_types(pipeline)
        tracker.log_dict(run_id, {"serializador": "skops", "tipos_validados": trusted}, "serializacion.json")
        with mlflow.start_run(run_id=run_id):
            model = mlflow.sklearn.log_model(pipeline, name="pipeline", signature=signature, input_example=example,
                                            pyfunc_predict_fn=method, code_paths=["src"], serialization_format="skops",
                                            skops_trusted_types=trusted,
                                            pip_requirements=["mlflow==3.18.0", "scikit-learn==1.7.2", "numpy==2.3.5",
                                                              "pandas==3.0.1", "scipy==1.16.3", "skops==0.16.0"])
        for split, split_metrics in quantities.items():
            for metric, value in split_metrics.items():
                tracker.log_metric(run_id, f"{split}_{metric}", float(value))
        gaps = {key: quantities["train"][key] - quantities["validation"][key] for key in quantities["train"]}
        for key, value in gaps.items():
            tracker.log_metric(run_id, f"gap_{key}", float(value))
        report = {"run_id": run_id, "candidato": name, "fold": 2021 + number, "status": "FINISHED",
                  "fit_seconds": fit_seconds, "inference_seconds": inference_seconds,
                  "inference_ms_row": 1000 * inference_seconds / len(validation), "gap": gaps, **quantities,
                  "worker_rss_bytes": psutil.Process().memory_info().rss, "modelo_id": model.model_id,
                  "firma": signature.to_dict(), "advertencias": len(observed), "semilla": SEED + number,
                  "elapsed_seconds": perf_counter() - start, "utc": datetime.now(timezone.utc).isoformat()}
        for key in ("fit_seconds", "inference_seconds", "inference_ms_row", "worker_rss_bytes"):
            tracker.log_metric(run_id, key, float(report[key]))
        if not np.isfinite(valid_scores).all():
            raise ValueError("Se obtuvieron scores no finitos")
        (folder / "resultado.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        tracker.log_artifact(run_id, str(folder / "resultado.json"))
    except Exception as exc:
        (folder / "fallo.json").write_text(json.dumps({"tipo": type(exc).__name__, "mensaje": str(exc)}) + "\n",
                                            encoding="utf-8")
        tracker.log_artifact(run_id, str(folder / "fallo.json"))
        tracker.set_terminated(run_id, "FAILED")
        raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidato", choices=tuple(MODEL_TYPES))
    parser.add_argument("fold", type=int, choices=range(3))
    parser.add_argument("run_id")
    parser.add_argument("directorio", type=Path)
    args = parser.parse_args()
    run_fold(args.candidato, args.fold, args.run_id, args.directorio)
