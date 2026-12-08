"""Administrative commands, with no dependency on Bash or third-party imports at startup."""

import heapq
import json
import re
import sys
import time
from collections import deque

from network_monitor.lab.config import load_lab_directory, load_lab_settings

SERVICES = ("dns", "snmp", "ftp", "smtp", "supervisor")


def add_lab_commands(commands):
    lab = commands.add_parser("lab", help="Administrar los servicios locales Python.")
    actions = lab.add_subparsers(dest="lab_action", required=True)
    for action in ("validate", "serve", "start", "stop", "status"):
        actions.add_parser(action)
    logs = actions.add_parser("logs", help="Consultar registros locales.")
    logs.add_argument("service", nargs="?", choices=SERVICES)
    logs.add_argument("--tail", type=int, default=50)
    logs.add_argument("--follow", "-f", action="store_true")
    mail = actions.add_parser("mail", help="Consultar correos recibidos.")
    mailbox = mail.add_subparsers(dest="mail_action", required=True)
    listing = mailbox.add_parser("list")
    listing.add_argument("--limit", type=int, default=100)
    show = mailbox.add_parser("show")
    show.add_argument("id")
    return lab


def print_json(value):
    print(json.dumps(value, ensure_ascii=False), flush=True)


def read_logs(directory, service, tail, follow):
    names = (service,) if service else SERVICES
    positions = {}

    def read(name, initial):
        path = directory / "logs" / f"{name}.log"
        try:
            with path.open(encoding="utf-8", errors="replace") as stream:
                stat = path.stat()
                identity = (stat.st_dev, stat.st_ino)
                previous = positions.get(name)
                if initial:
                    lines = deque(stream, maxlen=tail)
                else:
                    if previous and previous[0] == identity and stat.st_size >= previous[1]:
                        stream.seek(previous[1])
                    lines = stream.readlines()
                positions[name] = (identity, stream.tell())
                for line in lines:
                    print(f"[{name}] {line.rstrip()}", flush=True)
        except FileNotFoundError:
            pass

    for name in names:
        read(name, True)
    if follow:
        try:
            while True:
                time.sleep(0.2)
                for name in names:
                    read(name, False)
        except KeyboardInterrupt:
            return 130
    return 0


def mail_listing(directory, limit):
    def messages():
        root = directory / "mail"
        if not root.exists():
            return
        for folder in root.iterdir():
            if not re.fullmatch(r"[0-9a-f]{32}", folder.name) or folder.is_symlink():
                continue
            try:
                path = folder / "envelope.json"
                if path.is_symlink() or path.stat().st_size > 16384:
                    continue
                metadata = json.loads(path.read_text())
                if metadata.get("id") == folder.name:
                    yield metadata
            except (OSError, ValueError, AttributeError):
                continue

    return heapq.nlargest(limit, messages(), key=lambda row: row.get("received_at", ""))


def execute_lab(args):
    from network_monitor.lab.control import LabController

    try:
        if args.lab_action in {"validate", "serve", "start"}:
            settings = load_lab_settings(args.env_file)
            directory = settings.directory
        else:
            directory = load_lab_directory(args.env_file)
    except (OSError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    try:
        controller = LabController(directory)
        if args.lab_action == "validate":
            print("Configuración del laboratorio válida; servicios sin iniciar.")
            return 0
        if args.lab_action == "serve":
            from network_monitor.lab.supervisor import serve

            return serve(settings)
        if args.lab_action == "start":
            status, created = controller.start(settings)
            print_json({**status, "created": created})
        elif args.lab_action == "stop":
            print_json(controller.stop())
        elif args.lab_action == "status":
            status = controller.status()
            print_json(status)
            return int(status["status"] != "ready")
        elif args.lab_action == "logs":
            return read_logs(directory, args.service, args.tail, args.follow)
        elif args.lab_action == "mail":
            if args.mail_action == "list":
                print_json(mail_listing(directory, args.limit))
            else:
                folder = directory / "mail" / args.id
                path = folder / "message.eml"
                if folder.is_symlink() or path.is_symlink() or path.stat().st_size > 33554432:
                    raise RuntimeError("El mensaje no es un archivo EML válido del laboratorio.")
                print(path.read_text(encoding="utf-8", errors="replace"), end="")
        return 0
    except ImportError:
        print('Error: instala las dependencias con pip install ".[lab]".', file=sys.stderr)
        return 1
    except (OSError, RuntimeError) as exc:
        # RuntimeErrors here are our own messages; never render arbitrary server replies.
        message = (
            str(exc) if isinstance(exc, RuntimeError) else "No se pudo acceder a los datos locales."
        )
        print(f"Error: {message}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
