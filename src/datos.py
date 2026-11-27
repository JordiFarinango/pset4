"""Huella canónica de PSet #3 (extracción de src/datos.py)."""
from datetime import date, datetime
from decimal import Decimal
import hashlib
import json
import math
from numbers import Integral, Real

import numpy as np
import pandas as pd


def _canonical(value):
    if value is None or value is pd.NA or value is pd.NaT:
        return ['null']
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError('Decimal no finito en el dataset.')
        text = format(value, 'f')
        if '.' in text:
            text = text.rstrip('0').rstrip('.')
        return ['decimal', '0' if value == 0 else text]
    if isinstance(value, (bool, np.bool_)):
        return ['bool', bool(value)]
    if isinstance(value, Integral):
        return ['integer', str(int(value))]
    if isinstance(value, Real):
        numeric = float(value)
        if math.isnan(numeric):
            return ['null']
        if not math.isfinite(numeric):
            raise ValueError('Numero no finito en el dataset.')
        return ['float64', numeric.hex()]
    if isinstance(value, (datetime, pd.Timestamp)):
        stamp = pd.Timestamp(value)
        if stamp.tzinfo is not None:
            stamp = stamp.tz_convert('UTC')
        return ['timestamp', stamp.isoformat()]
    if isinstance(value, date):
        return ['date', value.isoformat()]
    if isinstance(value, str):
        return ['text', value]
    raise TypeError(f'Tipo no admitido para huella: {type(value).__name__}')


def dataset_fingerprint(frame: pd.DataFrame) -> str:
    """SHA-256 v1: contenido + nombres/tipos, independiente del orden de filas/columnas.

    Conserva multiplicidad de filas. Un cambio de tipos cambia la huella.
    Las columnas operativas se excluyen SOLO si el llamador declara esa proyeccion.
    """
    if not frame.columns.is_unique or not all(isinstance(x, str) for x in frame.columns):
        raise ValueError('La huella requiere nombres de columna unicos y textuales.')
    columns = sorted(frame.columns)
    dump = lambda value: json.dumps(value, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
    header = ['pset3-fingerprint-v1', [(name, str(frame[name].dtype)) for name in columns]]
    digest = hashlib.sha256(dump(header).encode('utf-8'))
    rows = sorted(dump([_canonical(v) for v in row]) for row in frame[columns].itertuples(index=False, name=None))
    for row in rows:
        digest.update(b'\n')
        digest.update(row.encode('utf-8'))
    return digest.hexdigest()
