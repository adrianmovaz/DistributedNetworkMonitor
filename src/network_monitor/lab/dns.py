"""Small authoritative local zone, with genuine DNS UDP and TCP messages."""

import socketserver
import sqlite3
import struct
from contextlib import closing
from ipaddress import ip_address
from pathlib import Path

import dns.exception
import dns.flags
import dns.message
import dns.name
import dns.rcode
import dns.rdataclass
import dns.rdatatype
import dns.rrset

from network_monitor.device_dns import device_records
from network_monitor.lab.base import SocketService, TCPServer, UDPServer, read_exact

RECORDS = {
    ("router.monitor.test.", "A"): "127.0.0.1",
    ("router.monitor.test.", "AAAA"): "::1",
    ("mail.monitor.test.", "A"): "127.0.0.1",
    ("ftp.monitor.test.", "A"): "127.0.0.1",
    ("monitor.test.", "MX"): "10 mail.monitor.test.",
}


def response(wire, *, tcp=False, database=None, hosts=()):
    try:
        query = dns.message.from_wire(wire)
        if query.flags & dns.flags.QR:
            return None
        answer = dns.message.make_response(query)
        answer.flags &= ~dns.flags.RA
        if query.opcode() != 0:
            answer.set_rcode(dns.rcode.NOTIMP)
        elif len(query.question) != 1:
            answer.set_rcode(dns.rcode.FORMERR)
        else:
            question = query.question[0]
            name = question.name.canonicalize().to_text()
            kind = dns.rdatatype.to_text(question.rdtype)
            if not question.name.is_subdomain(dns.name.from_text("monitor.test.")):
                answer.set_rcode(dns.rcode.REFUSED)
            elif question.rdclass != dns.rdataclass.IN:
                answer.set_rcode(dns.rcode.REFUSED)
            else:
                answer.flags |= dns.flags.AA
                records = dict(RECORDS)
                published = {
                    (host, "A" if ip_address(address).version == 4 else "AAAA"): address
                    for host, address in hosts
                }
                records.update(published)
                if (
                    database
                    and (name, kind) not in RECORDS
                    and name not in {host for host, _ in published}
                ):
                    try:
                        with closing(
                            sqlite3.connect(
                                Path(database).resolve().as_uri() + "?mode=ro", uri=True, timeout=1
                            )
                        ) as connection:
                            connection.row_factory = sqlite3.Row
                            devices = connection.execute(
                                "SELECT id,name,host FROM devices"
                            ).fetchall()
                            records.update(device_records(devices)[0])
                    except sqlite3.Error:
                        # The HTTP registry may not exist yet during integrated startup.
                        if Path(database).exists():
                            answer.set_rcode(dns.rcode.SERVFAIL)
                            return answer.to_wire()
                value = records.get((name, kind))
                if value:
                    answer.answer.append(dns.rrset.from_text(name, 60, "IN", kind, value))
                elif name not in {record[0] for record in records}:
                    answer.set_rcode(dns.rcode.NXDOMAIN)
        return answer.to_wire(max_size=65535 if tcp else 512, prefer_truncation=True)
    except (dns.exception.DNSException, ValueError):
        return None


class DNSService:
    def __init__(self, settings):
        self.settings = settings
        self.services = []

    @property
    def address(self):
        return self.services[0].address

    @property
    def healthy(self):
        return len(self.services) == 2 and all(service.healthy for service in self.services)

    def start(self):
        settings = self.settings

        class TCPHandler(socketserver.StreamRequestHandler):
            def handle(self):
                self.request.settimeout(settings.timeout)
                try:
                    for _ in range(100):
                        size = struct.unpack("!H", read_exact(self.rfile, 2))[0]
                        if not 12 <= size <= 8192:
                            return
                        answer = response(
                            read_exact(self.rfile, size),
                            tcp=True,
                            database=settings.database,
                            hosts=settings.dns_hosts,
                        )
                        if answer:
                            self.wfile.write(struct.pack("!H", len(answer)) + answer)
                except (OSError, EOFError):
                    return

        class UDPHandler(socketserver.BaseRequestHandler):
            def handle(self):
                answer = response(
                    self.request[0], database=settings.database, hosts=settings.dns_hosts
                )
                if answer:
                    self.request[1].sendto(answer, self.client_address)

        try:
            tcp = SocketService(
                TCPServer(
                    ("127.0.0.1", settings.dns_port), TCPHandler, limit=settings.max_connections
                ),
                "dns-tcp",
            )
            self.services.append(tcp)
            udp = SocketService(
                UDPServer(tcp.address, UDPHandler, limit=settings.max_connections), "dns-udp"
            )
            self.services.append(udp)
            for service in self.services:
                service.start()
        except BaseException:
            self.stop()
            raise
        return self

    def stop(self):
        for service in reversed(self.services):
            service.stop()
        self.services.clear()
