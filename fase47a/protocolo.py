"""Contrato del escenario aprobado y separación estricta entre emisión y etiqueta."""
from datetime import date, timedelta
from hashlib import sha256
import json
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from src.contrato_datos import require
from src.pipeline import FEATURES

ROOT = Path(__file__).resolve().parent.parent
PLAN_FILE = "config/protocolo_fase_4_7a.json"
PLAN_SHA = "c3f67bdeb8a870fe61394fdd42e2ef8472a24fdaf20504b4c6cbb4f8e8e2d519"
CYCLE = "desempeno-2031-v1"
BASIS = ("2031-v01", "2031-v02")
EVAL = "2031-e01"
FIELDS = {"lote", "obligacion", "emision", "disponible", "importe", "features"}
SCORES = {BASIS[0]: {"champion", "regla_academica"},
          BASIS[1]: {"champion", "regla_academica"},
          EVAL: {"champion", "challenger", "regla_academica"}}


def score_receipt(lot, forecasts, input_sha, **metadata):
    require(lot in SCORES and forecasts, "SELLO_INVALIDO")
    return {"ciclo": CYCLE, "lote": lot, "entrada_sha256": input_sha,
            "scores": forecasts, "scores_sha256": fingerprint(forecasts), **metadata}


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def fingerprint(value):
    return sha256(encoded(value)).hexdigest()


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_once(path, value):
    """Una repetición lógica conserva los bytes y rechaza un resultado divergente."""
    raw = encoded(value)
    try:
        with path.open("xb") as stream:
            stream.write(raw)
    except FileExistsError:
        require(path.read_bytes() == raw, "ARTEFACTO_DIVERGENTE")


def approved(root=ROOT):
    planfile = root / PLAN_FILE
    require(digest(planfile) == PLAN_SHA, "PROTOCOLO_NO_APROBADO")
    plan = read(planfile)
    for name, expected in plan["referencias_congeladas"].items():
        if name.startswith("config/"):
            require(digest(root / name) == expected, "REFERENCIA_DIVERGENTE")
    return plan


def window(plan, lot):
    require(lot in SCORES, "LOTE_FUERA_DEL_PLAN")
    return next(item for item in plan["ventanas"] if item["id"] == lot)


def payment_regime(plan):
    fast, large, normal = plan["generador"]["regimen"]
    def regime(use, zone, total_cents):
        rule = fast if use == "COMERCIAL" or zone == "Z1" else large if total_cents >= 7500 else normal
        return rule["escala_espera_dias"], rule["prob_pago_completo_base"]
    return regime


def check_emission(rows, spec):
    start, stop = map(date.fromisoformat, (spec["desde"], spec["hasta_exclusiva"]))
    require(len(rows) == spec["semanas"] * spec["filas_por_semana"], "CUOTA_INCORRECTA")
    require(len({r["obligacion"] for r in rows}) == len(rows), "OBLIGACION_DUPLICADA")
    counts = [0] * spec["semanas"]
    for row in rows:
        require(set(row) == FIELDS and set(row["features"]) == set(FEATURES.features)
                and row["lote"] == spec["id"], "FUGA_O_CONTRATO")
        issued = date.fromisoformat(row["emision"])
        require(start <= issued < stop and row["disponible"] == (issued + timedelta(days=91)).isoformat(),
                "CORTE_EMISION_INVALIDO")
        counts[(issued - start).days // 7] += 1
    require(counts == [spec["filas_por_semana"]] * spec["semanas"], "CUOTAS_SEMANALES")


def merge_labels(rows, labels, spec, cut):
    require(cut == spec["maduros_al"] and all(row["disponible"] <= cut for row in rows), "ETIQUETA_INMADURA")
    require(len(labels) == len(rows) and set(labels) == {r["obligacion"] for r in rows}
            and all(type(v) is int and v in (0, 1) for v in labels.values()), "ETIQUETAS_DIVERGENTES")
    return [{**row, "target": labels[row["obligacion"]]} for row in rows]


def released(lot, cut, data, seals, custody, plan):
    """El proceso de custodia es el único que monta la clave y los cifrados."""
    spec = window(plan, lot)
    require(cut == spec["maduros_al"], "ETIQUETA_INMADURA")
    manifest = read(data / "manifiesto.json")
    require(manifest["protocolo_sha256"] == PLAN_SHA, "MANIFIESTO_DIVERGENTE")
    path = data / f"{lot}.json"
    info = manifest["lotes"][lot]
    require(digest(path) == info["emision_sha256"], "EMISION_DIVERGENTE")
    rows = read(path)
    check_emission(rows, spec)
    sealfile = seals / f"{lot}.json"
    require(sealfile.is_file(), "PREDICCIONES_NO_SELLADAS")
    receipt = read(sealfile)
    forecasts = receipt["scores"]
    require((receipt["ciclo"], receipt["lote"], receipt["entrada_sha256"]) == (CYCLE, lot, digest(path))
            and receipt["scores_sha256"] == fingerprint(forecasts)
            and [row["obligacion"] for row in rows] == [row["obligacion"] for row in forecasts]
            and all(set(r) == SCORES[lot] | {"obligacion"} for r in forecasts), "SELLO_DIVERGENTE")
    encrypted = (custody / f"{lot}.enc").read_bytes()
    require(sha256(encrypted).hexdigest() == info["cifrado_sha256"], "CUSTODIA_DIVERGENTE")
    label_packet = json.loads(AESGCM((custody / "key").read_bytes()).decrypt(
        encrypted[:12], encrypted[12:], f"{PLAN_SHA}:{lot}".encode()))
    merged = merge_labels(rows, label_packet["etiquetas"], spec, cut)
    return {"lote": lot, "corte": cut, "targets": label_packet["etiquetas"], "claves": len(merged),
            "sello_sha256": digest(sealfile), "etiquetas_sha256": fingerprint(label_packet["etiquetas"])}
