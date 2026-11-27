"""Imprime un YAML de demostración válido para un único minuto UTC."""
from argparse import ArgumentParser
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys

FLOW = Path(__file__).resolve().parents[1] / "kestra/ingesta.yml"


def render(text, instant, *, load_2020=False):
    slot = instant.strftime("%Y-%m-%d %H:%M")
    head, marker, demo = text.partition("  - id: demostracion_acotada\n")
    if not marker or "    disabled: true\n" not in demo or '{{ false }}' not in demo:
        raise ValueError("Se requiere el trigger base de demostración deshabilitado")
    demo = demo.replace("    disabled: true\n", "    disabled: false\n", 1).replace(
        '{{ false }}', "{{ trigger.date | date('yyyy-MM-dd HH:mm', timeZone='UTC') == '" + slot + "' }}", 1)
    if load_2020:
        marker = "  - id: demostracion_carga_2020\n"
        original_inputs = "      modo: validar\n      cohortes: [2019]\n"
        if original_inputs not in demo:
            raise ValueError("El ejemplo base debe validar solo 2019")
        demo = demo.replace(original_inputs, "      modo: cargar\n      cohortes: [2020]\n", 1)
    return head + marker + demo


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--cargar-2020", action="store_true")
    args = parser.parse_args()
    future = (datetime.now(timezone.utc) + timedelta(minutes=4)).replace(second=0, microsecond=0)
    sys.stdout.reconfigure(encoding="utf-8")
    print(render(FLOW.read_text(encoding="utf-8"), future, load_2020=args.cargar_2020), end="")
