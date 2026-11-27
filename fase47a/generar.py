"""Genera una única vez la población de Fase 4.7A con custodia física separada."""
from datetime import date, timedelta
from hashlib import sha256
from os import urandom
from pathlib import Path
import subprocess

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import numpy as np
import pandas as pd

from fase47a.protocolo import (
    ROOT, PLAN_SHA, approved, check_emission, digest, encoded, payment_regime, write_once,
)
from src.contrato_datos import require
from src.preprocesamiento import emission_features
from src.sinteticos import TARGET, configuration, generate, validate

RUNTIME = ROOT / ".runtime/fase_4_7a"
REFERENCE = ROOT / ".runtime/fase_4_3"


def historical_keys():
    main = ROOT / "docs/evidencia/fase_3_1/obt-snowflake.parquet"
    reserve = ROOT / "docs/evidencia/fase_3_5/emision-reservada.parquet"
    return (
        set(pd.read_parquet(main, columns=["OBLIGACION_ID"]).OBLIGACION_ID)
        | set(pd.read_parquet(reserve, columns=["OBLIGACION_ID"]).OBLIGACION_ID)
        | set(pd.read_csv(ROOT / "docs/predicciones.csv", usecols=["obligacion"]).obligacion)
    )


def produce(commit):
    plan = approved()
    sources = (
        "src/sinteticos.py", "fase47a/generar.py", "fase47a/protocolo.py",
        "config/protocolo_fase_4_7a.json",
    )
    for path in sources:
        frozen = subprocess.check_output(["git", "show", f"{commit}:{path}"], cwd=ROOT)
        require(frozen == (ROOT / path).read_bytes(), "CODIGO_GENERADOR_NO_CONGELADO")
    latest = RUNTIME / "poblacion"
    pending = RUNTIME / "poblacion-pendiente"
    require(not latest.exists() and not pending.exists(), "POBLACION_YA_INICIADA_NO_REGENERAR")
    seen = historical_keys()
    data, vault = pending / "datos", pending / "custodia"
    data.mkdir(parents=True)
    vault.mkdir()
    secret = AESGCM.generate_key(bit_length=256)
    (vault / "key").write_bytes(secret)
    begins = int(plan["semilla"]["valor_uint64"])
    partitions = np.random.SeedSequence(begins).spawn(3)
    manifest = {"ciclo": plan["id"], "protocolo_sha256": PLAN_SHA, "git_sha": commit, "lotes": {},
                "codigo_sha256": {name: digest(ROOT / name) for name in sources}}
    for spec, child in zip(plan["ventanas"], partitions, strict=True):
        calendar, emitted, movements = child.spawn(3)
        random = np.random.default_rng(calendar)
        start = date.fromisoformat(spec["desde"])
        dates = [
            start + timedelta(days=week * 7 + int(offset))
            for week in range(spec["semanas"])
            for offset in random.integers(0, 7, size=spec["filas_por_semana"])
        ]
        lot = spec["id"]
        cfg = configuration()
        cfg.update(version=plan["generador"]["version_propuesta"], seed=begins, years=[start.year],
                   per_year=len(dates), observation_end=spec["maduros_al"], escenario=plan["id"], lote_logico=lot)
        cfg["assumptions"]["area_log_mean"] = plan["generador"]["area_log_mean"]
        raw, events, complete = generate(cfg, dates=dates, streams=(emitted, movements), event_regime=payment_regime(plan))
        validate(raw, events, complete, cfg)
        xs = emission_features(raw)
        # JSON de pandas representa faltantes como null sin revelar el target.
        import json
        features = json.loads(xs.to_json(orient="records", double_precision=15))
        rows = [{"lote": lot, "obligacion": r.OBLIGACION_ID, "emision": r.FECHA_EMISION_DECLARADA.date().isoformat(),
                 "disponible": q.LABEL_AVAILABLE_AT.date().isoformat(), "importe": r.TOTAL_OBLIGACION_DECLARADO,
                 "features": x} for r, q, x in zip(raw.itertuples(), complete.itertuples(), features, strict=True)]
        check_emission(rows, spec)
        keys = {row["obligacion"] for row in rows}
        require(not seen.intersection(keys), "CLAVES_SUPERPUESTAS")
        seen.update(keys)
        path = data / f"{lot}.json"
        write_once(path, rows)
        plaintext = {
            "etiquetas": {key: int(y) for key, y in zip(complete.OBLIGACION_ID, complete[TARGET], strict=True)},
            "movimientos": json.loads(events.to_json(orient="records", date_format="iso")),
        }
        nonce = urandom(12)
        encrypted = nonce + AESGCM(secret).encrypt(nonce, encoded(plaintext), f"{PLAN_SHA}:{lot}".encode())
        (vault / f"{lot}.enc").write_bytes(encrypted)
        manifest["lotes"][lot] = {"filas": len(rows), "movimientos": len(events), "emision_sha256": digest(path),
                                 "cifrado_sha256": sha256(encrypted).hexdigest(), "corte_maduro": spec["maduros_al"]}
    write_once(data / "manifiesto.json", manifest)
    pending.rename(latest)
    print(encoded(manifest).decode())


if __name__ == "__main__":
    produce(subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip())
