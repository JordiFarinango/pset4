"""Espacios con semilla fija y preparación de los estimadores convencionales."""
from importlib.metadata import version
from itertools import product

import numpy as np

from src.comparacion import SEED, candidate

FAMILIES = ("logistica", "svc", "hist_boosting")
FOLD_SEEDS = {str(year): SEED + index for index, year in enumerate(range(2021, 2024))}
SEARCH_SEED = 20261134


def freeze_configuration():
    random = np.random.default_rng(SEARCH_SEED)
    spaces = {
        "logistica": [{"C": float(c), "class_weight": weight}
                      for c, weight in product(np.geomspace(1e-4, 100, 15), (None, "balanced"))],
        "svc": [{"C": float(10 ** random.uniform(-3, 2)), "gamma": float(10 ** random.uniform(-4, 0)),
                 "class_weight": weight} for weight in (None, "balanced") for _ in range(15)],
        "hist_boosting": [{"learning_rate": float(rate), "max_leaf_nodes": leaves, "l2_regularization": l2}
                          for rate, leaves, l2 in product(np.geomspace(.01, .2, 5), (7, 15, 31), (0.0, 1.0))],
    }
    rows = []
    for family, configurations in spaces.items():
        for index, params in enumerate(configurations, start=1):
            rows.append({"familia": family, "id": f"{family}-{index:02d}", "parametros": params})
    return {"id": "tuning-v1", "sklearn": version("scikit-learn"), "semilla_busqueda_svc": SEARCH_SEED,
            "semillas_folds": FOLD_SEEDS, "cupo_principal_pct": 10, "caps_pct": [5, 10, 20],
            "metricas_seleccion_config": ["roc_auc_media_desc", "average_precision_media_desc", "id_asc"],
            "configuraciones": rows}


def build(configuration, year):
    model, _ = candidate(configuration["familia"], FOLD_SEEDS[str(year)])
    model.set_params(**{f"model__{name}": value for name, value in configuration["parametros"].items()})
    estimator = model.named_steps["model"]
    # La versión del estimador se fija en el manifiesto y se coteja al iniciar.
    estimator._validate_params()
    return model
