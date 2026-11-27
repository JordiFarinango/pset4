"""Mide recursos del proyecto antes de iniciar o continuar un ajuste."""
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import subprocess

import psutil

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "docs/evidencia/fase_3_2"
GIB = 2**30
START_RAM = 5 * GIB
EMERGENCY_RAM = int(2.5 * GIB)
WORKER_RAM_LIMIT = 3 * GIB
SERVICES = (
    "pset4-synthetic-kestra-1", "pset4-synthetic-bridge-1", "pset4-synthetic-spark-1",
    "pset4-synthetic-postgres-1", "pset4-tracking-mlflow-1",
)


def docker(*args):
    return subprocess.check_output(["docker", *args], cwd=ROOT, timeout=30, text=True, encoding="utf-8")


def sample_services():
    states = docker("inspect", "--type=container", "--format", "{{json .State}}", *SERVICES).splitlines()
    stats = docker("stats", "--no-stream", "--format", "{{json .}}", *SERVICES).splitlines()
    loads = {row["Name"]: row for row in map(json.loads, stats)}
    return [{"servicio": name, "salud": state.get("Health", {}).get("Status"), "en_ejecucion": state["Running"],
             "oom": state["OOMKilled"], "memoria": loads[name]["MemUsage"],
             "memoria_pct": float(loads[name]["MemPerc"].rstrip("%")), "cpu": loads[name]["CPUPerc"]}
            for name, state in zip(SERVICES, map(json.loads, states), strict=True)]


def sample():
    memory = psutil.virtual_memory()
    engine = json.loads(docker("info", "--format", '{"cpus":{{.NCPU}},"ram_bytes":{{.MemTotal}}}'))
    command = shutil.which("nvidia-smi")
    gpu = None
    if command:
        try:
            gpu = subprocess.check_output([command, "--query-gpu=name,memory.total,memory.free,driver_version",
                                           "--format=csv,noheader,nounits"], timeout=8, text=True).strip()
        except (subprocess.SubprocessError, OSError):
            gpu = "medición no disponible"
    return {"utc": datetime.now(timezone.utc).isoformat(), "ram_bytes": memory.total,
            "ram_disponible_bytes": memory.available, "nucleos": psutil.cpu_count(logical=False),
            "hilos": psutil.cpu_count(), "disco_libre_bytes": psutil.disk_usage(str(ROOT)).free,
            "docker": engine, "nvidia_smi_nombre_vram_total_libre_mib_driver": gpu, "servicios": sample_services()}


def safe_start(report):
    failures = []
    if report["ram_disponible_bytes"] < START_RAM:
        failures.append("RAM_DISPONIBLE_INFERIOR_A_5_GIB")
    if report["disco_libre_bytes"] < 10 * GIB:
        failures.append("DISCO_LIBRE_INFERIOR_A_10_GIB")
    if report["docker"]["cpus"] < 4 or report["docker"]["ram_bytes"] < 4 * GIB:
        failures.append("MOTOR_DOCKER_SIN_RECURSOS_MINIMOS")
    if any(s["salud"] != "healthy" or not s["en_ejecucion"] or s["oom"] for s in report["servicios"]):
        failures.append("SERVICIO_CON_FALLO_O_SIN_SALUD")
    if any(s["memoria_pct"] > 90 for s in report["servicios"]):
        failures.append("SERVICIO_SOBRE_90_POR_CIENTO")
    return failures


def preflight():
    report = sample()
    report["impedimentos"] = safe_start(report)
    report["configuracion"] = {"inicio_ram_min_gib": START_RAM / GIB, "reserva_emergencia_gib": EMERGENCY_RAM / GIB,
                               "rss_max_worker_gib": WORKER_RAM_LIMIT / GIB, "hilos_fit": 2, "ajustes_paralelos": 1}
    OUTPUT.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    with (OUTPUT / f"preflight-{stamp}.json").open("x", encoding="utf-8") as file:
        json.dump(report, file, indent=2, ensure_ascii=False)
        file.write("\n")
    return report


if __name__ == "__main__":
    print(json.dumps(preflight(), ensure_ascii=True))
