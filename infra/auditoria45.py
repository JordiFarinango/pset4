"""Revisa candidatos a publicación e historial Git sin imprimir coincidencias."""
from collections import Counter
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import subprocess

from PIL import Image
from pypdf import PdfReader

OUT = Path("docs/evidencia/fase_4_5/auditoria-publicacion.json")
SIGNATURE = re.compile(
    r"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----|"
    r"(?:gh[pousr]_|github_pat_|xox[baprs]-|sk-(?:proj-|svcacct-)?)[A-Za-z0-9_-]{20,}|"
    r"\b(?:AKIA|ASIA)[A-Z2-7]{16}\b|"
    r"\beyJ[A-Za-z0-9_-]{12,}\.eyJ[A-Za-z0-9_-]{12,}\.[A-Za-z0-9_-]{16,}"
)
URI = re.compile(r"(?:postgres(?:ql)?|mysql|https?|s3)://[^\s/:@]+:[^\s/@]+@", re.I)
ASSIGNMENT = re.compile(
    r"""^\s*(?:export\s+)?[\w]*(?:passphrase|password|private_key|token|secret)[\w]*"""
    r"""\s*[:=]\s*['"]?([A-Za-z0-9@.!%_-]{8,})['"]?\s*$""", re.I
)
EXAMPLE = ("example", "replace", "changeme", "none", "undefined")
TEXT = {".yml", ".yaml", ".dockerignore", ".gitignore", ".example", ".txt", ".json", ".ipynb",
        ".md", ".py", ".sql", ".csv", ".xml", ".sh", ".spark", ".api", ".bridge", ".tablero", ".reentrenamiento"}
BINARY = {".pdf", ".png", ".parquet", ".skops"}
BLOCK_DIRS = {".runtime", ".venv", "volumes", "mlruns", "mlartifacts", "secrets", "dbt_packages"}
BLOCK_EXT = {".pem", ".p8", ".key", ".passphrase", ".zip", ".log", ".db", ".sqlite", ".sqlite3",
             ".joblib", ".pkl", ".safetensors", ".gguf"}
MAX_SIZE = 25 * 1024**2


def git(*args, payload=None):
    return subprocess.run(["git", *args], input=payload, capture_output=True, check=True).stdout


def path_findings(name):
    path = Path(name)
    hits = []
    if (BLOCK_DIRS.intersection(path.parts) or path.suffix in BLOCK_EXT or
            path.name in {"passphrase", "destino.json"} or
            path.name.startswith(".env") and path.name != ".env.example"):
        hits.append("ruta_excluida")
    return hits


def text_findings(value):
    labels = []
    for line, text in enumerate(value.splitlines(), 1):
        credential_uri = URI.search(text)
        if credential_uri and "$" in credential_uri[0]:
            credential_uri = None
        assignment = ASSIGNMENT.fullmatch(text)
        if SIGNATURE.search(text) or credential_uri:
            labels.append(f"firma:{line}")
        if assignment and not assignment[1].lower().startswith(EXAMPLE):
            labels.append(f"asignacion:{line}")
    return labels


def inspect(name, data, path=None):
    ext = Path(name).suffix
    if ext == ".pdf":
        source = path if path else BytesIO(data)
        pdf = PdfReader(source)
        hits = text_findings("\n".join(page.extract_text() for page in pdf.pages))
        if list(pdf.attachment_list):
            hits.append("pdf_con_adjuntos")
        return hits
    if ext == ".png":
        if path:
            with Image.open(path) as graph:
                graph.verify()
        return []
    if ext == ".parquet":
        return [] if data.startswith(b"PAR1") and data.endswith(b"PAR1") else ["parquet_invalido"]
    if ext == ".skops":
        return [] if data.startswith(b"PK") and name.startswith("tests/fixtures/fase_4_1/") else ["modelo_no_autorizado"]
    if ext in TEXT or Path(name).name in {"Dockerfile", "MLmodel", ".gitignore", ".dockerignore"}:
        return text_findings(data.decode("utf-8-sig"))
    return ["formato_sin_revision"]


def main():
    names = sorted({n.decode("utf-8") for n in git("ls-files", "-c", "-o", "--exclude-standard", "-z").split(b"\0") if n})
    manifests = []
    findings = []
    for name in names:
        path = Path(name)
        if not path.exists():
            continue
        data = path.read_bytes()
        flags = path_findings(name) + inspect(name, data, path)
        if len(data) > MAX_SIZE or path.is_symlink():
            flags.append("tamano_o_enlace")
        findings.extend({"alcance": "publicacion", "archivo": name, "motivo": flag} for flag in flags)
        manifests.append({"archivo": name, "bytes": len(data), "sha256": sha256(data).hexdigest()})

    objects = [line.split(" ", 1) for line in git("rev-list", "--objects", "--all").decode().splitlines() if " " in line]
    meta = git("cat-file", "--batch-check", payload=("\n".join(item[0] for item in objects)+"\n").encode())
    history_binaries = Counter()
    blob_count = 0
    for (oid, name), info in zip(objects, meta.decode().splitlines(), strict=True):
        _, kind, size = info.split()
        if kind != "blob":
            continue
        blob_count += 1
        flags = path_findings(name)
        if int(size) > MAX_SIZE:
            flags.append("tamano")
        if Path(name).suffix in BINARY:
            history_binaries[Path(name).suffix] += 1
        else:
            flags.extend(inspect(name, git("cat-file", "blob", oid)))
        findings.extend({"alcance": "historial", "archivo": name, "motivo": flag} for flag in flags)

    bundles = sorted(manifests, key=lambda item: item["bytes"], reverse=True)
    output = {"archivos": len(bundles), "bytes": sum(v["bytes"] for v in bundles),
              "mayores": bundles[:12], "manifiesto_candidatos": bundles,
              "blobs_historicos": blob_count, "formatos_binarios_historicos": history_binaries,
              "hallazgos": findings}
    OUT.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Candidatos {len(bundles)} · blobs históricos {blob_count} · hallazgos {len(findings)}")
    for flag in findings:
        print(flag["alcance"], flag["archivo"], flag["motivo"])
    raise SystemExit(bool(findings))


if __name__ == "__main__":
    main()
