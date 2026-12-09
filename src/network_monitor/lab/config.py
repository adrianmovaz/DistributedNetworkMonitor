"""Configuration of local listeners, separate from remote client settings."""

import math
import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import dotenv_values

from network_monitor.config import Settings, load_settings
from network_monitor.lab.hosts import load_hosts, normalize_hosts


@dataclass(frozen=True)
class LabSettings:
    directory: Path = Path("data/lab")
    database: str | None = None
    dns_hosts: tuple[tuple[str, str], ...] = ()
    dns_port: int = 1053
    snmp_port: int = 1161
    smtp_port: int = 1025
    ftp_port: int = 2121
    passive_start: int = 30000
    passive_end: int = 30009
    ftp_user: str = "lab"
    ftp_password: str = field(default="lab-only", repr=False)
    community: str = field(default="monitorlab", repr=False)
    max_connections: int = 32
    timeout: float = 10
    max_file_bytes: int = 67108864
    max_message_bytes: int = 1048576

    def __post_init__(self):
        object.__setattr__(self, "directory", Path(self.directory).expanduser().resolve())
        object.__setattr__(self, "dns_hosts", normalize_hosts(enumerate(self.dns_hosts, 1)))
        for name in ("dns_port", "snmp_port", "smtp_port", "ftp_port"):
            value = getattr(self, name)
            if type(value) is not int or not 0 <= value <= 65535:
                raise ValueError(f"{name}: puerto inválido.")
        if not 0 <= self.passive_start <= self.passive_end <= 65535:
            raise ValueError("Rango pasivo FTP inválido.")
        if (self.passive_start == 0) != (self.passive_end == 0):
            raise ValueError("El rango pasivo efímero debe ser 0–0.")
        tcp = [port for port in (self.dns_port, self.smtp_port, self.ftp_port) if port]
        if len(tcp) != len(set(tcp)) or (self.dns_port and self.dns_port == self.snmp_port):
            raise ValueError("Hay puertos de escucha en conflicto.")
        if self.passive_start and any(self.passive_start <= p <= self.passive_end for p in tcp):
            raise ValueError("El rango pasivo colisiona con un servicio TCP.")
        if not math.isfinite(self.timeout) or not 0 < self.timeout <= 60:
            raise ValueError("El timeout debe ser positivo y como máximo 60 segundos.")
        for name in ("max_connections", "max_file_bytes", "max_message_bytes"):
            if type(getattr(self, name)) is not int or getattr(self, name) <= 0:
                raise ValueError(f"{name} debe ser un entero positivo.")
        if not self.ftp_user.strip() or not self.community.strip():
            raise ValueError("Usuario FTP y comunidad SNMP son obligatorios.")
        for value in (self.ftp_user, self.ftp_password, self.community):
            if len(value.encode()) > 255 or any(ord(c) < 32 or ord(c) == 127 for c in value):
                raise ValueError("Credenciales inválidas.")


def lab_environment(env_file=None, *, environ=None):
    path = Path(env_file).expanduser().resolve() if env_file else Path.cwd() / ".env"
    if env_file is not None and not path.is_file():
        raise ValueError("No existe el archivo de configuración seleccionado.")
    base = path.parent if path.is_file() else Path.cwd()
    values = dotenv_values(path, interpolate=False) if path.is_file() else {}
    values.update(os.environ if environ is None else environ)
    return base, values


def load_lab_directory(env_file=None, *, environ=None):
    # stop/status must remain usable after changing client hosts or ports.
    base, values = lab_environment(env_file, environ=environ)
    value = values.get("DNM_LAB_DIRECTORY", "data/lab")
    if not value or not value.strip() or "\x00" in value:
        raise ValueError("DNM_LAB_DIRECTORY debe ser una ruta válida.")
    return (base / Path(value).expanduser()).resolve()


def load_lab_settings(env_file=None, *, environ=None):
    """Read without opening listeners or creating directories (including validate-only)."""
    settings = load_settings(env_file, environ=environ)
    base, values = lab_environment(env_file, environ=environ)
    hosts = load_hosts(base, values.get("DNM_LAB_DNS_HOSTS_FILE"))
    for target in (settings.dns, settings.snmp, settings.ftp):
        if target.host != "127.0.0.1":
            raise ValueError("El laboratorio requiere destinos 127.0.0.1; usa start --no-lab.")
    try:
        lab = LabSettings(
            directory=load_lab_directory(env_file, environ=environ),
            database=settings.database if settings.database != ":memory:" else None,
            dns_hosts=hosts,
            dns_port=settings.dns.port,
            snmp_port=settings.snmp.port,
            smtp_port=(
                settings.smtp.port
                if settings.smtp.host == "127.0.0.1"
                else int(values.get("DNM_LAB_SMTP_PORT", 1025))
            ),
            ftp_port=settings.ftp.port,
            ftp_user=settings.ftp.user,
            ftp_password=settings.ftp.password,
            community=settings.snmp.community,
            passive_start=int(values.get("DNM_LAB_FTP_PASSIVE_START", 30000)),
            passive_end=int(values.get("DNM_LAB_FTP_PASSIVE_END", 30009)),
        )
    except (ValueError, TypeError) as exc:
        raise ValueError("Configuración del laboratorio inválida: revisa puertos y rutas.") from exc
    tcp = (lab.dns_port, lab.smtp_port, lab.ftp_port)
    if settings.port and (
        settings.port in tcp or lab.passive_start <= settings.port <= lab.passive_end
    ):
        raise ValueError("El puerto HTTP colisiona con el laboratorio.")
    return lab


def client_settings(lab, addresses):
    """Actual bound endpoints, including ephemeral ports for isolated integration tests."""
    from network_monitor.config import DNSSettings, FTPSettings, SMTPSettings, SNMPSettings

    return Settings(
        dns=DNSSettings(port=addresses["dns"][1]),
        snmp=SNMPSettings(port=addresses["snmp"][1], community=lab.community),
        smtp=SMTPSettings(port=addresses["smtp"][1]),
        ftp=FTPSettings(port=addresses["ftp"][1], user=lab.ftp_user, password=lab.ftp_password),
    )
