"""Phase 2 foreground entry point; managed lab/start commands follow in phase 3."""

import argparse
import json
import logging
import signal
import threading

from network_monitor.lab.config import load_lab_settings
from network_monitor.lab.runtime import Laboratory


def main(argv=None):
    parser = argparse.ArgumentParser(description="Servicios locales Python del laboratorio.")
    parser.add_argument("--env-file", metavar="RUTA")
    parser.add_argument("--validate-only", action="store_true")
    args = parser.parse_args(argv)
    try:
        settings = load_lab_settings(args.env_file)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    if args.validate_only:
        print("Configuración del laboratorio válida; servicios sin iniciar.")
        return 0
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    # aiosmtpd logs protocol data at DEBUG and connection details at INFO.
    logging.getLogger("mail.log").setLevel(logging.WARNING)
    stopped = threading.Event()
    previous = {}
    try:
        for signum in (signal.SIGINT, signal.SIGTERM):
            previous[signum] = signal.signal(signum, lambda *_: stopped.set())
        with Laboratory(settings) as lab:
            print(json.dumps({"status": "listening", "services": lab.addresses}), flush=True)
            while not stopped.wait(0.2):
                if not lab.healthy:
                    raise RuntimeError("Un servicio del laboratorio dejó de funcionar.")
        return 0
    except (OSError, ValueError, RuntimeError):
        logging.error(
            "No se pudo mantener el laboratorio; revisa dependencias, puertos y permisos."
        )
        return 1
    finally:
        for signum, handler in previous.items():
            signal.signal(signum, handler)


if __name__ == "__main__":
    raise SystemExit(main())
