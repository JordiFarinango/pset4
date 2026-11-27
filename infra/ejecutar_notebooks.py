"""Ejecuta y conserva los notebooks en kernels locales separados."""
import argparse
from datetime import datetime, timezone
import importlib.metadata
import json
import os
from pathlib import Path
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / ".runtime/analitica"
EVIDENCE = ROOT / "docs/evidencia/fase_3_1"
PACKAGES = ("numpy", "pandas", "pyarrow", "scipy", "scikit-learn", "matplotlib", "ipykernel", "nbformat", "nbclient")


def run_notebooks(names, evidence):
    for resource in ("JUPYTER_RUNTIME_DIR", "JUPYTER_CONFIG_DIR", "JUPYTER_DATA_DIR", "IPYTHONDIR", "MPLCONFIGDIR"):
        path = RUNTIME / resource.lower()
        path.mkdir(parents=True, exist_ok=True)
        os.environ[resource] = str(path)
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    from jupyter_client import KernelManager
    from jupyter_client.kernelspec import KernelSpecManager
    from nbclient import NotebookClient
    import nbformat

    kernel = RUNTIME / "kernels/pset4-analitica"
    kernel.mkdir(parents=True, exist_ok=True)
    (kernel / "kernel.json").write_text(json.dumps({
        "argv": [sys.executable, "-m", "ipykernel_launcher", "-f", "{connection_file}"],
        "display_name": "Python PSet #4", "language": "python",
    }), encoding="utf-8")
    specs = KernelSpecManager(kernel_dirs=[str(kernel.parent)], ensure_native_kernel=False)
    runs = []
    for name in names:
        path = ROOT / "notebooks" / name
        notebook = nbformat.read(path, as_version=4)
        start = perf_counter()
        manager = KernelManager(kernel_name="pset4-analitica", kernel_spec_manager=specs)
        NotebookClient(notebook, km=manager, timeout=120, allow_errors=False).execute(
            cwd=str(path.parent), cleanup_kc=True,
        )
        nbformat.validate(notebook)
        nbformat.write(notebook, path)
        runs.append({"notebook": name, "segundos": round(perf_counter() - start, 3),
                     "celdas_de_codigo": sum(cell.cell_type == "code" for cell in notebook.cells),
                     "errores": 0})
        print(f"{name}: OK", flush=True)
    evidence.mkdir(parents=True, exist_ok=True)
    (evidence / "ejecucion-notebooks.json").write_text(json.dumps({
        "completado_en_utc": datetime.now(timezone.utc).isoformat(), "python": sys.version.split()[0],
        "dependencias": {name: importlib.metadata.version(name) for name in PACKAGES}, "notebooks": runs,
    }, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--todos", action="store_true", help="Ejecutar los siete notebooks secuencialmente")
    args = parser.parse_args()
    if args.todos:
        names = tuple(path.name for path in sorted((ROOT / "notebooks").glob("*.ipynb")))
        run_notebooks(names, ROOT / "docs/evidencia/fase_4_5")
    else:
        run_notebooks(("01_eda.ipynb", "02_features.ipynb"), EVIDENCE)
