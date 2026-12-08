"""Bounded passive FTP server implemented with sockets and the standard library."""

import hmac
import logging
import os
import socket
import socketserver
import tempfile
import threading
import time
from pathlib import PurePosixPath

from network_monitor.lab.base import SocketService, TCPServer

LOG = logging.getLogger(__name__)


class FTPService:
    def __init__(self, settings):
        self.settings = settings
        self.root = settings.directory / "ftp"
        self.service = None
        self._sockets = set()
        self._lock = threading.Lock()
        self._stopping = threading.Event()

    @property
    def address(self):
        return self.service.address

    @property
    def healthy(self):
        return self.service is not None and self.service.healthy

    def track(self, sock):
        with self._lock:
            if self._stopping.is_set():
                sock.close()
                raise OSError("FTP detenido.")
            self._sockets.add(sock)
        return sock

    def release(self, sock):
        if sock is not None:
            with self._lock:
                self._sockets.discard(sock)
            sock.close()

    def path(self, argument):
        path = PurePosixPath(argument or ".")
        if path.is_absolute() or ".." in path.parts or "\\" in str(path):
            raise ValueError("Ruta inválida.")
        if any(part.startswith(".upload-") for part in path.parts):
            raise ValueError("Ruta reservada para transferencias en curso.")
        if any(ord(c) < 32 or ord(c) == 127 for c in str(path)):
            raise ValueError("Ruta inválida.")
        target = self.root
        for part in path.parts:
            target = target / part
            if target.is_symlink():
                raise ValueError("No se permiten enlaces simbólicos.")
        if not target.resolve().is_relative_to(self.root.resolve()):
            raise ValueError("Ruta fuera de la raíz.")
        return target

    def passive(self):
        settings = self.settings
        for port in range(settings.passive_start, settings.passive_end + 1):
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            try:
                if os.name != "nt":
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                sock.bind(("127.0.0.1", port))
                sock.listen(1)
                sock.settimeout(settings.timeout)
                return self.track(sock)
            except OSError:
                sock.close()
        raise OSError("No hay puerto pasivo disponible.")

    def start(self):
        if self.root.is_symlink():
            raise ValueError("La raíz FTP no puede ser un enlace simbólico.")
        self.root.mkdir(parents=True, exist_ok=True)
        self.root = self.root.resolve()
        owner, settings = self, self.settings

        class Handler(socketserver.StreamRequestHandler):
            def reply(self, text):
                self.wfile.write(text.encode("utf-8") + b"\r\n")

            def handle(self):
                self.request.settimeout(settings.timeout)
                passive = None
                user, authenticated, binary, failures = "", False, False, 0
                try:
                    self.reply("220 DNM laboratory FTP")
                    for _ in range(1000):
                        wire = self.rfile.readline(4098)
                        if not wire:
                            return
                        if len(wire) > 4096 or not wire.endswith(b"\r\n"):
                            self.reply("500 Invalid command line")
                            return
                        try:
                            verb, _, argument = wire[:-2].decode("utf-8").partition(" ")
                        except UnicodeDecodeError:
                            self.reply("501 Invalid UTF-8")
                            continue
                        verb = verb.upper()
                        if any(ord(c) < 32 or ord(c) == 127 for c in argument):
                            self.reply("501 Invalid argument")
                            continue
                        # Log the verb only: PASS and paths never enter the log.
                        LOG.debug("Comando FTP: %s", verb if verb.isalpha() else "invalid")
                        if verb == "QUIT":
                            self.reply("221 Bye")
                            return
                        if verb == "USER":
                            user, authenticated, binary = argument, False, False
                            owner.release(passive)
                            passive = None
                            self.reply("331 Password required")
                        elif verb == "PASS":
                            authenticated = hmac.compare_digest(
                                user.encode(), settings.ftp_user.encode()
                            ) and hmac.compare_digest(
                                argument.encode(), settings.ftp_password.encode()
                            )
                            self.reply("230 Logged in" if authenticated else "530 Login failed")
                            if not authenticated:
                                failures += 1
                                if failures >= 3:
                                    return
                        elif not authenticated:
                            self.reply("530 Login required")
                        elif verb == "TYPE":
                            binary = argument.upper() == "I"
                            self.reply("200 Binary mode" if binary else "504 Use TYPE I")
                        elif verb == "NOOP":
                            self.reply("200 OK")
                        elif verb == "PASV":
                            owner.release(passive)
                            passive = None
                            try:
                                passive = owner.passive()
                                port = passive.getsockname()[1]
                                self.reply(
                                    "227 Entering Passive Mode "
                                    f"(127,0,0,1,{port // 256},{port % 256})"
                                )
                            except OSError:
                                self.reply("425 No passive port available")
                        elif verb == "SIZE":
                            try:
                                path = owner.path(argument)
                                if not path.is_file():
                                    raise ValueError
                                self.reply(f"213 {path.stat().st_size}")
                            except (OSError, ValueError):
                                self.reply("550 File unavailable")
                        elif verb in {"LIST", "RETR", "STOR"}:
                            listener, passive = passive, None
                            try:
                                if listener is None:
                                    self.reply("425 Use PASV first")
                                elif not binary:
                                    self.reply("503 Use TYPE I first")
                                else:
                                    self.transfer(verb, argument, listener)
                            finally:
                                owner.release(listener)
                        else:
                            self.reply("502 Command not implemented")
                except (OSError, ValueError):
                    return
                finally:
                    owner.release(passive)

            def transfer(self, verb, argument, listener):
                try:
                    path = owner.path(argument)
                    if verb == "STOR":
                        if not argument or not path.parent.is_dir() or path.is_dir():
                            raise ValueError
                    elif not path.exists() or (verb == "RETR" and not path.is_file()):
                        raise ValueError
                    if verb == "RETR" and path.stat().st_size > settings.max_file_bytes:
                        self.reply("552 File too large")
                        return
                except (OSError, ValueError):
                    self.reply("550 Path unavailable")
                    return
                self.reply("150 Opening data connection")
                data, temporary = None, None
                deadline = time.monotonic() + settings.timeout

                def timeout(sock):
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise TimeoutError
                    sock.settimeout(remaining)

                try:
                    while not owner._stopping.is_set():
                        timeout(listener)
                        listener.settimeout(min(0.1, listener.gettimeout()))
                        try:
                            data, peer = listener.accept()
                            break
                        except TimeoutError:
                            if time.monotonic() >= deadline:
                                raise
                    else:
                        raise OSError("FTP detenido.")
                    owner.track(data)
                    if peer[0] != self.client_address[0]:
                        raise OSError("Data peer mismatch")
                    if verb == "STOR":
                        descriptor, name = tempfile.mkstemp(prefix=".upload-", dir=path.parent)
                        temporary = path.parent / name
                        count = 0
                        with os.fdopen(descriptor, "wb") as output:
                            while True:
                                timeout(data)
                                chunk = data.recv(65536)
                                if not chunk:
                                    break
                                count += len(chunk)
                                if count > settings.max_file_bytes:
                                    raise OverflowError
                                output.write(chunk)
                            output.flush()
                            os.fsync(output.fileno())
                        # Recheck before committing a complete upload.
                        if owner._stopping.is_set():
                            raise OSError("FTP detenido durante la carga.")
                        owner.path(argument)
                        os.replace(temporary, path)
                        temporary = None
                    elif verb == "RETR":
                        count = 0
                        with path.open("rb") as source:
                            while chunk := source.read(65536):
                                count += len(chunk)
                                if count > settings.max_file_bytes:
                                    raise OverflowError
                                timeout(data)
                                data.sendall(chunk)
                    else:
                        count = 0
                        entries = path.iterdir() if path.is_dir() else (path,)
                        for entry in entries:
                            if entry.name.startswith(".upload-") or entry.is_symlink():
                                continue
                            if any(ord(c) < 32 or ord(c) == 127 for c in entry.name):
                                continue
                            line = (
                                f"{'d' if entry.is_dir() else '-'}rw-r--r-- 1 lab lab "
                                f"{entry.stat().st_size} Jan 1 00:00 {entry.name}\r\n"
                            ).encode()
                            count += len(line)
                            if count > settings.max_file_bytes:
                                raise OverflowError
                            timeout(data)
                            data.sendall(line)
                    owner.release(data)
                    data = None
                    reply = "226 Transfer complete"
                    LOG.info("Transferencia %s completada (%s bytes).", verb, count)
                except OverflowError:
                    reply = "552 Transfer exceeds size limit"
                except (OSError, ValueError):
                    reply = "426 Transfer interrupted"
                finally:
                    owner.release(data)
                    if temporary is not None:
                        temporary.unlink(missing_ok=True)
                self.reply(reply)

        self._stopping.clear()
        self.service = SocketService(
            TCPServer(("127.0.0.1", settings.ftp_port), Handler, limit=settings.max_connections),
            "ftp",
        )
        self.service.start()
        return self

    def stop(self):
        self._stopping.set()
        with self._lock:
            sockets = tuple(self._sockets)
        for sock in sockets:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            self.release(sock)
        if self.service:
            self.service.stop()
            self.service = None
