"""Contrato Pydantic para campos disponibles en la emisión."""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Emision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    LOG_IMPORTE_EMISION: Annotated[float, Field(ge=0)]
    LOG_AREA_M2: Annotated[float, Field(ge=0)] | None
    PLAZO_DIAS_SIMULADO: Literal[30, 45, 60]
    MES_EMISION_SIN: Annotated[float, Field(ge=-1, le=1)]
    MES_EMISION_COS: Annotated[float, Field(ge=-1, le=1)]
    ZONA_SIMULADA: Literal["Z1", "Z2", "Z3"]
    USO_PREDIO: Literal["RESIDENCIAL", "COMERCIAL", "MIXTO"]
    CANAL_NOTIFICACION: Literal["DIGITAL", "PAPEL", "PRESENCIAL"] | None

    @field_validator("PLAZO_DIAS_SIMULADO", mode="before")
    @classmethod
    def entero_para_plazo(cls, value):
        if type(value) is not int:
            raise ValueError("El plazo debe ser entero")
        return value
