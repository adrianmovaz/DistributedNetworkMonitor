"""Validate, provision, probe and serve, cleaning only the laboratory we created."""

import sys
import threading

from network_monitor.doctor_command import execute_doctor
from network_monitor.lab.config import load_lab_settings
from network_monitor.lab.control import LabController
from network_monitor.server_command import serve_http, stop_signals


def execute_start(settings, args):
    stopped = threading.Event()
    controller, owned, instance = None, False, None
    try:
        # Validate lab-specific configuration before any side effect, except with --no-lab.
        lab = None if args.no_lab else load_lab_settings(args.env_file)
    except (OSError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    with stop_signals(stopped):
        code = 1
        try:
            if lab:
                controller = LabController(lab.directory)
                status, owned = controller.start(lab, stopped=stopped)
                instance = status["instance"]
            code = execute_doctor(
                settings,
                wait=args.wait,
                dns_name=args.dns_name,
                mx_name=args.mx_name,
                stopped=stopped,
            )
            if stopped.is_set() and not code:
                code = 130

            def health():
                current = controller.status()
                return current.get("instance") == instance and current["status"] == "ready"

            if not code:
                serve_http(settings, stopped=stopped, health=health if controller else None)
        except (OSError, RuntimeError) as exc:
            message = str(exc) if isinstance(exc, RuntimeError) else "No se pudo iniciar HTTP."
            print(f"Error: {message}", file=sys.stderr)
            code = 1
        finally:
            if controller and owned:
                try:
                    controller.stop(expected_instance=instance)
                except (OSError, RuntimeError):
                    print(
                        "Error: no se pudo completar el cierre del laboratorio propio.",
                        file=sys.stderr,
                    )
                    code = 1
        return code
