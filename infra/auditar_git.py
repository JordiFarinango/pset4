"""Revisa los archivos elegibles para el primer commit; reporta hallazgos sin secretos."""
from argparse import ArgumentParser
from base64 import b64decode
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import subprocess
from zipfile import ZipFile

from PIL import Image

from infra.preflight_experimental import OUTPUT, ROOT
from src.analitica import EVIDENCE, load_snapshot
from src.contrato_datos import verified_file

ROOT_FILES = {".dockerignore", ".env.example", ".gitignore", "README.md", "docker-compose.yml",
              "docker-compose.mlflow.yml", "requirements.txt", "requirements-analitica.txt", "requirements-experimentos.txt"}
DIRS = {"config", "dbt", "infra", "ingesta", "kestra", "notebooks", "snowflake", "spark", "src", "tests"}
TEXT_SUFFIX = {".csv", ".ipynb", ".json", ".md", ".py", ".sh", ".sql", ".txt", ".yaml", ".yml"}
FROZEN_BINARIES = {"data/synthetic_v1/obligaciones.parquet", "data/synthetic_v1/movimientos.parquet",
                   "tests/fixtures/obt_pset3.parquet"}
PHASE31_BINARY = "docs/evidencia/fase_3_1/obt-snowflake.parquet"
SECRET = re.compile(r"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----|(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})|"
                    r"\b(?:AKIA|ASIA)[A-Z2-7]{16}\b|\bxox[baprs]-[A-Za-z0-9-]{15,}|\bsk-[A-Za-z0-9_-]{20,}|"
                    r"\beyJ[A-Za-z0-9_-]{12,}\.eyJ[A-Za-z0-9_-]{12,}\.[A-Za-z0-9_-]{16,}")
ASSIGNMENT = re.compile(r"^\s*(?:export\s+)?(?:[A-Za-z0-9_]*(?:password|passphrase|private_key|token|secret)[A-Za-z0-9_]*)"
                        r"\s*[:=]\s*['\"]?([A-Za-z0-9@._!%-]{8,})\s*['\"]?\s*$", re.I)


def git(*args):
    return subprocess.check_output(["git", "--no-optional-locks", *args], cwd=ROOT)


def approve(path):
    relative = path.relative_to(ROOT).as_posix()
    if path.is_symlink():
        raise ValueError("enlace simbólico")
    if relative in FROZEN_BINARIES or relative.startswith("data/synthetic_v1/") and path.suffix == ".json":
        verified_file(path)
        if path.suffix == ".parquet":
            return
    if relative == PHASE31_BINARY:
        load_snapshot()
        return
    if relative.startswith("docs/evidencia/fase_3_1/eda/") and path.suffix == ".png":
        with Image.open(path) as graph:
            graph.verify()
        return
    if not (relative in ROOT_FILES or path.suffix in TEXT_SUFFIX and
            (relative.split("/")[0] in DIRS or relative.startswith("data/synthetic_v1/") or
             relative.startswith("docs/evidencia/fase_3_1/") or path.parent == ROOT / "docs")):
        if relative not in {"infra/Dockerfile.bridge", "infra/Dockerfile.spark"}:
            raise ValueError("archivo fuera de la lista de aceptación")
    contents = path.read_text(encoding="utf-8-sig")
    if path.suffix == ".json":
        json.loads(contents)
    if path.suffix == ".ipynb":
        notebook = json.loads(contents)
        for cell in notebook["cells"]:
            for output in cell.get("outputs", []):
                for mime, value in output.get("data", {}).items():
                    if mime == "image/png" and relative in {"notebooks/01_eda.ipynb", "notebooks/04_tuning.ipynb", "notebooks/05_seleccion.ipynb"}:
                        with Image.open(BytesIO(b64decode("".join(value), validate=True))) as graph:
                            graph.verify()
                    elif mime not in {"text/plain", "text/html"}:
                        raise ValueError(f"salida de notebook no admitida {mime}")
    for number, line in enumerate(contents.splitlines(), start=1):
        if SECRET.search(line):
            raise ValueError(f"formato probable de credencial, línea {number}")
        match = ASSIGNMENT.fullmatch(line)
        if match and not match.group(1).lower().startswith(("example", "replace", "changeme", "none")):
            raise ValueError(f"asignación de posible secreto, línea {number}")


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--salida", type=Path, default=OUTPUT / "auditoria-git.json")
    target = parser.parse_args().salida.resolve()
    if not target.is_relative_to(ROOT):
        parser.error("el recibo debe quedar dentro de pset_4")
    candidates = {line.decode("utf-8") for line in git("ls-files", "-c", "-o", "--exclude-standard", "-z").split(b"\0") if line}
    approved, findings = [], []
    for name in sorted(candidates):
        path = ROOT / name
        try:
            approve(path)
            approved.append({"archivo": name, "sha256": sha256(path.read_bytes()).hexdigest()})
        except (OSError, ValueError) as exc:
            findings.append({"archivo": name, "motivo": str(exc)})
    excluded_zips = []
    for path in sorted((ROOT / "docs/evidencia").rglob("*.zip")):
        with ZipFile(path) as archive:
            excluded_zips.append({"archivo": path.relative_to(ROOT).as_posix(), "entradas": len(archive.infolist()),
                                  "sha256": sha256(path.read_bytes()).hexdigest(), "versionado": False})
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps({"aprobados": approved, "hallazgos": findings,
                                  "zip_historicos_excluidos": excluded_zips}, indent=2) + "\n", encoding="utf-8")
    print(f"Candidatos {len(candidates)} · aprobados {len(approved)} · alertas {len(findings)}")
    for item in findings:
        print(f"{item['archivo']}: {item['motivo']}")
    raise SystemExit(bool(findings))


if __name__ == "__main__":
    main()
