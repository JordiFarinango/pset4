"""Ajuste, reserva, puntuación ciega y revelación controlada de la Fase 3.5."""
import argparse
from hashlib import sha256
from importlib.metadata import version
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from time import perf_counter
import warnings

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import mlflow
from mlflow.models import infer_signature
import numpy as np
import pandas as pd
from sklearn.inspection import permutation_importance
from skops import io as skops
from threadpoolctl import threadpool_limits

from infra.experimentar import export_runs, provenance
from infra.fase33 import ROOT, check_start, load_development, now, prediction_frame, supervised
from infra.tracking_experimental import EXPERIMENT, client
from src.analitica import KEY, TARGET, load_snapshot
from src.calibracion35 import TemporalSVC, inner_margins, make_model, thresholds
from src.comparacion import BUSINESS, metrics
from src.contrato_datos import file_hash, require
from src.pipeline import FEATURES, emission_features
from src.sinteticos import configuration, generate, validate

PLAN_PATH = ROOT / "config/evaluacion_fase_3_5.json"
PLAN = json.loads(PLAN_PATH.read_text(encoding="utf-8"))
OUT = ROOT / "docs/evidencia/fase_3_5"
PRIVATE = ROOT / ".runtime/fase_3_5/custodia"
MODELS = ("logistica", "svc")
BASELINES = ("dummy", BUSINESS)
PHASE = "fase_3_5"


def record(path, value, *, new=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    content = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False).encode() + b"\n"
    if new:
        with path.open("xb") as stream:
            stream.write(content)
    else:
        path.write_bytes(content)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def identity():
    tags, reading = provenance()
    require(reading["sha256_parquet"] == PLAN["training"]["snapshot_sha256"]
            and reading["query_id"] == PLAN["training"]["query_id"], "SNAPSHOT_FINALISTAS")
    tags.update({"fase": PHASE, "evaluacion.id": PLAN["id"], "evaluacion.plan_sha256": file_hash(PLAN_PATH),
                 "elt.ejecuciones": json.dumps(reading["linaje"], separators=(",", ":")),
                 "finalistas.sha256": file_hash(ROOT / PLAN["training"]["finalists_manifest"])})
    return tags, reading


def guard_before_reveal():
    require(not (OUT / "revelacion.json").exists(), "EVALUACION_YA_REVELADA")


def update_metrics(tracker, rid, values, prefix=""):
    for name, value in values.items():
        if value is not None:
            tracker.log_metric(rid, f"{prefix}{name}", float(value))


def approved_types(types):
    own = {"src.preprocesamiento.FeatureGuard", "src.comparacion.AcademicRule", "src.calibracion35.TemporalSVC"}
    require(all(item in own or item.startswith(("numpy.", "sklearn.", "scipy.")) for item in types), "TIPOS_SKOPS")
    return types


def save_owned(estimator, path):
    skops.dump(estimator, path)
    approved_types(skops.get_untrusted_types(file=path))


def safe_load(path):
    return skops.load(path, trusted=approved_types(skops.get_untrusted_types(file=path)))


def hashes(directory):
    return {p.relative_to(directory).as_posix(): file_hash(p) for p in sorted(directory.rglob("*")) if p.is_file()}


def export(tracker):
    eid = tracker.get_experiment_by_name(EXPERIMENT).experiment_id
    require(eid == "1", "EXPERIMENTO_LOCAL")
    return export_runs(tracker, eid)


def train():
    from infra.metricas35 import calibration_table, charts

    guard_before_reveal()
    require(not (OUT / "modelos-congelados.json").exists() and not (OUT / "manifiesto-reserva.json").exists(),
            "ENTRENAMIENTO_YA_CONGELADO")
    tags, reading = identity()
    finalists = read(ROOT / PLAN["training"]["finalists_manifest"])["finalistas"]
    require([entry["familia"] for entry in finalists] == list(MODELS) and finalists[1]["configuracion"] == "svc-16",
            "FINALISTAS_INESPERADOS")
    params = finalists[1]["parametros"]
    data, X, outer = load_development()
    seed = PLAN["training"]["seed"]
    target = data[TARGET].astype(int)
    require(len(data) == PLAN["training"]["rows"], "DESARROLLO_TAMANIO")
    tracker = client()
    eid = tracker.get_experiment_by_name(EXPERIMENT).experiment_id
    tracker_id = tracker.create_run(eid, run_name="calibracion-temporal-desarrollo", tags=tags).info.run_id
    prep, cache, pieces, ancestry, measurements = OUT / "calibracion", {}, [], [], []
    prep.mkdir(parents=True, exist_ok=True)
    with warnings.catch_warnings(record=True) as observed:
        warnings.simplefilter("always")
        try:
            for offset, fold in enumerate(outer):
                year, train_idx, valid = 2021 + offset, fold["train"], fold["validation"]
                cutoff = pd.Timestamp(f"{year}-01-01", tz="UTC")
                assert data.loc[train_idx, "LABEL_AVAILABLE_AT"].max() < cutoff
                assert set(train_idx).isdisjoint(valid)
                sigmoid, receipt = inner_margins(data, X, train_idx, PLAN["calibration"], params, cache, seed=seed + offset)
                assert all(pd.Timestamp(row["maduracion_max_validacion"]) < cutoff for row in receipt["subventanas"])
                ancestry.append({"fold_externo": year, "n_train": len(train_idx), "n_validacion": len(valid), **receipt})
                logistic = make_model("logistica", seed + offset, params).fit(X.loc[train_idx], target.loc[train_idx])
                estimator = make_model("svc", seed + offset, params).fit(X.loc[train_idx], target.loc[train_idx])
                svc = TemporalSVC(estimator, sigmoid)
                frame = prediction_frame(data, valid, year, "desarrollo", svc.predict_proba(X.loc[valid])[:, 1])
                frame = frame.drop(columns=["candidato"]).rename(columns={"score": "svc"})
                margins = estimator.decision_function(X.loc[valid])
                frame["svc_margen"] = margins
                frame["logistica"] = logistic.predict_proba(X.loc[valid])[:, 1]
                pieces.append(frame)
                if year == PLAN["permutation"]["fold"]:
                    importance = permutation_importance(estimator, X.loc[valid], target.loc[valid], scoring="roc_auc",
                                                        n_repeats=PLAN["permutation"]["repeats"], n_jobs=1,
                                                        random_state=PLAN["permutation"]["seed"])
                    pd.DataFrame({"feature": X.columns, "perdida_auc_media": importance.importances_mean,
                                  "de": importance.importances_std}).sort_values(
                                      "perdida_auc_media", ascending=False).to_csv(prep / "importancia-svc.csv", index=False)
                print(f"Calibración temporal {year}: {len(valid)} OOF exteriores", flush=True)
            oof = pd.concat(pieces, ignore_index=True)
            require(len(oof) == 5510 and not oof.duplicated(["lote", "obligacion"]).any(), "OOF_CALIBRACION")
            fixed = thresholds(oof, PLAN["calibration"]["threshold_grid_percent"], MODELS)
            summary = calibration_table(oof, fixed)
            oof.to_parquet(prep / "oof-calibracion.parquet", index=False)
            summary.to_csv(prep / "metricas.csv", index=False)
            charts(oof, prep)
            from src.comparacion import evaluate_capacity
            dev_bench = ROOT / read(ROOT / "config/referencias_experimentales.json")["benchmark_convencional"]["ruta"]
            old = pd.read_csv(dev_bench / "predicciones-oof.csv")
            for name in BASELINES:
                previous = old[old.candidato.eq(name)][["fold", "lote", "obligacion", "target", "score"]]
                oof = oof.merge(previous.rename(columns={"score": name}), on=["fold", "lote", "obligacion", "target"],
                                validate="one_to_one")
            require(len(oof) == 5510, "OOF_BASELINE")
            util, _ = evaluate_capacity(oof, [*MODELS, "svc_margen", *BASELINES, "importe"])
            util.to_csv(prep / "utilidad.csv", index=False)
            record(prep / "temporal.json", {"folds_externos": ancestry, "umbrales": fixed, "run_id": tracker_id,
                                            "sin_fuga_temporal": True, "n": len(oof)})
            for name in MODELS:
                row = summary[(summary.modelo.eq(name)) & (summary.fold.astype(str).eq("total"))].iloc[0]
                update_metrics(tracker, tracker_id, {k: row[k] for k in ("roc_auc", "average_precision", "brier", "log_loss")}, f"{name}_")
            record(prep / "advertencias.json", [{"tipo": w.category.__name__, "mensaje": str(w.message)} for w in observed])
            tracker.log_artifacts(tracker_id, str(prep), "calibracion")
            tracker.set_terminated(tracker_id, "FINISHED")
        except Exception as exc:
            tracker.set_tag(tracker_id, "fallo_tipo", type(exc).__name__)
            tracker.set_terminated(tracker_id, "FAILED")
            raise
    all_rows = np.arange(len(data))
    final_sigmoid, sigmoid_receipt = inner_margins(data, X, all_rows, PLAN["calibration"], params, cache, seed=seed)
    root_models = OUT / "pipelines"
    root_models.mkdir(exist_ok=True)
    frozen, models = {}, {}
    packages = {name: version(name) for name in ("mlflow", "numpy", "scikit-learn", "pandas", "scipy", "skops", "pyarrow")}
    for name in (*MODELS, *BASELINES):
        tick = perf_counter()
        pipeline = make_model(name, seed, params).fit(X, target)
        trained = perf_counter() - tick
        if name in BASELINES:
            save_owned(pipeline, root_models / f"{name}.skops")
            frozen[name] = {"sha256": file_hash(root_models / f"{name}.skops"), "fit_seconds": trained}
            continue
        models[name] = model = TemporalSVC(pipeline, final_sigmoid) if name == "svc" else pipeline
        rid = tracker.create_run(eid, run_name=f"finalista-{name}-9510",
                                 tags={**tags, "familia": name, "mlflow.parentRunId": tracker_id}).info.run_id
        try:
            example = X.iloc[:10]
            path = root_models / name
            signature = infer_signature(example, model.predict_proba(example))
            mlflow.sklearn.save_model(model, str(path), signature=signature, input_example=example,
                                      pyfunc_predict_fn="predict_proba", code_paths=[str(ROOT / "src")],
                                      serialization_format="skops", skops_trusted_types=approved_types(skops.get_untrusted_types(data=skops.dumps(model))),
                                      pip_requirements=[f"{k}=={v}" for k, v in packages.items()])
            local = mlflow.pyfunc.load_model(str(path))
            np.testing.assert_allclose(local.predict(example), model.predict_proba(example), rtol=0, atol=1e-12)
            actual_params = pipeline.named_steps["model"].get_params(deep=False)
            details = {"familia": name, "run_id": rid, "fit_seconds": trained, "n_train": len(X), "umbral_dev": fixed[name],
                       "parametros_efectivos": actual_params, "versiones": packages, "firma": signature.to_dict(),
                       "calibracion": sigmoid_receipt if name == "svc" else {"tipo": "probabilidad nativa"},
                       "lectura_snowflake": reading, "tags": tags, "archivos": hashes(path)}
            record(OUT / f"ajuste-{name}.json", details)
            tracker.log_params(rid, {k: str(v) for k, v in actual_params.items()})
            tracker.log_metric(rid, "fit_seconds", trained)
            tracker.log_metric(rid, "n_train", len(X))
            tracker.log_artifacts(rid, str(path), "modelo")
            tracker.log_artifact(rid, str(OUT / f"ajuste-{name}.json"))
            tracker.set_terminated(rid, "FINISHED")
            frozen[name] = {"run_id": rid, "archivos": details["archivos"], "fit_seconds": trained}
        except Exception as exc:
            tracker.set_tag(rid, "fallo_tipo", type(exc).__name__)
            tracker.set_terminated(rid, "FAILED")
            raise
    log = models["logistica"]
    columns = log.named_steps["columns"].get_feature_names_out()
    coefficients = log.named_steps["model"].coef_[0]
    pd.DataFrame({"variable_modelo": columns, "coef_log_odds": coefficients, "magnitud": np.abs(coefficients)}) \
        .sort_values("magnitud", ascending=False).to_csv(prep / "coeficientes-logistica.csv", index=False)
    for name, model in models.items():
        # Estos casos son ejemplos ficticios de desarrollo y no contienen target.
        example = X.iloc[[0, len(X)//2, len(X)-1]].copy()
        example["probabilidad_clase_1"] = model.predict_proba(example)[:, 1]
        example.to_csv(prep / f"ejemplos-{name}.csv", index=False)
    tracker.log_artifacts(tracker_id, str(prep), "calibracion")
    tracker.log_artifact(tracker_id, str(root_models / "regla_academica.skops"), "respaldo")
    record(OUT / "modelos-congelados.json", {"utc": now(), "tags": tags, "calibracion_run": tracker_id, "umbrales": fixed,
                                              "finalistas": frozen, "revelado": False, "operacion_real_habilitada": False}, new=True)
    export(tracker)


def trained_identity():
    tags, _ = identity()
    trained = read(OUT / "modelos-congelados.json")
    require(trained["tags"] == tags, "MODELO_O_PLAN_DIVERGENTE")
    for name, seal in trained["finalistas"].items():
        path = OUT / "pipelines" / name
        if name in MODELS:
            require(hashes(path) == seal["archivos"], "BYTES_PIPELINE_DIVERGENTES")
        else:
            require(file_hash(path.with_suffix(".skops")) == seal["sha256"], "BYTES_BASELINE_DIVERGENTES")
    return trained


def reserve():
    guard_before_reveal()
    trained_identity()
    require(not (OUT / "manifiesto-reserva.json").exists(), "RESERVA_EXISTENTE")
    generator = configuration()
    plan = PLAN["population"]
    for field in ("seed", "years", "per_year", "observation_end"):
        generator[field] = plan[field]
    raw, events, complete = generate(generator)
    validate(raw, events, complete, generator)
    historical = load_snapshot()[1]
    require(set(raw.OBLIGACION_ID).isdisjoint(historical.OBLIGACION_ID), "CLAVES_RESERVA_SUPERPUESTAS")
    require(raw.ANIO_FISCAL.value_counts().to_dict() == dict.fromkeys(plan["years"], plan["per_year"]), "RESERVA_TAMANO")
    x = emission_features(raw)
    columns = [*KEY, "ANIO_FISCAL", "FECHA_EMISION_DECLARADA", "TOTAL_OBLIGACION_DECLARADO"]
    emission = pd.concat([raw[columns], x], axis=1).sort_values(KEY).reset_index(drop=True)
    reserved = complete[[*KEY, "LABEL_AVAILABLE_AT", TARGET]].sort_values(KEY).reset_index(drop=True)
    require(emission[KEY].equals(reserved[KEY]) and reserved[TARGET].notna().all(), "RESERVA_GRANO")
    require((reserved.LABEL_AVAILABLE_AT == emission.FECHA_EMISION_DECLARADA + pd.Timedelta(days=91)).all(),
            "RESERVA_MADURACION")
    public = OUT / "emision-reservada.parquet"
    emission.to_parquet(public, index=False)
    custody = BytesIO()
    reserved.to_parquet(custody, index=False)
    key = AESGCM.generate_key(bit_length=256)
    nonce = os.urandom(12)
    PRIVATE.mkdir(parents=True, exist_ok=True)
    with (PRIVATE / "reserva.key").open("xb") as stream:
        stream.write(key)
    encrypted = PRIVATE / "etiquetas.parquet.enc"
    with encrypted.open("xb") as stream:
        stream.write(nonce + AESGCM(key).encrypt(nonce, custody.getvalue(), file_hash(PLAN_PATH).encode()))
    record(OUT / "manifiesto-reserva.json", {"utc": now(), "origen": "Monte Carlo sintético independiente, sin Snowflake",
           "filas": len(emission), "plan_sha256": file_hash(PLAN_PATH), "configuracion_generador": generator,
           "generador_sha256": file_hash(ROOT / "src/sinteticos.py"), "movimientos": len(events),
           "lote": str(raw.LOTE_ID.iloc[0]), "hito_futuro_reservado": plan["future_reserved"],
           "sha_emision": file_hash(public), "sha_claves": sha256(emission[KEY].to_csv(index=False).encode()).hexdigest(),
           "sha_etiquetas_cifradas": file_hash(encrypted), "sha_etiquetas_claras": sha256(custody.getvalue()).hexdigest(),
           "sha_modelos_congelados": file_hash(OUT / "modelos-congelados.json"), "interseccion_historica": 0}, new=True)
    print(f"Reserva sellada: {len(emission)} obligaciones sin mostrar etiquetas.", flush=True)


def score_blind():
    guard_before_reveal()
    trained = trained_identity()
    reserve = read(OUT / "manifiesto-reserva.json")
    source = OUT / "emision-reservada.parquet"
    require(not (OUT / "sello-predicciones.json").exists(), "PREDICCIONES_YA_SELLADAS")
    require(file_hash(source) == reserve["sha_emision"] and file_hash(OUT / "modelos-congelados.json") == reserve["sha_modelos_congelados"],
            "RESERVA_MODELOS_DIVERGENTES")
    frame = pd.read_parquet(source)
    require(set(frame.columns) == {*KEY, "ANIO_FISCAL", "FECHA_EMISION_DECLARADA", "TOTAL_OBLIGACION_DECLARADO", *FEATURES.features},
            "SOLO_EMISION")
    X = frame[list(FEATURES.features)]
    pred = frame[[*KEY, "ANIO_FISCAL", "FECHA_EMISION_DECLARADA", "TOTAL_OBLIGACION_DECLARADO"]].copy()
    times = {}
    for name in MODELS:
        pipeline = mlflow.pyfunc.load_model(str(OUT / "pipelines" / name))
        start = perf_counter()
        pred[name] = pipeline.predict(X)[:, 1]
        times[name] = perf_counter() - start
    for name in BASELINES:
        pred[name] = safe_load(OUT / "pipelines" / f"{name}.skops").predict_proba(X)[:, 1]
    require(np.isfinite(pred[[*MODELS, *BASELINES]]).all().all() and len(pred) == reserve["filas"], "PREDICCIONES_INVALIDAS")
    pred.to_parquet(OUT / "predicciones-selladas.parquet", index=False)
    record(OUT / "sello-predicciones.json", {"utc": now(), "predicciones_sha256": file_hash(OUT / "predicciones-selladas.parquet"),
                "reserva_sha256": file_hash(OUT / "manifiesto-reserva.json"), "modelo_sha256": file_hash(OUT / "modelos-congelados.json"),
                "filas": len(pred), "inferencia_seg": times, "umbrales": trained["umbrales"]}, new=True)
    print(f"Selladas dos predicciones sobre {len(pred)} claves.", flush=True)


def revealed_data(*, declare=False):
    trained = trained_identity()
    seal = read(OUT / "sello-predicciones.json")
    reserve = read(OUT / "manifiesto-reserva.json")
    pred_path = OUT / "predicciones-selladas.parquet"
    encrypted = PRIVATE / "etiquetas.parquet.enc"
    require(seal["predicciones_sha256"] == file_hash(pred_path)
            and seal["reserva_sha256"] == file_hash(OUT / "manifiesto-reserva.json")
            and seal["modelo_sha256"] == file_hash(OUT / "modelos-congelados.json")
            and reserve["sha_emision"] == file_hash(OUT / "emision-reservada.parquet")
            and reserve["sha_etiquetas_cifradas"] == file_hash(encrypted), "SELLO_ROTO")
    if declare:
        record(OUT / "revelacion.json", {"utc": now(), "sello_sha256": file_hash(OUT / "sello-predicciones.json"),
                                        "candidatos_congelados": True}, new=True)
    marker = read(OUT / "revelacion.json")
    require(marker["sello_sha256"] == file_hash(OUT / "sello-predicciones.json"), "REVELACION_DIVERGENTE")
    raw = encrypted.read_bytes()
    clear = AESGCM((PRIVATE / "reserva.key").read_bytes()).decrypt(raw[:12], raw[12:], file_hash(PLAN_PATH).encode())
    require(sha256(clear).hexdigest() == reserve["sha_etiquetas_claras"], "ETIQUETAS_DIVERGENTES")
    labels = pd.read_parquet(BytesIO(clear))
    pred = pd.read_parquet(pred_path)
    require(pred[KEY].equals(labels[KEY]) and len(pred) == seal["filas"], "CLAVES_REVELACION")
    pred[TARGET] = labels[TARGET].astype(int)
    return pred, trained


def run_step(stage):
    if stage == "evaluar":
        from infra.metricas35 import evaluate_reserved
        evaluate_reserved()
    elif stage == "registro":
        from infra.registro35 import register_and_reproduce
        register_and_reproduce()
    else:
        {"ajustar": train, "reservar": reserve, "puntuar": score_blind}[stage]()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paso", choices=("ajustar", "reservar", "puntuar", "evaluar", "registro"))
    parser.add_argument("--worker", action="store_true")
    args = parser.parse_args()
    if args.worker:
        with threadpool_limits(limits=2):
            run_step(args.paso)
    else:
        OUT.mkdir(parents=True, exist_ok=True)
        folder = OUT / "recursos" / args.paso
        require(not check_start(5, folder, "inicio"), "PREFLIGHT_FASE35")
        with supervised([sys.executable, "-B", "-X", "utf8", "-m", "infra.seleccion35", args.paso, "--worker"],
                        folder) as (worker, monitor):
            status = worker.wait()
        report_path = folder / "proceso.log"
        if report_path.exists():
            print(report_path.read_text(encoding="utf-8", errors="replace")[-5000:])
        sys.exit(status)
