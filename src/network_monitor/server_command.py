"""HTTP execution shared by the standalone server and integrated Python startup."""

import logging
import signal
import threading
from contextlib import contextmanager

from network_monitor.runtime import create_server


@contextmanager
def stop_signals(stopped):
    previous = {}
    try:
        for signum in (signal.SIGINT, signal.SIGTERM):
            previous[signum] = signal.signal(signum, lambda *_: stopped.set())
        yield
    finally:
        for signum, handler in previous.items():
            signal.signal(signum, handler)


def serve_http(settings, *, stopped=None, health=None):
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    stopped = stopped or threading.Event()
    failed = threading.Event()
    previous = {}
    watcher = None
    with create_server(settings) as server:

        def stop(*_):
            stopped.set()
            server.stop()

        def watch():
            while not stopped.wait(0.5):
                try:
                    if not health():
                        raise RuntimeError
                except (OSError, RuntimeError):
                    failed.set()
                    stop()
                    return

        try:
            for signum in (signal.SIGINT, signal.SIGTERM):
                previous[signum] = signal.signal(signum, stop)
            if health:
                watcher = threading.Thread(target=watch, name="lab-http-watch")
                watcher.start()
            logging.info("HTTP listening on %s:%s (%s)", *server.address, settings.mode)
            if not stopped.is_set():
                server.serve_forever()
        finally:
            stopped.set()
            if watcher:
                watcher.join(timeout=5)
            for signum, handler in previous.items():
                signal.signal(signum, handler)
    if failed.is_set():
        raise RuntimeError("El laboratorio dejó de estar disponible; HTTP fue detenido.")
