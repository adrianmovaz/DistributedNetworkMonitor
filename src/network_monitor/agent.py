"""Agente SNMP autónomo con registro periódico en el servidor central."""

import argparse
import http.client
import ipaddress
import json
import logging
import re
import signal
import socket
import threading
import uuid
from dataclasses import dataclass
from urllib.parse import urlsplit

LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class AgentSettings:
    snmp_port: int = 1161
    community: str = "monitorlab"


class RegistrationError(Exception):
    pass


def parse_server(value):
    if not value or value != value.strip():
        raise ValueError("Indica la IP del servidor y, opcionalmente, su puerto.")
    parsed = urlsplit(value if value.startswith("http://") else "http://" + value)
    try:
        host, port = parsed.hostname, parsed.port
        ipaddress.ip_address(host)
    except (ValueError, TypeError) as exc:
        raise ValueError("Servidor inválido; usa IP[:PUERTO].") from exc
    if (
        parsed.scheme != "http"
        or parsed.path not in ("", "/")
        or parsed.query
        or parsed.fragment
        or parsed.username is not None
        or parsed.password is not None
        or parsed.netloc.endswith(":")
    ):
        raise ValueError("Servidor inválido; usa IP[:PUERTO].")
    port = 8080 if port is None else port
    if not 1 <= port <= 65535:
        raise ValueError("El puerto del servidor debe estar entre 1 y 65535.")
    return host, port


def default_name():
    hostname = re.sub(r"[^a-z0-9-]+", "-", socket.gethostname().lower()).strip("-")
    return f"nodo-{hostname[:220] or 'equipo'}-{uuid.getnode() & 0xFFFF:04x}"


def local_address(server_host, server_port):
    family = socket.AF_INET6 if ipaddress.ip_address(server_host).version == 6 else socket.AF_INET
    with socket.socket(family, socket.SOCK_DGRAM) as connection:
        connection.connect((server_host, server_port))
        return connection.getsockname()[0]


def register(server_host, server_port, name, host, snmp_port, *, timeout=3):
    connection = http.client.HTTPConnection(server_host, server_port, timeout=timeout)
    try:
        connection.request(
            "POST",
            "/nodes",
            json.dumps(dict(name=name, host=host, snmp_port=snmp_port)),
            {"Content-Type": "application/json", "Connection": "close"},
        )
        reply = connection.getresponse()
        raw = reply.read()
        try:
            data = json.loads(raw)
        except (ValueError, UnicodeError) as exc:
            raise RegistrationError("El servidor devolvió una respuesta inválida.") from exc
        if reply.status not in (200, 201):
            message = data.get("error") if isinstance(data, dict) else None
            raise RegistrationError(message or f"Error HTTP {reply.status} al registrar el nodo.")
        if not isinstance(data, dict):
            raise RegistrationError("El servidor devolvió una respuesta inválida.")
        return data
    finally:
        connection.close()


class Registrar(threading.Thread):
    def __init__(self, server_host, server_port, name, snmp_port, *, refresh=60, stopping=None):
        super().__init__(name="nodo-registro", daemon=True)
        self.server_host, self.server_port = server_host, server_port
        self.node_name, self.snmp_port = name, snmp_port
        self.refresh = refresh
        self.stopping = stopping if stopping is not None else threading.Event()
        self.registered = threading.Event()

    def run(self):
        previous = None
        backoff = 2
        while not self.stopping.is_set():
            try:
                host = local_address(self.server_host, self.server_port)
                result = register(
                    self.server_host, self.server_port, self.node_name, host, self.snmp_port
                )
            except (OSError, http.client.HTTPException, RegistrationError) as exc:
                LOG.warning("No se pudo registrar el nodo: %s. Reintento en %s s.", exc, backoff)
                self.stopping.wait(backoff)
                backoff = min(30, backoff * 2)
                continue
            if host != previous:
                LOG.info(
                    "Registrado en %s:%s como %s → %s:%s/udp (%s)",
                    self.server_host,
                    self.server_port,
                    self.node_name,
                    host,
                    self.snmp_port,
                    "nuevo" if result.get("created") else "actualizado",
                )
                previous = host
            self.registered.set()
            backoff = 2
            self.stopping.wait(self.refresh)

    def stop(self):
        self.stopping.set()
        if self.ident is not None:
            self.join(timeout=5)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server", help="IP[:PUERTO] del servidor central (8080)")
    parser.add_argument("--name", default=default_name(), help="Nombre estable del nodo")
    parser.add_argument("--bind", default="0.0.0.0", help="IPv4 de escucha (todas las interfaces)")
    parser.add_argument("--port", type=int, default=1161, help="Puerto SNMP UDP (1161)")
    parser.add_argument("--community", default="monitorlab", help="Comunidad SNMP (monitorlab)")
    parser.add_argument(
        "--refresh", type=int, default=60, help="Registro periódico en segundos (5–3600)"
    )
    args = parser.parse_args(argv)
    try:
        args.server = parse_server(args.server) if args.server is not None else None
        ipaddress.IPv4Address(args.bind)
        if not 1 <= args.port <= 65535:
            raise ValueError("El puerto SNMP debe estar entre 1 y 65535.")
        if not 5 <= args.refresh <= 3600:
            raise ValueError("El intervalo debe estar entre 5 y 3600 segundos.")
        for label, value in (("Nombre", args.name), ("Comunidad", args.community)):
            if not value.strip() or len(value) > 255 or any(not c.isprintable() for c in value):
                raise ValueError(f"{label} debe tener entre 1 y 255 caracteres imprimibles.")
        args.name = args.name.strip()
    except ValueError as exc:
        parser.error(str(exc))
    return args


def local_ipv4():
    import psutil

    return sorted(
        {
            item.address
            for items in psutil.net_if_addrs().values()
            for item in items
            if item.family == socket.AF_INET and not ipaddress.ip_address(item.address).is_loopback
        }
    )


def main(argv=None):
    args = parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    from network_monitor.lab.snmp import SNMPService

    stopping = threading.Event()
    service = SNMPService(
        AgentSettings(args.port, args.community),
        host=args.bind,
        system_name=args.name,
        location=f"Nodo {args.name}",
    )
    registrar = None
    previous_handlers = {}
    try:
        for sig in (signal.SIGINT, signal.SIGTERM):
            previous_handlers[sig] = signal.signal(sig, lambda *_: stopping.set())
        try:
            service.start()
        except (OSError, RuntimeError, TimeoutError) as exc:
            LOG.error(
                "No se pudo iniciar SNMP en %s:%s/udp (puerto ocupado o inaccesible): %s",
                args.bind,
                args.port,
                exc,
            )
            return 1
        LOG.info(
            "Agente SNMP en %s:%s/udp · comunidad %s · sysName %s",
            args.bind,
            args.port,
            args.community,
            args.name,
        )
        if args.server:
            registrar = Registrar(
                *args.server, args.name, args.port, refresh=args.refresh, stopping=stopping
            )
            registrar.start()
        else:
            LOG.info("IPv4 para registro manual: %s", ", ".join(local_ipv4()) or "ninguna")
        while not stopping.wait(0.5):
            if not service.healthy:
                LOG.error("El servicio SNMP dejó de responder: %s", service.error)
                return 1
        return 0
    finally:
        stopping.set()
        if registrar:
            registrar.stop()
        service.stop()
        for sig, handler in previous_handlers.items():
            signal.signal(sig, handler)


if __name__ == "__main__":
    raise SystemExit(main())
