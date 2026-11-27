"""Contrasta versiones del entorno Python con avisos de PyPI."""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from importlib.metadata import distributions
import json
from pathlib import Path
from urllib.parse import quote
from urllib.request import urlopen


def packages():
    return sorted({(item.metadata["Name"], item.version) for item in distributions() if item.metadata["Name"]})


def lookup(item):
    name, version = item
    path = f"{quote(name, safe='')}/{quote(version, safe='')}"
    try:
        with urlopen(f"https://pypi.org/pypi/{path}/json", timeout=10) as stream:
            advisories = json.load(stream)["vulnerabilities"]
    except (OSError, KeyError, ValueError) as error:
        return {"paquete": name, "version": version, "error": type(error).__name__}
    return {"paquete": name, "version": version,
            "avisos": [{key: entry[key] for key in ("id", "fixed_in", "link") if key in entry}
                       for entry in advisories if not entry.get("withdrawn")]}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--paquetes", type=Path, help="Lista JSON de pares nombre y versión de una imagen")
    parser.add_argument("--salida", type=Path, default=Path("docs/evidencia/fase_4_5/dependencias-verificadas.json"))
    args = parser.parse_args()
    items = json.loads(args.paquetes.read_text(encoding="utf-8-sig")) if args.paquetes else packages()
    with ThreadPoolExecutor(max_workers=6) as workers:
        rows = list(workers.map(lookup, items))
    result = {"fuente": "PyPI, JSON por versión", "versiones_consultadas": len(rows),
              "avisos": [row for row in rows if row.get("avisos")],
              "errores": [row for row in rows if row.get("error")]}
    args.salida.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{len(rows)} versiones consultadas, {len(result['avisos'])} con avisos, {len(result['errores'])} sin respuesta")


if __name__ == "__main__":
    main()
