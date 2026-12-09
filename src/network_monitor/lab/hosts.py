"""Validated snapshot of operator-managed laboratory DNS hosts."""

import re
from ipaddress import ip_address
from pathlib import Path

from network_monitor.device_dns import RESERVED, ZONE

MAX_HOSTS = 100
MAX_BYTES = 65536


def normalize_hosts(entries):
    records = {}
    for line, fields in entries:
        prefix = f"DNM_LAB_DNS_HOSTS_FILE, línea {line}: "
        if len(fields) != 2:
            raise ValueError(prefix + "se esperan dos campos: nombre ip.")
        name, value = fields
        name = name.lower().removesuffix(".").removesuffix("." + ZONE)
        if not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", name):
            raise ValueError(
                prefix + "nombre inválido; usa una etiqueta DNS o nombre en monitor.test."
            )
        if name in RESERVED:
            raise ValueError(prefix + f"el nombre {name} está reservado para el laboratorio.")
        try:
            if "%" in value:
                raise ValueError
            address = ip_address(value)
        except ValueError:
            raise ValueError(
                prefix + "dirección IPv4 o IPv6 inválida (sin ámbito ni prefijo)."
            ) from None
        key = (f"{name}.{ZONE}.", address.version)
        if key in records:
            raise ValueError(prefix + "nombre duplicado para la misma familia de IP.")
        records[key] = str(address)
        if len(records) > MAX_HOSTS:
            raise ValueError(prefix + f"se permiten como máximo {MAX_HOSTS} registros.")
    return tuple((name, address) for (name, _), address in sorted(records.items()))


def load_hosts(base, value):
    if value is None or not value.strip():
        return ()
    try:
        path = base / Path(value).expanduser()
        if not path.is_file():
            raise OSError
        with path.open("rb") as stream:
            data = stream.read(MAX_BYTES + 1)
    except (OSError, ValueError):
        raise ValueError("DNM_LAB_DNS_HOSTS_FILE: no se puede leer el archivo indicado.") from None
    if len(data) > MAX_BYTES:
        raise ValueError(f"DNM_LAB_DNS_HOSTS_FILE: el archivo supera {MAX_BYTES} bytes.")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise ValueError("DNM_LAB_DNS_HOSTS_FILE: el archivo debe usar UTF-8.") from None
    entries = (
        (line, content.split("#", 1)[0].split())
        for line, content in enumerate(text.splitlines(), 1)
        if content.split("#", 1)[0].strip()
    )
    return normalize_hosts(entries)
