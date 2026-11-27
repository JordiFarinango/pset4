"""Acceso a Compose con la configuración externa del operador."""
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def compose(*args, payload=None):
    result = subprocess.run(["docker", "compose", *args], cwd=ROOT, input=payload, capture_output=True,
                            timeout=180, check=False)
    if result.returncode:
        raise RuntimeError(result.stderr.decode("utf-8", errors="replace").strip() or "Falló Docker Compose")
    return result.stdout


def kestra(route, *, method="GET", source=None, form=None):
    call = 'curl --silent --show-error --fail-with-body --max-time 30 -u "$KESTRA_ADMIN_EMAIL:$KESTRA_ADMIN_PASSWORD" "$@"'
    args = ["--request", method]
    if source is not None:
        args.extend(["--header", "Content-Type: application/x-yaml", "--data-binary", "@-"])
    if form:
        for key, value in form.items():
            args.extend(["--form-string", f"{key}={value}"])
    return compose("exec", "-T", "kestra", "sh", "-c", call, "sh", *args,
                   f"http://127.0.0.1:8080/api/v1/main/{route}", payload=source)
