"""Genera una vez las emisiones 2027 y sella las etiquetas por lote."""
from datetime import date, timedelta
from hashlib import sha256
import json
import os
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import pandas as pd

from src.pipeline import emission_features
from src.sinteticos import TARGET, configuration, generate, validate


ROOT = Path(".runtime/fase_4_2")
PLAN = Path("config/produccion_fase_4_2.json")
KEYS = ["LOTE_ID", "OBLIGACION_ID"]


def encoded(data):
    return json.dumps(data, separators=(",", ":"), sort_keys=True, allow_nan=False).encode()


def digest(data):
    return sha256(data).hexdigest()


def write(path, data):
    with path.open("xb") as file:
        file.write(data)


def main():
    public, custody = ROOT / "publico", ROOT / "custodia"
    public.mkdir(parents=True, exist_ok=True)
    custody.mkdir(exist_ok=True)
    assert not list(public.iterdir()) and not list(custody.iterdir())
    plan = json.loads(PLAN.read_text(encoding="utf-8"))
    assert plan["seed_regular"] != plan["seed_drift"]
    prior = pd.read_parquet("docs/evidencia/fase_3_5/emision-reservada.parquet", columns=KEYS)
    history = pd.read_parquet("docs/evidencia/fase_3_1/obt-snowflake.parquet", columns=KEYS)
    historical_keys = set(prior.OBLIGACION_ID) | set(history.OBLIGACION_ID)
    key = AESGCM.generate_key(bit_length=256)
    first = date.fromisoformat(plan["first_monday"])
    write(custody / "custodia.key", key)
    variants = {}
    variants_cfg = {}
    for mode in ("regular", "drift"):
        config = configuration()
        config.update(seed=plan["seed_"+mode], years=[plan["year"]], per_year=plan["generator_per_year"],
                      observation_end=plan["observation_end"])
        assert (config["version"], config["horizon_days"]) == (plan["generator_version"], plan["horizon_days"])
        if mode == "drift":
            config["assumptions"].update(plan["drift"])
        else:
            assert all(config["assumptions"][k] == v for k,v in plan["unchanged"].items())
        raw, events, labels = generate(config)
        check = validate(raw, events, labels, config)
        assert check["integrity_passed"]
        variants[mode] = (raw, labels)
        variants_cfg[mode] = config
    batch_meta, distinct = {}, set()
    for week in range(1, plan["weeks"]+1):
        start = first + timedelta(weeks=week-1)
        end = start + timedelta(days=7)
        mature = end + timedelta(days=91)
        lot = f"2027-s{week:02d}"
        mode = "drift" if week == plan["drift_week"] else "regular"
        raw, labels = variants[mode]
        emitted = raw.FECHA_EMISION_DECLARADA.dt.date
        x = raw.loc[emitted.ge(start) & emitted.lt(end)].sort_values("OBLIGACION_ID").head(plan["rows_per_week"])
        assert len(x) == plan["rows_per_week"]
        keys = set(x.OBLIGACION_ID)
        assert keys.isdisjoint(distinct | historical_keys)
        distinct.update(keys)
        feat = emission_features(x)
        records = json.loads(feat.to_json(orient="records", double_precision=15))
        em = [{"obligacion": row.OBLIGACION_ID, "emision": row.FECHA_EMISION_DECLARADA.date().isoformat(),
               "importe": row.TOTAL_OBLIGACION_DECLARADO, "features": features}
              for row, features in zip(x.itertuples(), records, strict=True)]
        y = labels.set_index("OBLIGACION_ID").loc[x.OBLIGACION_ID]
        hidden = [{"obligacion": oid, "disponible": t.date().isoformat(), "target": int(outcome)}
                  for oid, t, outcome in zip(y.index, y.LABEL_AVAILABLE_AT,y[TARGET], strict=True)]
        assert all(date.fromisoformat(label["disponible"]) == date.fromisoformat(e["emision"])+timedelta(days=91)
                   for label,e in zip(hidden,em,strict=True))
        clear, visible = encoded(hidden), encoded(em)
        nonce = os.urandom(12)
        sealed = nonce + AESGCM(key).encrypt(nonce, clear, lot.encode())
        write(public / f"{lot}.json",visible)
        write(custody / f"{lot}.aes",sealed)
        batch_meta[lot] = {"inicio":start.isoformat(),"corte_score":end.isoformat(),"corte_etiquetas":mature.isoformat(),
                           "filas":len(em),"regimen":mode,"emisiones_sha256":digest(visible),"custodia_sha256":digest(sealed),
                           "etiquetas_sha256":digest(clear),"lote_generador":str(x.LOTE_ID.iloc[0])}
    write(public/"manifiesto.json",encoded({"id":plan["id"],"plan_sha256":digest(PLAN.read_bytes()),
                                           "generador_sha256":digest(Path("src/sinteticos.py").read_bytes()),
                                           "configuraciones":variants_cfg,"lotes":batch_meta,"n":len(distinct),
                                           "interseccion_entrenamiento_evaluacion":0}))
    print(f"Sellados {len(distinct)} casos sintéticos de {len(batch_meta)} lotes.")


if __name__ == "__main__":
    main()
