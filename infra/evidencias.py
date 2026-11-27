"""Recupera originales, consolida copias de difusión y verifica huellas sin servicios."""
from argparse import ArgumentParser
from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
from ipaddress import ip_address
import json
from pathlib import Path
import re
from zipfile import ZipFile, ZIP_DEFLATED

from infra.compose_local import ROOT, compose, kestra

EVIDENCE = ROOT / "docs/evidencia"
PHASE = EVIDENCE / "fase_2_5"
RECOVERED = PHASE / "recuperados"
MANIFEST = PHASE / "manifiesto.json"
ARCHIVE = PHASE / "paquete-publico.zip"
PUBLIC_MANIFEST = "manifiesto-publico.json"
HISTORICAL = ("fase_2_2", "fase_2_3", "fase_2_4")
ID = re.compile(r"[A-Za-z0-9]{1,64}")
IP = re.compile(r"(?<![.\d])(?:\d{1,3}\.){3}\d{1,3}(?![.\d])")
SECRET = re.compile(
    r"""-----BEGIN (?:[A-Z ]+ )?PRIVATE KEY-----"""
    r"""|\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"""
    r"""|\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"""
    r"""|(?i:\bAuthorization"?\s*:\s*"?\s*(?:Basic|Bearer)\s+[A-Za-z0-9+/=_-]{12,})"""
    r"""|\w+://[^/@\s:]+:[^/@\s]+@"""
    r"""|(?im:^\s*(?:export\s+)?(?:PASSWORD|TOKEN|KESTRA_ADMIN_PASSWORD|POSTGRES_PASSWORD|DBT_ENV_SECRET_PRIVATE_KEY_PASSPHRASE)\s*=\s*\S+)"""
    r"""|(?i:"(?:private_key|private_key_passphrase|passphrase|password|access_token|secret_key|api_key)"\s*:\s*"[^"\n]+")"""
)


def json_bytes(data):
    return (json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def load(path):
    return json.loads(path.read_bytes())


def digest(data):
    return sha256(data).hexdigest()


def relative(path):
    return path.relative_to(ROOT).as_posix()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def save_original(path, data):
    if path.is_file():
        require(path.read_bytes() == data, f"El original recuperado difiere: {relative(path)}")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(data)


def download_output(iteration, task):
    require(ID.fullmatch(iteration) and ID.fullmatch(task["taskRunId"]), "ID Kestra inválido")
    raw = kestra(f"outputs/tasks/{iteration}/{task['taskRunId']}")
    response = json.loads(raw)
    require(response["code"] == 200, "La salida HTTP histórica no es 200")
    return raw, json.loads(response["body"])


def correlation(stage, label, execution, iteration, year, files, queries=None):
    return {"fase": stage, "etapa": label, "ejecucion": execution, "iteracion": iteration, "cohorte": year,
            "archivos": [relative(file) for file in files], "query_ids": queries or []}


def query_ids(path):
    return [entry["query_id"] for entry in load(path) if entry.get("query_id")]


def historical_index():
    sources = []
    root = EVIDENCE / "fase_2_2"
    for label in ("manual", "programada"):
        entry = load(root / f"{label}-recibos.json")
        for iteration in entry["iteraciones"]:
            sources.append(correlation("2.2", "validar", entry["ejecucion"], iteration["ejecucion_iteracion"],
                                       iteration["recibo_raw"]["cohorte"],
                                       [root / f"{label}.json", root / f"{label}-recibos.json"]))
    root = EVIDENCE / "fase_2_3"
    for label, snapshot in (("primera", "primera"), ("repeticion", "repeticion")):
        entry = load(root / f"{label}.json")
        audit = root / f"artefactos-{entry['id']}/bridge"
        reading = root / f"relectura-{snapshot}"
        for task, name in (("raw", "raw"), ("dbt_gold", "dbt-gold"), ("publicar", "publicar")):
            path = audit / f"{name}-queries.json"
            related, ids = [root / f"{label}.json", path], query_ids(path)
            if task == "dbt_gold":
                result = audit / "dbt/run_results.json"
                related.append(result)
                ids.extend(row["adapter_response"]["query_id"] for row in load(result)["results"])
            sources.append(correlation("2.3", task, entry["id"], entry["iteracion"], 2019,
                                       related, ids))
        spark_dir = audit.parent / "spark"
        sources.append(correlation("2.3", "spark", entry["id"], entry["iteracion"], 2019,
                                   [root / f"{label}.json", spark_dir / "spark_metrics.json", spark_dir / "spark.log"]))
        sources.append(correlation("2.3", "relectura", entry["id"], entry["iteracion"], 2019,
                                   [reading / "resultado.json", reading / "obt-snowflake.parquet",
                                    reading / "queries.json"], query_ids(reading / "queries.json")))
    return sources


def independent_reads(source, retry, child):
    entries = []
    reading = source / "despues-retry-orquestado"
    entries.append(correlation("2.4", "relectura_post_retry", retry, child, 2019,
                               [reading / "queries.json", reading / "resultado.json"], query_ids(reading / "queries.json")))
    for label, years in (("despues2020", [2019, 2020]), ("poblacion-final", list(range(2019, 2025)))):
        reading = source / label
        entry = correlation("2.4", label, None, None, None,
                            [reading / "queries.json", reading / "resultado.json", reading / "obt-snowflake.parquet"],
                            query_ids(reading / "queries.json"))
        entries.append({**entry, "cohortes": years, "tipo": "sesion_independiente"})
    return entries


def recover():
    """Lee exclusivamente outputs guardados en Kestra y Parquet de los volúmenes."""
    source = EVIDENCE / "fase_2_4"
    targets = [(2019, "retry-orquestador-iteracion")] + [
        (year, "programada-iteracion" if year == 2020 else f"backfill-iteracion-{year}")
        for year in range(2020, 2025)
    ]
    files = {}
    index = historical_index()
    for year, stem in targets:
        iteration_file = source / f"{stem}.json"
        iteration = load(iteration_file)
        parent = iteration["parentId"]
        child = iteration["id"]
        require(ID.fullmatch(parent) and int(iteration["loopRun"]["value"]) == year,
                f"Padre o ventana inválida en {stem}")
        year_dir = RECOVERED / str(year)
        artifacts = source / f"artefactos-{year}"
        payloads = {}
        names = {"raw": "raw", "dbt_gold": "dbt-gold", "publicar": "publicar", "verificar": "verificar"}
        for task in load(source / f"{stem}-recibos.json"):
            name = task["taskId"]
            require(name in (*names, "spark"), "Tarea inesperada en el histórico")
            path = year_dir / "kestra" / f"{name}.json"
            if path.is_file():
                raw = path.read_bytes()
                response = json.loads(raw)
                require(response["code"] == 200, "La salida archivada no es 200")
                body = json.loads(response["body"])
            else:
                raw, body = download_output(child, task)
            require(body["ejecucion"] == parent and body["cohorte"] == year,
                    f"Identidad de salida histórica incorrecta: {year}/{name}")
            files[path] = raw
            payloads[name] = body
            related = [iteration_file, path]
            ids = []
            if year != 2019 and name in names:
                audit = artifacts / "bridge" / f"{names[name]}-queries.json"
                related.append(audit)
                ids = query_ids(audit)
                if name == "dbt_gold":
                    results = artifacts / "bridge/dbt/run_results.json"
                    related.append(results)
                    ids.extend(row["adapter_response"]["query_id"] for row in load(results)["results"])
            if year == 2019:
                readback = source / "despues-retry-orquestado/queries.json"
                related.append(readback)
            index.append(correlation("2.4", name, parent, child, year, related, ids))
        if year == 2019:
            require(set(payloads) == {"raw"} and payloads["raw"]["estado"] == "FUENTE_VERIFICADA",
                    "Recibo del retry histórico inesperado")
            index.extend(independent_reads(source, parent, child))
            continue
        require(set(payloads) == ({"raw", "dbt_gold", "spark", "publicar"} |
                ({"verificar"} if year > 2020 else set())), "Secuencia histórica incompleta")
        receipt = load(artifacts / "spark/spark.json")
        require(len({value["particion"] for value in payloads.values()} | {receipt["particion"]}) == 1,
                "Particiones divergentes en los recibos")
        gold = payloads["dbt_gold"]["archivos"]
        spark = payloads["spark"]["sha256_parquet"]
        require(gold == receipt["archivos"] and spark == receipt["archivo_obt"],
                "Las huellas del recibo Spark difieren de las salidas Kestra")
        for volume, names_and_hashes in (("gold", gold), ("spark-out", {"obt": spark})):
            for name, expected in names_and_hashes.items():
                path = year_dir / volume / f"{name}.parquet"
                raw = path.read_bytes() if path.is_file() else compose(
                    "exec", "-T", "bridge", "cat", f"/{volume}/{parent}/{year}/{name}.parquet")
                require(digest(raw) == expected, f"Huella binaria divergente: {year}/{name}")
                files[path] = raw
                audit = artifacts / "bridge/dbt-gold-queries.json" if volume == "gold" else (
                    artifacts / "bridge/publicar-queries.json")
                index.append(correlation("2.4", volume, parent, child, year,
                                         [path, artifacts / "spark/spark.json", audit], query_ids(audit)))
    require(len(files) == 40, "La recuperación requiere 25 salidas HTTP y 15 Parquet")
    for path, raw in files.items():
        save_original(path, raw)
    idx = RECOVERED / "indice.json"
    if idx.exists():
        prior = load(idx)
        if prior["correlaciones"] != index:
            idx.write_bytes(json_bytes({**prior, "indexado_en_utc": utc_now(), "correlaciones": index}))
    else:
        save_original(idx, json_bytes({"recuperado_en_utc": utc_now(), "correlaciones": index}))
    print("Recuperados 25 cuerpos históricos y 15 Parquet. Identidades y huellas de intercambio conciliadas.")


def sanitized(data, name):
    if name.endswith(".parquet"):
        require(data[:4] == data[-4:] == b"PAR1", f"Parquet ilegible: {name}")
        return data
    value = data.decode("utf-8-sig")
    require(not SECRET.search(value), f"Indicio de credencial en {name}")

    def replace_ip(match):
        try:
            address = ip_address(match.group())
        except ValueError:
            return match.group()
        return "[IP privada]" if address.is_private and not address.is_loopback else match.group()

    value = IP.sub(replace_ip, value)
    value = re.sub(r"(?i)[A-Z]:(?:\\{1,2}|/)(?:Users|ProgramData)(?:\\{1,2}|/)[^\s\"<>]+",
                   "[ruta local]", value)
    value = re.sub(r"docker-desktop://[^\s\"<>]+", "[ruta local]", value)
    value = value.replace("Validaci\ufffdn o reconstrucci\ufffdn", "Validación o reconstrucción")
    require("\ufffd" not in value, f"Error de codificación sin resolver en {name}")
    if name.endswith(".json"):
        json.loads(value)
    return value.encode("utf-8")


def consolidate():
    require((RECOVERED / "indice.json").is_file(), "Falta recuperar los originales")
    paths = sorted(p for folder in (*HISTORICAL, "fase_2_5") for p in (EVIDENCE / folder).rglob("*")
                   if p.is_file() and p not in (ARCHIVE, MANIFEST))
    sources, public_files = [], []
    buffer = BytesIO()
    with ZipFile(buffer, "w", compression=ZIP_DEFLATED) as package:
        for path in paths:
            name = relative(path)
            data = path.read_bytes()
            category = ("original_recuperado" if RECOVERED in path.parents and path.name != "indice.json"
                        else "verificacion_posterior" if PHASE in path.parents else "comprobante_historico")
            sources.append({"ruta": name, "sha256": digest(data), "bytes": len(data), "clase": category})
            copy = sanitized(data, name)
            package.writestr(name, copy)
            public_files.append({"ruta": name, "sha256": digest(copy), "bytes": len(copy),
                                 "clase": "copia_publica_sanitizada" if data != copy else "copia_publica_identica",
                                 "sha256_original": digest(data)})
        package.writestr(PUBLIC_MANIFEST, json_bytes({"creado_en_utc": utc_now(), "archivos": public_files}))
    archive = buffer.getvalue()
    ARCHIVE.write_bytes(archive)
    MANIFEST.write_bytes(json_bytes({"creado_en_utc": utc_now(), "algoritmo": "SHA-256", "archivos": sources,
                                     "paquete_publico": {"ruta": relative(ARCHIVE),
                                                        "sha256": digest(archive)}}))
    verify()


def verify_archive(path):
    with ZipFile(path) as package:
        manifest = json.loads(package.read(PUBLIC_MANIFEST))
        members = [row["ruta"] for row in manifest["archivos"]]
        require(sorted(package.namelist()) == sorted([PUBLIC_MANIFEST, *members])
                and len(members) == len(set(members)), "Contenido inesperado en el ZIP")
        for row in manifest["archivos"]:
            data = package.read(row["ruta"])
            require((digest(data), len(data)) == (row["sha256"], row["bytes"]),
                    f"Huella de copia pública divergente: {row['ruta']}")
            require(sanitized(data, row["ruta"]) == data, f"Copia pública sin sanitizar: {row['ruta']}")
    return manifest["archivos"]


def verify():
    m = load(MANIFEST)
    by_path = {}
    for row in m["archivos"]:
        path = ROOT / row["ruta"]
        require(path.resolve().is_relative_to(EVIDENCE.resolve()) and row["ruta"] not in by_path,
                "La ruta del manifiesto es inesperada o se repite")
        data = path.read_bytes()
        require((digest(data), len(data)) == (row["sha256"], row["bytes"]), f"Huella divergente: {row['ruta']}")
        by_path[row["ruta"]] = row["sha256"]
    require(m["paquete_publico"]["ruta"] == relative(ARCHIVE)
            and digest(ARCHIVE.read_bytes()) == m["paquete_publico"]["sha256"], "Huella del ZIP divergente")
    copies = verify_archive(ARCHIVE)
    require({row["ruta"]: row["sha256_original"] for row in copies} == by_path,
            "El manifiesto público y el original no se corresponden")
    print(f"Verificados sin servicios {len(by_path)} archivos y {len(copies)} copias del paquete público.")


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("recuperar", "consolidar", "verificar", "verificar-zip"))
    parser.add_argument("archive", nargs="?", type=Path)
    args = parser.parse_args()
    if args.action == "verificar-zip":
        if not args.archive:
            parser.error("verificar-zip requiere la ruta del ZIP")
        print(f"Verificadas {len(verify_archive(args.archive))} copias del ZIP, sin servicios.")
    else:
        {"recuperar": recover, "consolidar": consolidate, "verificar": verify}[args.action]()


if __name__ == "__main__":
    main()
