"""Pipeline ajustable de las ocho features de emisión, sin estimador."""
import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, TransformerMixin
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sklearn.utils.validation import check_is_fitted

from src.pipeline import CATEGORICAL, FEATURES, NUMERIC

EMISSION_INPUTS = (
    "TOTAL_OBLIGACION_DECLARADO", "AREA_M2", "FECHA_EMISION_DECLARADA",
    "PLAZO_DIAS_SIMULADO", *CATEGORICAL,
)
MISSING_CATEGORY = "__MISSING__"


class FeatureGuard(TransformerMixin, BaseEstimator):
    def _check(self, frame):
        if not isinstance(frame, pd.DataFrame) or not frame.columns.is_unique:
            raise ValueError("Se requiere un DataFrame con columnas únicas")
        if set(frame.columns) != set(FEATURES.features):
            raise ValueError("X debe contener exclusivamente las ocho features aprobadas")

    def fit(self, X, y=None):
        self._check(X)
        self.feature_names_in_ = np.asarray(FEATURES.features, dtype=object)
        self.n_features_in_ = len(self.feature_names_in_)
        return self

    def transform(self, X):
        check_is_fitted(self, "feature_names_in_")
        self._check(X)
        result = X.loc[:, list(FEATURES.features)].copy()
        for name in NUMERIC:
            result[name] = pd.to_numeric(result[name], errors="raise").astype("float64")
            if np.isinf(result[name]).any():
                raise ValueError(f"Infinito en {name}")
        for name in CATEGORICAL:
            result[name] = pd.Series(
                [np.nan if pd.isna(value) else str(value) for value in result[name]],
                index=result.index, dtype=object,
            )
        return result

    def get_feature_names_out(self, input_features=None):
        check_is_fitted(self, "feature_names_in_")
        return self.feature_names_in_.copy()


def build_preprocessing():
    numeric = Pipeline([
        ("impute", SimpleImputer(strategy="median", keep_empty_features=True)),
        ("scale", StandardScaler()),
    ])
    categorical = Pipeline([
        ("impute", SimpleImputer(strategy="constant", fill_value=MISSING_CATEGORY, keep_empty_features=True)),
        ("encode", OneHotEncoder(handle_unknown="ignore")),
    ])
    columns = ColumnTransformer([
        ("numeric", numeric, list(NUMERIC)),
        ("categorical", categorical, list(CATEGORICAL)),
    ], remainder="drop")
    return Pipeline([("guard", FeatureGuard()), ("columns", columns)])
