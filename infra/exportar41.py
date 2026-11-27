"""Exporta el champion aprobado y las filas fijas para pytest, sin ajustar."""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import mlflow
from mlflow.models import Model
import numpy as np
import pandas as pd

from infra.tracking_experimental import REGISTRY, client
from src.calibracion35 import measure
from src.pipeline import FEATURES

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests/fixtures/fase_4_1"
EVIDENCE = ROOT / "docs/evidencia/fase_3_5"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path, value):
    path.write_bytes((json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n").encode())


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def export():
    tracker = client()
    aliases = read(EVIDENCE / "registro-y-reproduccion.json")["aliases"]
    current = tracker.get_registered_model(REGISTRY).aliases
    assert {name: v["version"] for name, v in aliases.items()} == current
    frozen = read(EVIDENCE / "modelos-congelados.json")
    tags = frozen["tags"]
    decision = read(EVIDENCE / "decision-academica.json")
    FIXTURE.mkdir(parents=True, exist_ok=True)
    badge = {}
    for d in aliases.values():
        name = d["familia"]
        badge[name] = {"version": d["version"], "run_id": d["run_id"], "umbral": frozen["umbrales"][name],
                       "sha256": frozen["finalistas"][name]["archivos"]["model.skops"],
                       "tipo_score": "probabilidad_logistica_nativa" if name == "logistica"
                       else "probabilidad_svc_sigmoide_temporal"}
    rule = EVIDENCE / "pipelines/regla_academica.skops"
    assert digest(rule) == frozen["finalistas"]["regla_academica"]["sha256"]
    (FIXTURE / "regla.skops").write_bytes(rule.read_bytes())
    write(FIXTURE / "serving.json", {"git_sha": tags["git.sha"], "modelos": badge, "regla": {
        "sha256": digest(rule), "run_id": frozen["calibracion_run"]},
        "linaje": {"obt": tags["fuente"], "query_id": tags["snowflake.query_id"], "snapshot_sha256": tags["snapshot.sha256"],
                   "gold": ["PSET4_SINTETICO.GOLD.FCT_OBLIGACIONES", "PSET4_SINTETICO.GOLD.FCT_MOVIMIENTOS"],
                   "ejecuciones_elt": json.loads(tags["elt.ejecuciones"])}})
    data = pd.read_parquet(EVIDENCE / "emision-reservada.parquet")
    scored = pd.read_parquet(EVIDENCE / "evaluacion/evaluacion-por-clave.parquet")
    assert data["OBLIGACION_ID"].equals(scored["obligacion"])
    X = data[list(FEATURES.features)]
    y = scored["target"]
    fixture = X.assign(target=y, score=scored["logistica"])
    fixture.to_parquet(FIXTURE / "evaluacion.parquet", index=False)
    (FIXTURE / "muestra.json").write_bytes((X.iloc[[0, 1, 28]].to_json(orient="records", double_precision=15) + "\n").encode())
    uri = f"models:/{REGISTRY}@champion"
    with TemporaryDirectory() as scratch:
        downloaded = Path(mlflow.artifacts.download_artifacts(artifact_uri=uri, dst_path=scratch))
        assert digest(downloaded / "model.skops") == badge["logistica"]["sha256"]
        sklearn_model = mlflow.sklearn.load_model(str(downloaded))
        metadata = Model.load(str(downloaded / "MLmodel"))
        mlflow.sklearn.save_model(
            sklearn_model, str(FIXTURE / "modelo"), signature=metadata.signature, input_example=X.head(10),
            serialization_format="skops", skops_trusted_types=["src.preprocesamiento.FeatureGuard", "numpy.dtype"],
            pyfunc_predict_fn="predict_proba", pip_requirements=[
                "mlflow-skinny==3.18.0", "numpy==2.3.5", "scikit-learn==1.7.2", "pandas==3.0.1",
                "scipy==1.16.3", "skops==0.16.0", "pyarrow==26.0.1"])
    for artifact in (FIXTURE / "modelo").iterdir():
        if artifact.name in {"MLmodel", "conda.yaml", "python_env.yaml", "requirements.txt",
                             "input_example.json", "serving_input_example.json"}:
            artifact.write_bytes(artifact.read_bytes().replace(b"\r\n", b"\n"))
    observed = mlflow.pyfunc.load_model(str(FIXTURE / "modelo")).predict(X)[:, 1]
    np.testing.assert_allclose(observed, scored["logistica"], rtol=0, atol=1e-12)
    metrics = measure(y, observed, frozen["umbrales"]["logistica"])
    for key, value in metrics.items():
        assert abs(value - decision["metricas"]["logistica"][key]) <= 1e-12
    write(FIXTURE / "metricas.json", {"origen": uri, "run_id": badge["logistica"]["run_id"], "filas": len(X),
         "delta_max": float(np.max(abs(observed - scored["logistica"]))), "metricas_fase_3_5": metrics,
         "archivos": {p.relative_to(FIXTURE).as_posix(): digest(p) for p in sorted(FIXTURE.rglob("*"))
                      if p.is_file() and p.name != "metricas.json"}})
    print(f"Champion reexportado por alias, {len(X)} scores y {len(metrics)} métricas verificados.")


if __name__ == "__main__":
    export()
