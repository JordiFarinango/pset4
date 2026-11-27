"""Operación portátil del proyecto con Docker Compose y la API local de Kestra."""
from argparse import ArgumentParser
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys

from infra.compose_local import ROOT, compose, kestra

NAMESPACE = "pset4.sintetico"
FLOW = "ingesta"
YEARS = range(2019, 2025)
EXECUTION_ID = re.compile(r"[A-Za-z0-9]{1,64}")


def main():
    parser = ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("estado")
    commands.add_parser("inventario")
    flow = commands.add_parser("flujo")
    flow.add_argument("accion", choices=("crear", "actualizar", "validar"))
    flow.add_argument("--archivo", type=Path, default=ROOT / "kestra/ingesta.yml")
    run = commands.add_parser("ejecutar")
    run.add_argument("modo", choices=("validar", "cargar", "reconciliar"))
    run.add_argument("cohortes", type=int, choices=YEARS, nargs="+")
    run.add_argument("--verificar-ventanas", action="store_true")
    run.add_argument("--prueba-retry", action="store_true")
    info = commands.add_parser("ejecucion")
    info.add_argument("id")
    children = commands.add_parser("iteraciones")
    children.add_argument("id")
    output = commands.add_parser("salida")
    output.add_argument("id")
    output.add_argument("tarea")
    args = parser.parse_args()

    if args.command == "estado":
        sys.stdout.buffer.write(compose("ps"))
        return
    if args.command == "inventario":
        stamp = datetime.now(timezone.utc).strftime("inventario%Y%m%d%H%M%S%f")
        compose("exec", "-T", "bridge", "python3", "-m", "ingesta.verificar_snowflake", "inventory", stamp)
        result = compose("exec", "-T", "bridge", "cat", f"/gold/verificacion/{stamp}/resultado.json")
    elif args.command == "flujo":
        method, route = {"crear": ("POST", "flows"), "actualizar": ("PUT", f"flows/{NAMESPACE}/{FLOW}"),
                         "validar": ("POST", "flows/validate")}[args.accion]
        result = kestra(route, method=method, source=args.archivo.read_bytes())
    elif args.command == "ejecutar":
        form = {"modo": args.modo, "cohortes": json.dumps(args.cohortes),
                "verificar_ventanas": str(args.verificar_ventanas).lower(),
                "prueba_retry": str(args.prueba_retry).lower()}
        result = kestra(f"executions/{NAMESPACE}/{FLOW}", method="POST", form=form)
    else:
        if not EXECUTION_ID.fullmatch(args.id):
            parser.error("ID de ejecución inválido")
        if args.command == "iteraciones":
            query = f"SELECT id FROM executions WHERE parent_id='{args.id}' ORDER BY loop_run_index"
            rows = compose("exec", "-T", "postgres", "psql", "-U", "kestra", "-d", "kestra", "-Atc", query)
            result = json.dumps({"padre": args.id, "iteraciones": rows.decode("utf-8").splitlines()})
        elif args.command == "salida":
            if not EXECUTION_ID.fullmatch(args.tarea):
                parser.error("ID de task run inválido")
            result = kestra(f"outputs/tasks/{args.id}/{args.tarea}")
        else:
            result = kestra(f"executions/{args.id}")
    print(json.dumps(json.loads(result), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
