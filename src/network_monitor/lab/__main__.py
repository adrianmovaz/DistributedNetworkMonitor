"""Compatible foreground entry point backed by the managed supervisor."""

import argparse

from network_monitor.lab.config import load_lab_settings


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
    try:
        from network_monitor.lab.supervisor import serve

        return serve(settings)
    except ImportError:
        parser.exit(1, 'Error: instala las dependencias con pip install ".[lab]".\n')
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
