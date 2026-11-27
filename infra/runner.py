"""Transporte privado Kestra → ejecutor, sin comandos ni rutas en la solicitud."""
from contextlib import nullcontext
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
import re
import signal
import subprocess
from threading import Lock


class RunnerError(ValueError):
    pass


def run_process(command, timeout, *, environment=None, log=None):
    output = log.open("wb") if log else nullcontext(subprocess.DEVNULL)
    with output as stream, subprocess.Popen(command, env=environment, stdout=stream,
                                            stderr=subprocess.STDOUT, start_new_session=True) as process:
        try:
            result = process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()
            raise RunnerError("LIMITE_TIEMPO_PROCESO") from None
    return result


def parse_job(payload):
    if not isinstance(payload, dict) or set(payload) != {"ejecucion", "cohorte", "modo"}:
        raise RunnerError("PARAMETROS")
    run, year, mode = payload["ejecucion"], payload["cohorte"], payload["modo"]
    if not isinstance(run, str) or not re.fullmatch(r"[A-Za-z0-9]{1,64}", run):
        raise RunnerError("EJECUCION_INVALIDA")
    if type(year) is not int or year not in range(2019, 2025):
        raise RunnerError("COHORTE_INVALIDA")
    if mode not in ("validar", "cargar", "reconciliar"):
        raise RunnerError("MODO_INVALIDO")
    return run, year, mode


def serve(handlers, stage_errors=(RunnerError,)):
    lock = Lock()

    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            self.request.settimeout(5)
            super().setup()

        def reply(self, status, value):
            body = json.dumps(value).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def do_GET(self):
            healthy = self.path == "/health"
            self.reply(200 if healthy else 404, {"ok": healthy})

        def do_POST(self):
            if self.path not in handlers:
                self.reply(404, {"error": "ETAPA_DESCONOCIDA"})
                return
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 512:
                    raise RunnerError("TAMANO_PETICION")
                run, year, mode = parse_job(json.loads(self.rfile.read(size)))
            except (ValueError, TimeoutError):
                self.reply(400, {"error": "SOLICITUD_INVALIDA"})
                return
            if not lock.acquire(blocking=False):
                self.reply(409, {"error": "ETAPA_EN_CURSO"})
                return
            try:
                result = handlers[self.path](run, year, mode)
            except stage_errors as exc:
                self.reply(422, {"error": str(exc)})
            except Exception as exc:
                # Evita exponer datos de conexión, SQL o rutas de secretos.
                self.reply(500, {"error": "ETAPA_FALLIDA", "tipo": type(exc).__name__})
            else:
                self.reply(200, {"ejecucion": run, "cohorte": year, **result})
            finally:
                lock.release()

        def log_message(self, *_):
            pass

    ThreadingHTTPServer(("0.0.0.0", 8090), Handler).serve_forever()
