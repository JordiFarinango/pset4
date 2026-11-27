"""Nombres fijos y recibos atómicos para los volúmenes del puente."""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

GOLD = Path("/gold")
SPARK_OUT = Path("/spark-out")


def location(base, execution, year):
    return base / execution / str(year)


def atomic_json(path, data):
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
        json.dump(data, stream, sort_keys=True)
    Path(stream.name).replace(path)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def digest_file(path):
    digest = sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()
