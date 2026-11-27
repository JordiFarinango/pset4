"""Sirve el mismo contrato FastAPI contra el Registry separado de 4.7A."""
from pathlib import Path

from fase47a.ledger import PREFIX
from fase47a.protocolo import BASIS, read
from src.api41 import Modelos, create_app


class ModelosAislados(Modelos):
    def autorizado(self, version):
        allowed = super().autorizado(version)
        if allowed and "linaje_version" in allowed:
            allowed["linaje_version"].update(
                tabla=f"{PREFIX}.EVENTOS", lotes=list(BASIS),
                etapa="ajuste", pausa_sha256=version.tags["promocion.pausa_sha256"],
            )
        return allowed


app = create_app(modelos=ModelosAislados(read(Path("/contrato/serving.json")),
                                        Path("/origen/regla.skops"), Path("/control/respaldo")))
