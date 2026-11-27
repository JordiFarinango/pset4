"""Servicio interno que libera exclusivamente targets maduros y previamente puntuados."""
from pathlib import Path

from cryptography.exceptions import InvalidTag
from fastapi import FastAPI, HTTPException

from fase47a.protocolo import approved, released
from src.contrato_datos import InvalidData

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/salud")
def health():
    return {"ok": True}


@app.get("/liberar/{lot}")
def unlock(lot: str, corte: str):
    try:
        return released(lot, corte, Path("/datos"), Path("/sellos"), Path("/custodia"), approved())
    except (InvalidData, InvalidTag, OSError, KeyError, ValueError) as exc:
        raise HTTPException(409, str(exc) if isinstance(exc, InvalidData) else "CUSTODIA_NO_CONCILIADA") from exc
