"""Proyección de las ocho features autorizadas, disponible a la emisión."""
import numpy as np

from .contratos import FeatureSpec

NUMERIC = ("LOG_IMPORTE_EMISION", "LOG_AREA_M2", "PLAZO_DIAS_SIMULADO",
           "MES_EMISION_SIN", "MES_EMISION_COS")
CATEGORICAL = ("ZONA_SIMULADA", "USO_PREDIO", "CANAL_NOTIFICACION")
FEATURES = FeatureSpec("TARGET_NO_PAGADA_90D", NUMERIC, CATEGORICAL, NUMERIC + CATEGORICAL)
FEATURES.validate()


def emission_features(obligations):
    result = obligations.loc[:, ["PLAZO_DIAS_SIMULADO", *CATEGORICAL]].copy()
    result["LOG_IMPORTE_EMISION"] = np.log1p(obligations.TOTAL_OBLIGACION_DECLARADO.astype(float))
    result["LOG_AREA_M2"] = np.log1p(obligations.AREA_M2.astype(float))
    month = obligations.FECHA_EMISION_DECLARADA.dt.tz_convert("UTC").dt.month
    result["MES_EMISION_SIN"] = np.sin(2 * np.pi * month / 12)
    result["MES_EMISION_COS"] = np.cos(2 * np.pi * month / 12)
    return result.loc[:, list(FEATURES.features)]
