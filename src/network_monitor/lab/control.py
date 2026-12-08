"""Local supervisor control: OS locks, process identity and authenticated requests."""

import errno
import hashlib
import hmac
import json
import math
import os
import re
import socket
import subprocess
import sys
import threading
import time
from dataclasses import asdict
from pathlib import Path


def private_directory(path):
    path.mkdir(parents=True, mode=0o700, exist_ok=True)
    if os.name != "nt":
        path.chmod(0o700)


class FileLock:
    """Do not unlink lock files: ownership belongs to the open OS-locked descriptor."""

    def __init__(self, path, timeout=15):
        self.path, self.timeout, self.file = path, timeout, None

    def __enter__(self):
        private_directory(self.path.parent)
        descriptor = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600)
        self.file = os.fdopen(descriptor, "r+b", buffering=0)
        if self.path.stat().st_size == 0:
            self.file.write(b"0")
        deadline = time.monotonic() + self.timeout
        while True:
            try:
                self.file.seek(0)
                if os.name == "nt":
                    import msvcrt

                    msvcrt.locking(descriptor, msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return self
            except OSError as exc:
                if exc.errno not in {errno.EACCES, errno.EAGAIN, errno.EDEADLK}:
                    self.file.close()
                    raise
                if time.monotonic() >= deadline:
                    self.file.close()
                    raise RuntimeError("Otra operación o instancia posee el laboratorio.") from None
                time.sleep(0.05)

    def __exit__(self, *_):
        if os.name == "nt":
            import msvcrt

            self.file.seek(0)
            msvcrt.locking(self.file.fileno(), msvcrt.LK_UNLCK, 1)
        self.file.close()


def settings_payload(settings):
    return {**asdict(settings), "directory": str(settings.directory)}


def fingerprint(settings, token):
    data = json.dumps(settings_payload(settings), sort_keys=True).encode()
    return hmac.new(token.encode(), data, hashlib.sha256).hexdigest()


def read_state(directory):
    path = directory / "run/state.json"
    try:
        if path.stat().st_size > 4096:
            raise ValueError
        state = json.loads(path.read_text())
        if (
            type(state["pid"]) is not int
            or state["pid"] <= 0
            or type(state["port"]) is not int
            or not 0 < state["port"] <= 65535
            or not isinstance(state["created"], (int, float))
            or not math.isfinite(state["created"])
            or state["created"] <= 0
            or not isinstance(state["token"], str)
            or not re.fullmatch(r"[0-9a-f]{64}", state["token"])
            or not isinstance(state["instance"], str)
            or not re.fullmatch(r"[0-9a-f]{32}", state["instance"])
            or not isinstance(state["fingerprint"], str)
            or not re.fullmatch(r"[0-9a-f]{64}", state["fingerprint"])
        ):
            raise ValueError
        return state
    except FileNotFoundError:
        return None
    except (KeyError, TypeError, ValueError):
        raise RuntimeError(
            "El estado del laboratorio es inválido; revisa run/state.json."
        ) from None


def same_process(state):
    try:
        import psutil
    except ImportError:
        raise RuntimeError('Instala las dependencias con pip install ".[lab]".') from None
    try:
        process = psutil.Process(state["pid"])
        return (
            process.create_time() == state["created"] and process.status() != psutil.STATUS_ZOMBIE
        )
    except psutil.NoSuchProcess:
        return False
    except psutil.AccessDenied:
        raise RuntimeError("No se puede verificar la identidad del supervisor.") from None


def receive_line(connection, *, timeout):
    """Bound the whole frame, including peers that drip one byte before each timeout."""
    deadline = time.monotonic() + timeout
    incoming = bytearray()
    while len(incoming) <= 4096:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError
        connection.settimeout(remaining)
        chunk = connection.recv(4097 - len(incoming))
        if not chunk:
            raise ValueError("Trama incompleta.")
        incoming.extend(chunk)
        end = incoming.find(b"\n")
        if end >= 0:
            if end >= 4096:
                raise ValueError("Trama demasiado larga.")
            return bytes(incoming[: end + 1])
    raise ValueError("Trama demasiado larga.")


def request(state, action):
    if not same_process(state):
        raise RuntimeError("El supervisor registrado ya no existe.")
    try:
        with socket.create_connection(("127.0.0.1", state["port"]), timeout=2) as connection:
            connection.sendall(
                json.dumps(
                    {"token": state["token"], "instance": state["instance"], "action": action}
                ).encode()
                + b"\n"
            )
            wire = receive_line(connection, timeout=2)
            result = json.loads(wire)
            if result.get("instance") != state["instance"] or result.get("pid") != state["pid"]:
                raise ValueError
            return result
    except (OSError, ValueError, AttributeError):
        raise RuntimeError(
            "El supervisor no respondió de forma verificable; consulta sus registros."
        ) from None


def remove_state(directory, instance):
    state = read_state(directory)
    if state and state["instance"] == instance:
        (directory / "run/state.json").unlink(missing_ok=True)


class LabController:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.child = None

    def status(self):
        state = read_state(self.directory)
        if state is None or not same_process(state):
            return {"status": "stopped"}
        return request(state, "status")

    def start(self, settings, *, stopped=None, timeout=30):
        stopped = stopped or threading.Event()
        with FileLock(self.directory / "run/operations.lock"):
            state = read_state(self.directory)
            if state and same_process(state):
                if not hmac.compare_digest(
                    state["fingerprint"], fingerprint(settings, state["token"])
                ):
                    raise RuntimeError(
                        "La instancia usa otra configuración; detenla antes de iniciar."
                    )
                result = request(state, "status")
                if result["status"] != "ready":
                    raise RuntimeError("El laboratorio existente no está disponible.")
                return result, False
            if stopped.is_set():
                raise RuntimeError("Arranque cancelado.")
            private_directory(self.directory / "logs")
            bootstrap = self.directory / "logs/bootstrap.log"
            if bootstrap.exists() and bootstrap.stat().st_size > 1048576:
                os.replace(bootstrap, bootstrap.with_suffix(".log.1"))
            options = (
                {"start_new_session": True}
                if os.name != "nt"
                else {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
            )
            # Configuration, including credentials, travels through stdin, never argv or disk.
            with bootstrap.open("ab") as output:
                child = subprocess.Popen(
                    [sys.executable, "-m", "network_monitor.lab.supervisor"],
                    stdin=subprocess.PIPE,
                    stdout=output,
                    stderr=output,
                    close_fds=True,
                    **options,
                )
            self.child = child
            try:
                child.stdin.write(json.dumps(settings_payload(settings)).encode())
                child.stdin.close()
                deadline = time.monotonic() + timeout
                while not stopped.is_set() and time.monotonic() < deadline:
                    if child.poll() is not None:
                        raise RuntimeError(
                            "El laboratorio no inició; consulta lab logs y logs/bootstrap.log."
                        )
                    state = read_state(self.directory)
                    if state and state["pid"] == child.pid and same_process(state):
                        result = request(state, "status")
                        if result["status"] == "ready":
                            return result, True
                    stopped.wait(0.05)
                raise RuntimeError("Se agotó el plazo de inicio del laboratorio o fue cancelado.")
            except BaseException:
                # This Popen is owned by this invocation; never signal a PID from a state file.
                if child.poll() is None:
                    child.terminate()
                    try:
                        child.wait(timeout=15)
                    except subprocess.TimeoutExpired:
                        child.kill()
                        child.wait(timeout=5)
                raise

    def stop(self, *, expected_instance=None):
        with FileLock(self.directory / "run/operations.lock"):
            state = read_state(self.directory)
            if state is None or not same_process(state):
                if state:
                    remove_state(self.directory, state["instance"])
                return {"status": "stopped"}
            if expected_instance and state["instance"] != expected_instance:
                return {"status": "unchanged"}
            request(state, "stop")
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                current = read_state(self.directory)
                if current is None or current["instance"] != state["instance"]:
                    if self.child is not None and self.child.pid == state["pid"]:
                        self.child.wait(timeout=3)
                    return {"status": "stopped"}
                time.sleep(0.05)
            raise RuntimeError("El supervisor no completó el cierre dentro del plazo.")
