"""Recupera el snapshot autenticado desde Bridge sin escribir en Snowflake."""
from argparse import ArgumentParser
import base64
from hashlib import sha256
import json
from pathlib import Path

from infra.compose_local import ROOT, compose
from infra.exchange import atomic_json


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--directorio", type=Path, default=ROOT / "docs/evidencia/fase_3_1")
    args = parser.parse_args()
    output = args.directorio.resolve()
    if not output.is_relative_to(ROOT):
        parser.error("el directorio de evidencia debe estar dentro de pset_4")
    files = (output / "obt-snowflake.parquet", output / "lectura-snowflake.json")
    if any(file.exists() for file in files):
        parser.error("ya existe una extracción en el directorio, elija otro para una nueva lectura")
    output.mkdir(parents=True, exist_ok=True)
    # El módulo se envía por stdin para utilizar el Bridge existente sin reconstruirlo.
    source = (ROOT / "ingesta/leer_obt.py").read_bytes()
    response = json.loads(compose("exec", "-T", "bridge", "python3", "-B", "-", payload=source))
    if "error" in response:
        atomic_json(output / "error-lectura.json", response)
        raise SystemExit(f"Falló la lectura de Snowflake: {response['error']}")
    data = base64.b64decode(response["parquet"], validate=True)
    receipt = response["evidencia"]
    if data[:4] != b"PAR1" or sha256(data).hexdigest() != receipt["sha256_parquet"]:
        raise ValueError("El Parquet transferido no coincide con su recibo")
    with files[0].open("xb") as stream:
        stream.write(data)
    atomic_json(files[1], receipt)
    print(f"Lectura Snowflake {receipt['query_id']}: {receipt['filas']} filas, {len(receipt['columnas'])} columnas")


if __name__ == "__main__":
    main()
