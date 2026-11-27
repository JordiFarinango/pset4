"""Procedencia, preflight y supervisor de procesos propios para la Fase 3.3."""
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
from threading import Event, Thread
from time import monotonic

import pandas as pd
import psutil

from infra.experimentar import provenance
from infra.preflight_experimental import ROOT, GIB, safe_start, sample, sample_services
from infra.tracking_experimental import EXPERIMENT, client, experiment
from src.analitica import TARGET, load_snapshot, validate_temporal_population
from src.contrato_datos import file_hash
from src.pipeline import emission_features

OUTPUT = ROOT / "docs/evidencia/fase_3_3"
RUNTIME = ROOT / ".runtime/fase_3_3"
CONFIG_PATH = ROOT / "config/fase_3_3.json"
CONFIG = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
SUPERVISION = CONFIG["supervision"]
KEY = ["lote", "obligacion"]
STUDY = "fase_3_3"
BASELINE = ROOT / "docs/evidencia/fase_3_2/cv-20261127T010417891562Z"


def now():
    return datetime.now(timezone.utc).isoformat()


def save(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")


def load_development():
    source, _, receipt = load_snapshot()
    data, folds, _ = validate_temporal_population(source, receipt, save_report=False)
    X = emission_features(data)
    return data, X, folds


def start_tracking(family, name):
    tags, receipt = provenance()
    tags.update({"fase": STUDY, "familia": family, "config.sha256": file_hash(CONFIG_PATH),
                 "etl.ejecuciones": json.dumps([{key:r[key] for key in ("cohorte", "particion", "ejecucion_raw", "ejecucion_obt")}
                                                 for r in receipt["linaje"]], separators=(",", ":"))})
    tracker = client()
    eid = experiment(tracker, EXPERIMENT)
    run = tracker.create_run(eid, run_name=name, tags=tags)
    root = OUTPUT / f"{family}-{run.info.run_id}"
    root.mkdir(parents=True)
    tracker.log_dict(run.info.run_id, {"procedencia": tags, "lectura": receipt, "configuracion": CONFIG}, "procedencia.json")
    return tracker, eid, run.info.run_id, root, tags


def check_start(minimum, folder, label):
    resource = sample()
    impediments = safe_start(resource)
    if resource["ram_disponible_bytes"] < minimum * GIB:
        impediments.append(f"RAM_DISPONIBLE_INFERIOR_A_{minimum}_GIB")
    resource.update({"minimo_ram_gib": minimum, "impedimentos": sorted(set(impediments))})
    save(folder / f"preflight-{label}.json", resource)
    return resource["impedimentos"]


def experimental_environment():
    caches = RUNTIME / "cache"
    caches.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env.update({"PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1", "DO_NOT_TRACK": "true",
                "MLFLOW_DISABLE_TELEMETRY": "true", "TABPFN_NO_BROWSER": "1", "TABPFN_DISABLE_TELEMETRY": "1",
                "TABPFN_ALLOW_CPU_LARGE_DATASET": "true", "HF_HUB_DISABLE_IMPLICIT_TOKEN": "1",
                "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1", "HF_HOME": str(caches / "hf"),
                "TABPFN_MODEL_CACHE_DIR": str(caches / "tabpfn"), "XDG_CACHE_HOME": str(caches),
                "TEMP": str(caches), "TMP": str(caches)})
    for key in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
        env[key] = "2"
    return env


class ResourceMonitor:
    def __init__(self, process):
        self.process = process
        self.samples = []
        self.stop = Event()
        self.reason = None
        self.thread = Thread(target=self.observe, daemon=True)

    def observe(self):
        begin = last_docker = monotonic()
        high = 0
        process = psutil.Process(self.process.pid)
        while not self.stop.is_set() and self.process.poll() is None:
            try:
                rss = process.memory_info().rss + sum(p.memory_info().rss for p in process.children(recursive=True))
            except psutil.NoSuchProcess:
                rss = 0
            elapsed = monotonic() - begin
            item = {"segundos": elapsed, "host_ram_disponible_bytes": psutil.virtual_memory().available, "rss_bytes": rss}
            self.samples.append(item)
            if item["host_ram_disponible_bytes"] < SUPERVISION["reserva_host_gib"] * GIB:
                self.reason = "RESERVA_HOST"
            elif rss > SUPERVISION["rss_max_gib"] * GIB:
                self.reason = "LIMITE_RSS"
            if monotonic() - last_docker >= SUPERVISION["docker_muestra_seg"] and not self.reason:
                try:
                    item["servicios"] = sample_services()
                    high = high + 1 if any(a["memoria_pct"] > 90 for a in item["servicios"]) else 0
                    if high >= 2 or any(a["oom"] or a["salud"] != "healthy" for a in item["servicios"]):
                        self.reason = "PRESION_DOCKER"
                except (OSError, ValueError, subprocess.SubprocessError):
                    self.reason = "SIN_MONITOREO_DOCKER"
                last_docker = monotonic()
            if self.reason:
                if self.process.poll() is None:
                    self.process.terminate()
                break
            self.stop.wait(SUPERVISION["muestra_seg"])


@contextmanager
def supervised(command, folder):
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "proceso.log").open("wb") as log:
        process = subprocess.Popen(command, cwd=ROOT, env=experimental_environment(), stdout=log,
                                   stderr=subprocess.STDOUT, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        monitor = ResourceMonitor(process)
        monitor.thread.start()
        try:
            yield process, monitor
        finally:
            monitor.stop.set()
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=10)
            monitor.thread.join(timeout=35)
            save(folder / "recursos.json", {"muestras": monitor.samples, "limite": monitor.reason})


def prediction_frame(data, positions, fold, name, scores):
    source = data.iloc[positions][["LOTE_ID", "OBLIGACION_ID", "FECHA_EMISION_DECLARADA", TARGET,
                                  "TOTAL_OBLIGACION_DECLARADO"]].copy()
    source.columns = [*KEY, "emision_utc", "target", "importe"]
    return source.assign(fold=fold, candidato=name, score=scores)


def matched_baseline(panel):
    data = pd.read_csv(BASELINE / "predicciones-oof.csv")
    selected = panel[["fold", *KEY, "target"]].copy()
    combined = data.merge(selected, on=["fold", *KEY, "target"], validate="many_to_one")
    if len(combined) != 7 * len(selected) or combined.duplicated(["candidato", *KEY]).any():
        raise ValueError("El panel no coincide con las predicciones convencionales por clave")
    return combined
