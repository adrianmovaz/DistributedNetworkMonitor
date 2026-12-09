"""Read-only SNMPv2c agent exposing actual host network interface metrics."""

import asyncio
import bisect
import logging
import platform
import time

import psutil
from pyasn1.codec.ber import decoder
from pyasn1.error import PyAsn1Error
from pysnmp.carrier.asyncio.dgram import udp
from pysnmp.entity import config
from pysnmp.entity.engine import SnmpEngine
from pysnmp.entity.rfc3413 import cmdrsp, context
from pysnmp.proto import rfc1902, rfc1905
from pysnmp.proto.api import v2c
from pysnmp.smi import error

from network_monitor.lab.base import AsyncService
from network_monitor.protocols.snmp import INTERFACE_ROOT, SYSTEM_OIDS, numeric_oid

LOG = logging.getLogger(__name__)


class ReadOnlyTransport(udp.UdpTransport):
    """Discard malformed/unsupported packets before scheduling engine callbacks."""

    def datagram_received(self, datagram, address):
        if not 2 <= len(datagram) <= 8192:
            return
        try:
            message, trailing = decoder.decode(datagram, asn1Spec=v2c.Message())
            if trailing or int(v2c.apiMessage.get_version(message)) != 1:
                return
            pdu = v2c.apiMessage.get_pdu(message)
            if pdu.tagSet not in (v2c.GetRequestPDU.tagSet, v2c.GetNextRequestPDU.tagSet):
                return
            if len(v2c.apiPDU.get_varbinds(pdu)) > 64:
                return
        except (PyAsn1Error, ValueError, TypeError, IndexError):
            return
        super().datagram_received(datagram, address)


class HostMetrics:
    """One snapshot per request; indices are never reused during this agent's lifetime."""

    def __init__(self, system_name="router.monitor.test", location=None):
        self.system_name = system_name
        self.location = (
            location if location is not None else "Laboratorio Python en el equipo anfitrión"
        )
        self.started = time.monotonic()
        self.indices = {}

    def snapshot(self):
        stats = psutil.net_if_stats()
        counters = psutil.net_io_counters(pernic=True)
        addresses = psutil.net_if_addrs()
        values = {}

        def put(oid, value):
            values[numeric_oid(oid)] = value

        system = {
            "description": rfc1902.OctetString(f"DNM Python laboratory: {platform.platform()}"),
            # zeroDotZero explicitly denotes an unidentified local implementation.
            "object_id": rfc1902.ObjectIdentifier("0.0"),
            "uptime_ticks": rfc1902.TimeTicks(int((time.monotonic() - self.started) * 100) % 2**32),
            "contact": rfc1902.OctetString("admin@monitor.test"),
            "name": rfc1902.OctetString(self.system_name.encode()),
            "location": rfc1902.OctetString(self.location.encode()),
            "interface_count": rfc1902.Integer32(len(stats)),
        }
        for key, value in system.items():
            put(SYSTEM_OIDS[key], value)
        for name in sorted(stats):
            if name not in self.indices:
                self.indices[name] = len(self.indices) + 1
            index = self.indices[name]
            interface = stats[name]

            def column(number, value):
                put(f"{INTERFACE_ROOT}.{number}.{index}", value)

            column(1, rfc1902.Integer32(index))
            column(2, rfc1902.OctetString(name))
            column(3, rfc1902.Integer32(1))  # other: no reliable portable ifType mapping.
            column(4, rfc1902.Integer32(max(0, interface.mtu)))
            column(5, rfc1902.Gauge32(min(max(0, interface.speed) * 1000000, 2**32 - 1)))
            for address in addresses.get(name, ()):
                if address.family == psutil.AF_LINK:
                    try:
                        column(
                            6,
                            rfc1902.OctetString(
                                bytes.fromhex(address.address.replace(":", "").replace("-", ""))
                            ),
                        )
                    except ValueError:
                        pass
                    break
            flags = getattr(interface, "flags", "")
            if flags:
                column(7, rfc1902.Integer32(1 if "up" in flags.split(",") else 2))
            column(8, rfc1902.Integer32(1 if interface.isup else 2))
            counter = counters.get(name)
            if counter:
                for number, metric in (
                    (10, "bytes_recv"),
                    (13, "dropin"),
                    (14, "errin"),
                    (16, "bytes_sent"),
                    (19, "dropout"),
                    (20, "errout"),
                ):
                    column(number, rfc1902.Counter32(getattr(counter, metric) % 2**32))
                for number, metric in ((6, "bytes_recv"), (10, "bytes_sent")):
                    put(
                        f"1.3.6.1.2.1.31.1.1.1.{number}.{index}",
                        rfc1902.Counter64(getattr(counter, metric) % 2**64),
                    )
        return values


class HostInstrumentation:
    def __init__(self, system_name="router.monitor.test", location=None):
        self.metrics = HostMetrics(system_name, location)

    def _read(self, bindings, context, *, next_oid):
        if len(bindings) > 64:
            raise error.TooBigError(idx=0)
        try:
            values = self.metrics.snapshot()
        except (OSError, psutil.Error):
            LOG.warning("No se pudieron consultar las métricas del equipo.")
            raise error.GenError(idx=0) from None
        keys = sorted(values)
        result = []
        for index, (oid, _) in enumerate(bindings):
            key = tuple(oid)
            if next_oid:
                position = bisect.bisect_right(keys, key)
                candidates = keys[position:]
            else:
                candidates = [key] if key in values else []
            found = False
            for candidate in candidates:
                binding = (rfc1902.ObjectName(candidate), values[candidate])
                access = context.get("acFun")
                if access and access("read", binding, **{**context, "idx": index}):
                    continue
                result.append(binding)
                found = True
                break
            if not found:
                result.append((oid, rfc1905.endOfMibView if next_oid else rfc1905.noSuchObject))
        return result

    def read_variables(self, *bindings, **context):
        return self._read(bindings, context, next_oid=False)

    def read_next_variables(self, *bindings, **context):
        return self._read(bindings, context, next_oid=True)


class SNMPService(AsyncService):
    def __init__(
        self, settings, *, host="127.0.0.1", system_name="router.monitor.test", location=None
    ):
        super().__init__("snmp")
        self.host = host
        self.system_name = system_name
        self.location = location
        self.settings = settings
        self.engine = None
        self.transport = None

    async def open(self):
        self.engine = SnmpEngine()
        protocol = ReadOnlyTransport(loop=self.loop)
        self.transport, _ = await self.loop.create_datagram_endpoint(
            lambda: protocol, local_addr=(self.host, self.settings.snmp_port)
        )
        self.address = self.transport.get_extra_info("sockname")
        config.add_transport(self.engine, udp.DOMAIN_NAME, protocol)
        config.add_v1_system(self.engine, "lab-community", self.settings.community)
        config.add_vacm_user(self.engine, 2, "lab-community", "noAuthNoPriv", (1, 3, 6, 1, 2, 1))
        snmp_context = context.SnmpContext(self.engine)
        snmp_context.unregister_context_name(b"")
        snmp_context.register_context_name(
            b"", HostInstrumentation(self.system_name, self.location)
        )
        self.responders = (
            cmdrsp.GetCommandResponder(self.engine, snmp_context),
            cmdrsp.NextCommandResponder(self.engine, snmp_context),
        )

    async def close(self):
        if self.engine:
            self.engine.close_dispatcher()
        if self.transport:
            self.transport.close()
        await asyncio.sleep(0)
