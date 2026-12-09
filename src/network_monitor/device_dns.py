"""DNS aliases derived from a snapshot of the device inventory."""

import hashlib
import re
import unicodedata
from collections import Counter
from ipaddress import ip_address

ZONE = "monitor.test"
RESERVED = {"router", "mail", "ftp"}


def device_records(devices):
    candidates = []
    for device in devices:
        try:
            address = ip_address(device["host"])
        except ValueError:
            continue  # Do not invent an address for a device registered by domain.
        name = device["name"].lower().removesuffix("." + ZONE)
        name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
        label = re.sub(r"[^a-z0-9-]+", "-", name).strip("-")[:63].rstrip("-") or "device"
        candidates.append((device["id"], label, address))
    counts = Counter(label for _, label, _ in candidates)
    records, aliases = {}, {}
    # Reserve natural labels so a generated suffix cannot shadow another device.
    used = set(counts) | RESERVED
    for device_id, label, address in sorted(candidates):
        if counts[label] > 1 or label in RESERVED:
            digest = hashlib.sha256(device_id.encode()).hexdigest()
            size = 8
            candidate = label[:54].rstrip("-") + "-" + digest[:size]
            while candidate in used:
                size += 1
                candidate = label[: 62 - size].rstrip("-") + "-" + digest[:size]
            label = candidate
            used.add(label)
        name = f"{label}.{ZONE}"
        aliases[device_id] = name
        records[(name + ".", "A" if address.version == 4 else "AAAA")] = str(address)
    return records, aliases
