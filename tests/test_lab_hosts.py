"""Operator DNS hosts are validated once and published over both transports."""

import json
from dataclasses import replace

import dns.flags
import dns.message
import dns.query
import dns.rcode
import pytest

from network_monitor.lab.config import LabSettings, load_lab_settings
from network_monitor.lab.control import settings_payload
from network_monitor.lab.dns import DNSService, response
from network_monitor.lab.hosts import MAX_BYTES, MAX_HOSTS
from network_monitor.storage import DeviceRegistry


def configure(tmp_path, content):
    hosts = tmp_path / "equipos aula.txt"
    hosts.write_text(content, encoding="utf-8")
    env = tmp_path / ".env"
    env.write_text("DNM_LAB_DNS_HOSTS_FILE=equipos aula.txt\n")
    return env, hosts


def test_hosts_path_environment_priority_and_snapshot_serialization(tmp_path, monkeypatch):
    env, hosts = configure(
        tmp_path, "# Aula\nPC-01 10.100.1.21 # DHCP\nPC-01.MONITOR.TEST. fd00::21\n"
    )
    monkeypatch.chdir(tmp_path.parent)
    settings = load_lab_settings(env, environ={})
    assert settings.dns_hosts == (
        ("pc-01.monitor.test.", "10.100.1.21"),
        ("pc-01.monitor.test.", "fd00::21"),
    )
    assert LabSettings(**json.loads(json.dumps(settings_payload(settings)))) == settings
    hosts.unlink()
    assert LabSettings(**json.loads(json.dumps(settings_payload(settings)))) == settings
    assert load_lab_settings(env, environ={"DNM_LAB_DNS_HOSTS_FILE": ""}).dns_hosts == ()
    env.write_text("")
    assert load_lab_settings(env, environ={}).dns_hosts == ()
    assert not settings.directory.exists()


@pytest.mark.parametrize(
    "content,message",
    [
        ("pc-01", "dos campos"),
        ("pc-01 10.100.0.1 extra", "dos campos"),
        ("pc-01 invalid", "IPv4 o IPv6 inválida"),
        ("pc-01 10.100.0.1/24", "IPv4 o IPv6 inválida"),
        ("pc-01 fe80::1%eth0", "IPv4 o IPv6 inválida"),
        ("pc-01 other.example", "IPv4 o IPv6 inválida"),
        ("pc.other.test 10.100.0.1", "nombre inválido"),
        ("sub.pc.monitor.test 10.100.0.1", "nombre inválido"),
        ("monitor.test 10.100.0.1", "nombre inválido"),
        ("-pc 10.100.0.1", "nombre inválido"),
        ("pc_01 10.100.0.1", "nombre inválido"),
        ("pécé 10.100.0.1", "nombre inválido"),
        ("p" * 64 + " 10.100.0.1", "nombre inválido"),
        ("ROUTER.monitor.test. 10.100.0.1", "reservado"),
        ("mail 10.100.0.1", "reservado"),
        ("ftp 10.100.0.1", "reservado"),
        ("pc-01 10.100.0.1\nPC-01.monitor.test. 10.100.0.2", "línea 3: nombre duplicado"),
        ("pc-01 ::1\npc-01 ::2", "línea 3: nombre duplicado"),
    ],
)
def test_invalid_hosts_report_option_problem_and_line(tmp_path, content, message):
    env, _ = configure(tmp_path, "# comentario\n" + content)
    with pytest.raises(ValueError, match=message) as failure:
        load_lab_settings(env, environ={})
    assert "DNM_LAB_DNS_HOSTS_FILE, línea " in str(failure.value)


@pytest.mark.parametrize("value", ["missing.txt", ".", "bad\x00path"])
def test_invalid_hosts_file_path(tmp_path, value):
    env = tmp_path / ".env"
    env.write_text("")
    with pytest.raises(ValueError, match="DNM_LAB_DNS_HOSTS_FILE: no se puede leer"):
        load_lab_settings(env, environ={"DNM_LAB_DNS_HOSTS_FILE": value})


@pytest.mark.parametrize(
    "data,message",
    [(b"\xff", "UTF-8"), (b"#" * (MAX_BYTES + 1), "supera 65536 bytes")],
)
def test_hosts_file_encoding_and_size_limits(tmp_path, data, message):
    env, hosts = configure(tmp_path, "")
    hosts.write_bytes(data)
    with pytest.raises(ValueError, match=message):
        load_lab_settings(env, environ={})


def test_hosts_count_limit_and_supervisor_payload_budget(tmp_path):
    label = "p" * 60
    content = "".join(
        f"{label}{i:03d} ffff:ffff:ffff:ffff:ffff:ffff:ffff:{i:x}\n" for i in range(MAX_HOSTS)
    )
    env, hosts = configure(tmp_path, content)
    settings = load_lab_settings(env, environ={})
    assert len(settings.dns_hosts) == MAX_HOSTS
    assert len(json.dumps(settings_payload(settings)).encode()) < 16384
    hosts.write_text(content + "another 10.100.0.1\n")
    with pytest.raises(ValueError, match="como máximo 100 registros"):
        load_lab_settings(env, environ={})


@pytest.mark.parametrize("transport", [dns.query.udp, dns.query.tcp])
def test_published_hosts_answers_and_inventory_precedence(tmp_path, transport):
    env, _ = configure(tmp_path, "pc-01 10.100.1.21\npc-02 fd00::22\n")
    settings = replace(load_lab_settings(env, environ={}), dns_port=0)
    registry = DeviceRegistry(settings.database)
    registry.add_device("pc-01", "fd00::99", 1161)
    service = DNSService(settings).start()
    try:

        def query(name, kind="A"):
            return transport(
                dns.message.make_query(name, kind),
                *service.address[:1],
                port=service.address[1],
                timeout=2,
            )

        for name, kind, expected in (
            ("PC-01.MONITOR.TEST", "A", "10.100.1.21"),
            ("Pc-02.Monitor.Test", "AAAA", "fd00::22"),
            ("router.monitor.test", "A", "127.0.0.1"),
            ("router.monitor.test", "AAAA", "::1"),
            ("mail.monitor.test", "A", "127.0.0.1"),
            ("ftp.monitor.test", "A", "127.0.0.1"),
            ("monitor.test", "MX", "10 mail.monitor.test."),
        ):
            answer = query(name, kind)
            assert answer.answer[0][0].to_text() == expected
            assert answer.flags & dns.flags.AA
            assert not answer.flags & dns.flags.RA
        for name, kind in (
            ("pc-01.monitor.test", "AAAA"),
            ("pc-02.monitor.test", "A"),
            ("pc-01.monitor.test", "MX"),
        ):
            answer = query(name, kind)
            assert answer.rcode() == dns.rcode.NOERROR and not answer.answer
        assert query("missing.monitor.test").rcode() == dns.rcode.NXDOMAIN
        assert query("outside.example").rcode() == dns.rcode.REFUSED
        assert service.address[0] == "127.0.0.1"
    finally:
        service.stop()
        registry.close()


def test_published_hosts_work_even_if_inventory_is_unavailable(tmp_path):
    database = tmp_path / "broken.db"
    database.write_bytes(b"broken")
    for kind in ("A", "AAAA"):
        wire = dns.message.make_query("pc-01.monitor.test", kind).to_wire()
        answer = dns.message.from_wire(
            response(wire, database=str(database), hosts=(("pc-01.monitor.test.", "10.100.0.1"),))
        )
        assert answer.rcode() == dns.rcode.NOERROR
        assert bool(answer.answer) == (kind == "A")


def test_published_hostname_is_resolved_before_real_snmp_poll(tmp_path):
    pytest.importorskip("aiosmtpd")
    pytest.importorskip("psutil")
    from network_monitor.lab.runtime import Laboratory
    from network_monitor.monitoring.service import DeviceMonitor

    env, _ = configure(tmp_path, "pc-01 127.0.0.1\n")
    settings = replace(
        load_lab_settings(env, environ={}),
        dns_port=0,
        snmp_port=0,
        smtp_port=0,
        ftp_port=0,
        passive_start=0,
        passive_end=0,
    )
    registry = DeviceRegistry(":memory:")
    try:
        with Laboratory(settings) as lab:
            device = registry.add_device("pc-01", "pc-01.monitor.test", lab.addresses["snmp"][1])
            observation = DeviceMonitor(lab.clients).observe(device)
            assert observation.error is None
            assert observation.resolved_address == "127.0.0.1"
            assert observation.data["requested_host"] == "pc-01.monitor.test"
            assert registry.get_device(device["id"]) == device
    finally:
        registry.close()
