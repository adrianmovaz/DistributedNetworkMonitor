"""Bounded listener adapters with explicit ownership and cleanup."""

import asyncio
import logging
import os
import socket
import socketserver
import threading
from concurrent.futures import Future

LOG = logging.getLogger(__name__)


class BoundedServer(socketserver.ThreadingMixIn):
    """Reject excess work before creating threads; close clients before joining."""

    daemon_threads = False
    allow_reuse_address = False

    def __init__(self, address, handler, *, limit):
        self._slots = threading.BoundedSemaphore(limit)
        self._clients = set()
        self._lock = threading.Lock()
        super().__init__(address, handler)

    def process_request(self, request, client_address):
        if not self._slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        with self._lock:
            self._clients.add(request)
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._release(request)
            raise

    def _release(self, request):
        with self._lock:
            self._clients.discard(request)
        self._slots.release()

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._release(request)

    def close_clients(self):
        with self._lock:
            clients = tuple(self._clients)
        for client in clients:
            if isinstance(client, socket.socket):
                try:
                    client.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass

    def handle_error(self, request, client_address):
        # Do not log untrusted requests or credentials through exception reprs.
        LOG.warning("Solicitud de laboratorio rechazada por un error de procesamiento.")


class TCPServer(BoundedServer, socketserver.TCPServer):
    # Allow restarting after accepted connections enter TIME_WAIT on POSIX.
    allow_reuse_address = os.name != "nt"


class UDPServer(BoundedServer, socketserver.UDPServer):
    max_packet_size = 8192


class SocketService:
    def __init__(self, server, name):
        self.server = server
        self.thread = threading.Thread(
            target=server.serve_forever, kwargs={"poll_interval": 0.05}, name=f"lab-{name}"
        )

    @property
    def address(self):
        return self.server.server_address

    @property
    def healthy(self):
        return self.thread.is_alive()

    def start(self):
        self.thread.start()
        return self

    def stop(self):
        if self.thread.ident is not None:
            self.server.shutdown()
        self.server.close_clients()
        self.server.server_close()
        if self.thread.ident is not None:
            self.thread.join(timeout=5)
            if self.thread.is_alive():
                raise RuntimeError("No terminó el servicio del laboratorio.")


class AsyncService:
    """Keep third-party event loops outside HTTP and synchronously report bind errors."""

    def __init__(self, name):
        self.name = name
        self.loop = None
        self.error = None
        self._ready = Future()
        self._thread = threading.Thread(target=self._run, name=f"lab-{name}")

    @property
    def healthy(self):
        return self._thread.is_alive() and self.error is None

    def _run(self):
        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)
        self.loop.set_exception_handler(self._failed)
        try:
            self.loop.run_until_complete(self.open())
            self._ready.set_result(None)
            self.loop.run_forever()
        except BaseException as exc:
            self.error = exc
            if not self._ready.done():
                self._ready.set_exception(exc)
        finally:
            try:
                self.loop.run_until_complete(self.close())
                tasks = asyncio.all_tasks(self.loop)
                for task in tasks:
                    task.cancel()
                if tasks:
                    self.loop.run_until_complete(asyncio.gather(*tasks, return_exceptions=True))
                self.loop.run_until_complete(self.loop.shutdown_asyncgens())
            finally:
                self.loop.close()

    def _failed(self, loop, context):
        self.error = context.get("exception") or RuntimeError("Falló el servicio asíncrono.")
        loop.stop()

    def start(self):
        self._thread.start()
        try:
            self._ready.result(timeout=15)
        except BaseException:
            if self._ready.done():
                self._thread.join(timeout=15)
            else:
                self.stop()
            raise
        return self

    def stop(self):
        if self.loop is not None and self.loop.is_running():
            self.loop.call_soon_threadsafe(self.loop.stop)
        if self._thread.ident is not None:
            self._thread.join(timeout=15)
            if self._thread.is_alive():
                raise RuntimeError(f"No terminó el servicio {self.name}.")


def read_exact(stream, count):
    result = bytearray()
    while len(result) < count:
        chunk = stream.read(count - len(result))
        if not chunk:
            raise EOFError
        result.extend(chunk)
    return bytes(result)
