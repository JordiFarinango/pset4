from tests.test_fase_4_1 import FIXTURE, package
import json
import numpy as np
import pandas as pd
import pytest
from src.calibracion35 import measure
from src.pipeline import FEATURES


def test_reproduce_metricas(package):
    fixture = pd.read_parquet(FIXTURE / "evaluacion.parquet")
    contract = json.loads((FIXTURE / "metricas.json").read_text(encoding="utf8"))
    assert len(fixture) == contract["filas"] == 4000
    observed = package.predict(fixture[list(FEATURES.features)])[:, 1]
    np.testing.assert_allclose(observed, fixture.score, rtol=0, atol=1e-12)
    assert measure(fixture.target, observed, .54) == pytest.approx(contract["metricas_fase_3_5"], abs=1e-12)
