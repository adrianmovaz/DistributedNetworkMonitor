"""Own listeners and publish an authenticated control endpoint after real readiness."""

import hmac
import json
import logging
import os
import secrets
import signal
import socketserver
import sys
import tempfile
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path
from uuid import uuid4

from network_monitor.doctor_command import check_services
from network_monitor.lab.config import LabSettings
from network_monitor.lab.control import (
    FileLock,
    fingerprint,
    private_directory,
    receive_line,
    remove_state,
)
from network_monitor.lab.runtime import Laboratory

SERVICES = ("dns", "snmp", "smtp", "ftp")


def configure_logs(directory):
    private_directory(directory / "logs")
    handlers = []
    for name in (*SERVICES, "supervisor"):
        logger = logging.getLogger(f"network_monitor.lab.{name}")
        handler = RotatingFileHandler(
            directory / "logs" / f"{name}.log", maxBytes=1048576, backupCount=3, encoding="utf-8"
        )
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        handlers.append((logger, handler))
    logging.getLogger("mail.log").setLevel(logging.WARNING)
    return handlers


def write_state(directory, state):
    descriptor, name = tempfile.mkstemp(prefix=".state-", dir=directory / "run")
    path = Path(name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(state, stream)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(path, directory / "run/state.json")
    finally:
        path.unlink(missing_ok=True)


def serve(settings, *, announce=True):
    import psutil

    stopped = threading.Event()
    previous, handlers = {}, []
    instance = uuid4().hex
    token = secrets.token_hex(32)
    state_published = False
    # The worker is launched with -m, where __name__ is __main__.
    logger = logging.getLogger("network_monitor.lab.supervisor")
    try:
        for signum in (signal.SIGINT, signal.SIGTERM):
            previous[signum] = signal.signal(signum, lambda *_: stopped.set())
        with FileLock(settings.directory / "run/instance.lock", timeout=0):
            handlers = configure_logs(settings.directory)
            with Laboratory(settings) as lab:
                if stopped.is_set():
                    return 0
                if check_services(lab.clients)["status"] != "ready":
                    raise RuntimeError("Los servicios no superaron el diagnóstico de inicio.")
                identity = {"instance": instance, "pid": os.getpid()}

                class Handler(socketserver.StreamRequestHandler):
                    def handle(self):
                        self.request.settimeout(1)
                        try:
                            wire = receive_line(self.request, timeout=1)
                            command = json.loads(wire)
                            supplied = command.get("token")
                            if not isinstance(supplied, str) or not hmac.compare_digest(
                                supplied, token
                            ):
                                return
                            if command.get("instance") != instance:
                                return
                            action = command.get("action")
                            if action not in {"status", "stop"}:
                                return
                            result = {
                                **identity,
                                "status": "ready" if lab.healthy else "unavailable",
                                "services": lab.addresses,
                            }
                            if action == "stop":
                                result["status"] = "stopping"
                                stopped.set()
                            self.wfile.write(json.dumps(result).encode() + b"\n")
                        except (OSError, ValueError, AttributeError, TypeError):
                            return

                with socketserver.TCPServer(("127.0.0.1", 0), Handler) as control:
                    control.timeout = 0.2
                    state = {
                        **identity,
                        "token": token,
                        "port": control.server_address[1],
                        "created": psutil.Process().create_time(),
                        "fingerprint": fingerprint(settings, token),
                    }
                    write_state(settings.directory, state)
                    state_published = True
                    logger.info("Laboratorio disponible; cuatro servicios verificados.")
                    if announce:
                        print(
                            json.dumps({**identity, "status": "ready", "services": lab.addresses}),
                            flush=True,
                        )
                    while not stopped.is_set():
                        if not lab.healthy:
                            raise RuntimeError("Un servicio dejó de funcionar.")
                        control.handle_request()
            # Publish removal only after all protocol sockets and workers have closed.
            remove_state(settings.directory, instance)
            state_published = False
        return 0
    except (OSError, ValueError, RuntimeError):
        logger.error("Falló el laboratorio; revisa puertos, dependencias y permisos.")
        return 1
    finally:
        if state_published:
            remove_state(settings.directory, instance)
        for signum, handler in previous.items():
            signal.signal(signum, handler)
        for logger, handler in handlers:
            logger.removeHandler(handler)
            handler.close()


def main():
    try:
        payload = sys.stdin.buffer.read(16385)
        if len(payload) > 16384:
            raise ValueError
        settings = LabSettings(**json.loads(payload))
        return serve(settings, announce=False)
    except (ImportError, OSError, ValueError, TypeError):
        print(
            'No se pudo iniciar el supervisor; verifica la instalación de ".[lab]".',
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
