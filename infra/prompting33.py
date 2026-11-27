"""Prompting generativo local con panel por meses congelado antes de puntuar."""
from hashlib import sha256
import json
import math
from pathlib import Path
import socket
from time import monotonic, perf_counter, sleep
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score

from infra.experimentar import export_runs
from infra.fase33 import (CONFIG, KEY, OUTPUT, RUNTIME, check_start, load_development, matched_baseline,
                           now, prediction_frame, save, start_tracking, supervised)
from src.analitica import TARGET
from src.contrato_datos import file_hash
from src.pipeline import FEATURES

SPEC = CONFIG["llm"]
PORT = 8087
SCHEMA = {"type": "object", "properties": {"score_class_1": {"type": "number", "minimum": 0, "maximum": 1}},
          "required": ["score_class_1"], "additionalProperties": False}
SYSTEM = ("You score synthetic property-tax obligations at issuance. Class 1 means a balance remains on day 90, "
          "class 0 means fully paid. Use only the eight listed issuance features and the labeled examples. "
          "Null means missing. Respond with one JSON object with the numeric score_class_1 between 0 and 1. "
          "The number is a risk ranking score. Return no other text.")
OPENER = build_opener(ProxyHandler({}))


def digest(value):
    return sha256(value.encode("utf-8")).hexdigest()


def month_panel(data, fold, number):
    candidates = data.iloc[fold["validation"]][["LOTE_ID", "OBLIGACION_ID", "FECHA_EMISION_DECLARADA"]].copy()
    candidates["month"] = candidates.FECHA_EMISION_DECLARADA.dt.month
    count = CONFIG["panel"]["por_fold"]
    buckets = list(candidates.groupby("month", sort=True))
    quotas = {month: len(bucket) * count // len(candidates) for month, bucket in buckets}
    remainders = sorted(buckets, key=lambda pair: (-(len(pair[1]) * count % len(candidates)), pair[0]))
    for month, _ in remainders[:count - sum(quotas.values())]:
        quotas[month] += 1
    positions = []
    for month, bucket in buckets:
        ranked = sorted(bucket.index, key=lambda i: digest(f"{CONFIG['panel']['semilla']}:{number}:{month}:"
                                                           f"{bucket.at[i, 'LOTE_ID']}:{bucket.at[i, 'OBLIGACION_ID']}"))
        positions.extend(ranked[:quotas[month]])
    if len(set(positions)) != count:
        raise ValueError("El muestreo no produjo el panel predeclarado")
    return positions


def input_values(row):
    return [None if pd.isna(v) else round(float(v), 6) if isinstance(v, (float, np.floating))
            else v.item() if isinstance(v, np.generic) else v for v in row]


def frozen_examples(data, X, fold, number):
    train = data.iloc[fold["train"]]
    seed = CONFIG["panel"]["semilla"] + number
    groups = []
    for label in (0, 1):
        positions = train.index[train[TARGET].eq(label)]
        groups.append(sorted(positions, key=lambda i: digest(f"{seed}:example:{train.at[i, 'OBLIGACION_ID']}"))
                      [:SPEC["ejemplos_por_clase"]])
    selected = [position for pair in zip(*groups, strict=True) for position in pair]
    examples = [{"x": input_values(X.loc[i]), "class": int(train.at[i, TARGET])} for i in selected]
    return examples, selected


def messages_for(row, examples, retry=False):
    details = {"feature_order": list(FEATURES.features), "train_examples": examples, "case": input_values(row)}
    text = json.dumps(details, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    if retry:
        text += "\nReturn exactly one valid JSON object with a numeric score_class_1, for example {\"score_class_1\":0.42}."
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": text}]


def parse_response(text):
    def unique_pairs(pairs):
        result = dict(pairs)
        if len(pairs) != len(result):
            raise ValueError("clave JSON duplicada")
        return result

    value = json.loads(text, object_pairs_hook=unique_pairs)
    if not isinstance(value, dict) or set(value) != {"score_class_1"}:
        raise ValueError("esquema distinto")
    number = value["score_class_1"]
    if type(number) not in (int, float) or not math.isfinite(number) or not 0 <= number <= 1:
        raise ValueError("score fuera del contrato")
    return float(number)


def api(path, payload=None, timeout=30):
    body = json.dumps(payload, allow_nan=False).encode() if payload is not None else None
    request = Request(f"http://127.0.0.1:{PORT}{path}", data=body, headers={"Content-Type": "application/json"})
    with OPENER.open(request, timeout=timeout) as response:
        return json.load(response)


def wait_server(process):
    until = monotonic() + 50
    while monotonic() < until and process.poll() is None:
        try:
            if api("/health", timeout=2).get("status") == "ok":
                return
        except OSError:
            pass
        sleep(.5)
    raise RuntimeError("llama-server no llegó a salud OK")


def ask(row, examples, fold, record, stream):
    for index in range(1 + SPEC["reintentos_formato"]):
        payload = {"model": "smollm2-360m", "messages": messages_for(row, examples, retry=index > 0),
                   "temperature": SPEC["temperatura"], "top_p": SPEC["top_p"], "max_tokens": SPEC["tokens_salida_max"],
                   "seed": CONFIG["panel"]["semilla"] + fold, "stream": False, "cache_prompt": True,
                   "response_format": {"type": "json_schema", "json_schema": {"name": "risk_score", "schema": SCHEMA}}}
        result = {**record, "intento": index + 1, "solicitud": payload, "utc": now()}
        start = perf_counter()
        try:
            response = api("/v1/chat/completions", payload)
            choice = response["choices"][0]
            result.update({"respuesta": choice["message"]["content"], "finish_reason": choice["finish_reason"],
                           "usage": response.get("usage"), "id_inferencia": response.get("id")})
            score = parse_response(result["respuesta"])
        except (HTTPError, URLError, TimeoutError) as error:
            result.update({"estado": "fallo_transporte", "error": str(error), "segundos": perf_counter() - start})
            stream.write(json.dumps(result, ensure_ascii=False) + "\n")
            stream.flush()
            return None
        except (ValueError, TypeError, KeyError, IndexError) as error:
            result.update({"estado": "formato_invalido", "error": str(error), "segundos": perf_counter() - start})
            stream.write(json.dumps(result, ensure_ascii=False) + "\n")
            stream.flush()
            continue
        result.update({"estado": "ok", "score": score, "segundos": perf_counter() - start})
        stream.write(json.dumps(result, ensure_ascii=False) + "\n")
        stream.flush()
        return score
    return None


def ranking(group):
    if group.target.nunique() != 2:
        return {"roc_auc": None, "average_precision": None}
    return {"roc_auc": roc_auc_score(group.target, group.score),
            "average_precision": average_precision_score(group.target, group.score)}


def compare_panel(panel, folder):
    valid = panel[panel.score.notna()]
    if valid.empty:
        return []
    combined = pd.concat([matched_baseline(valid), valid], ignore_index=True)
    combined.to_csv(folder / "panel-scores-comunes.csv", index=False)
    rows = []
    for (name, fold), data in combined.groupby(["candidato", "fold"]):
        rows.append({"candidato": name, "fold": int(fold), "n": len(data), "positivas": int(data.target.sum()),
                     "scores_distintos": int(data.score.nunique()), **ranking(data)})
    metrics = pd.DataFrame(rows)
    metrics.to_csv(folder / "panel-metricas.csv", index=False)
    summary = metrics.groupby("candidato")[["roc_auc", "average_precision"]].agg(["mean", "std"])
    summary.columns = ["_".join(column) for column in summary.columns]
    summary.to_csv(folder / "panel-comparacion.csv")
    return rows


def run():
    tracker, eid, rid, folder, tags = start_tracking("llm", "SmolLM2-360M-prompting")
    status = "FAILED"
    try:
        impediments = check_start(SPEC["memoria_inicio_gib"], folder, "llm")
        if impediments:
            raise RuntimeError(f"Preflight LLM: {impediments}")
        gguf = RUNTIME / SPEC["archivo"]
        exe = next((RUNTIME / "llama-b12800").rglob("llama-server.exe"))
        engine = RUNTIME / "llama-b12800-bin-win-cpu-x64.zip"
        if gguf.stat().st_size != SPEC["bytes"] or file_hash(gguf) != SPEC["sha256"] \
                or file_hash(engine) != SPEC["motor_zip_sha256"] or file_hash(exe) != SPEC["motor_exe_sha256"]:
            raise RuntimeError("El GGUF o el motor no coinciden con los digests congelados")
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", PORT))
        data, X, folds = load_development()
        plans = [month_panel(data, fold, number) for number, fold in enumerate(folds)]
        planned = [{"fold": 2021 + i, "lote": data.at[pos, "LOTE_ID"], "obligacion": data.at[pos, "OBLIGACION_ID"],
                    "mes": int(data.at[pos, "FECHA_EMISION_DECLARADA"].month)}
                   for i, positions in enumerate(plans) for pos in positions]
        save(folder / "panel-congelado.json", {"congelado_utc": now(), "politica": CONFIG["panel"], "claves": planned})
        tracker.set_tag(rid, "panel.sha256", file_hash(folder / "panel-congelado.json"))
        tracker.set_tag(rid, "modelo.sha256", SPEC["sha256"])
        tracker.set_tag(rid, "prompt.sha256", digest(SYSTEM + file_hash(Path(__file__))))
        examples = [frozen_examples(data, X, fold, number) for number, fold in enumerate(folds)]
        save(folder / "ejemplos-train.json", [{"fold": 2021 + i, "ejemplos": show,
             "claves_train": [data.at[pos, "OBLIGACION_ID"] for pos in positions]}
             for i, (show, positions) in enumerate(examples)])
        command = [str(exe), "-m", str(gguf), "--alias", "smollm2-360m", "--host", "127.0.0.1", "--port", str(PORT),
                   "-ngl", "0", "--parallel", "1", "-c", str(SPEC["contexto"]), "-t", str(SPEC["cpu_hilos"]),
                   "-tb", str(SPEC["cpu_hilos"]), "-b", "128", "-ub", "64", "--no-webui"]
        frames = []
        with supervised(command, folder) as (process, monitor), (folder / "inferencias.jsonl").open("w", encoding="utf-8") as log:
            wait_server(process)
            durations = []
            pilot_valid = 0
            for number, fold in enumerate(folds):
                demo, example_ids = examples[number]
                training = sorted(set(fold["train"]) - set(example_ids),
                                  key=lambda i: digest(f"pilot:{number}:{data.at[i, 'OBLIGACION_ID']}"))
                for pos in training[:SPEC["ensayo_train_por_fold"]]:
                    if process.poll() is not None:
                        raise RuntimeError(f"Se detuvo el motor: {monitor.reason}")
                    start = perf_counter()
                    answered = ask(X.loc[pos], demo, number, {"fase": "ensayo_train", "fold": 2021 + number,
                                                             "obligacion": data.at[pos, "OBLIGACION_ID"]}, log)
                    pilot_valid += answered is not None
                    durations.append(perf_counter() - start)
            p50, p95 = [float(np.percentile(durations, quantile)) for quantile in (50, 95)]
            use_full = p95 * sum(len(f["validation"]) for f in folds) <= SPEC["presupuesto_cv_completa_seg"]
            save(folder / "ensayo.json", {"n": len(durations), "validos": pilot_valid, "p50_s": p50, "p95_s": p95,
                                          "estimacion_5510_casos_s_p95": p95 * 5510, "modo": "completo" if use_full else "panel"})
            if not pilot_valid:
                raise RuntimeError("El ensayo train terminó sin ninguna salida válida")
            for number, fold in enumerate(folds):
                positions = fold["validation"] if use_full else plans[number]
                values = []
                for pos in positions:
                    if process.poll() is not None:
                        raise RuntimeError(f"Se detuvo el motor: {monitor.reason}")
                    values.append(ask(X.loc[pos], examples[number][0], number,
                                      {"fase": "validacion", "fold": 2021 + number, "lote": data.at[pos, "LOTE_ID"],
                                       "obligacion": data.at[pos, "OBLIGACION_ID"]}, log))
                frames.append((number, positions, values))
                print(f"LLM {2021 + number}: {sum(value is not None for value in values)}/{len(values)} JSON válidos", flush=True)
        result = pd.concat([prediction_frame(data, positions, 2021 + number, "smollm2_360m", values)
                            for number, positions, values in frames], ignore_index=True)
        result.to_csv(folder / "predicciones.csv", index=False)
        summary = compare_panel(result, folder)
        coverage = int(result.score.notna().sum())
        metadata = {"estado": "COMPLETO" if coverage == len(result) else "PARCIAL", "modo": "completo" if use_full else "panel",
                    "run_id": rid, "git_sha": tags["git.sha"], "validos": coverage, "solicitados": len(result),
                    "latencia_ensayo_p50_s": p50, "latencia_ensayo_p95_s": p95, "metricas": summary}
        save(folder / "resultado.json", metadata)
        tracker.log_metric(rid, "coverage", coverage / len(result))
        tracker.log_metric(rid, "latency_train_p50_s", p50)
        tracker.log_metric(rid, "latency_train_p95_s", p95)
        status = "FINISHED" if coverage else "FAILED"
    except Exception as error:
        save(folder / "fallo.json", {"tipo": type(error).__name__, "motivo": str(error), "utc": now()})
        raise
    finally:
        for path in folder.iterdir():
            if path.is_file():
                tracker.log_artifact(rid, str(path))
        tracker.set_terminated(rid, status)
        export_runs(tracker, eid)


if __name__ == "__main__":
    run()
