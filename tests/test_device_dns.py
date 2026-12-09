"""Inventory-backed DNS uses real wire queries and sees committed registry changes."""

import sqlite3
import time

import dns.message
import dns.query
import dns.rcode
import pytest

from network_monitor.config import DNSSettings
from network_monitor.device_dns import device_records
from network_monitor.lab.config import LabSettings, load_lab_settings
from network_monitor.lab.dns import DNSService, response
from network_monitor.protocols.dns import DNSClient
from network_monitor.storage import DeviceRegistry
from network_monitor.web.dns_jobs import DNSJobs


def test_aliases_normalize_names_and_keep_collisions_and_reserved_names_separate():
    devices = [
        dict(id="1", name="Láptop Cris", host="192.168.0.101"),
        dict(id="2", name="laptop-cris", host="2001:db8::1"),
        dict(id="3", name="router", host="192.168.0.102"),
        dict(id="4", name="domain-device", host="existing.example.com"),
        dict(id="5", name="x" * 100, host="192.168.0.103"),
        dict(id="6", name="laptop-other.monitor.test", host="192.168.0.104"),
    ]
    records, aliases = device_records(devices)
    assert len(records) == len(aliases) == 5
    assert len(set(aliases.values())) == 5
    assert "router.monitor.test." not in {name for name, _ in records}
    assert aliases["6"] == "laptop-other.monitor.test"
    assert records[(aliases["2"] + ".", "AAAA")] == "2001:db8::1"
    assert all(len(name.split(".")[0]) <= 63 for name in aliases.values())
    assert device_records(reversed(devices)) == (records, aliases)


@pytest.mark.parametrize("transport", [dns.query.udp, dns.query.tcp])
def test_dns_tracks_registration_updates_deletion_and_record_types(tmp_path, transport):
    database = tmp_path / "inventory with spaces.db"
    registry = DeviceRegistry(str(database))
    service = DNSService(LabSettings(database=str(database), dns_port=0)).start()
    try:
        host, port = service.address

        def query(name, kind="A"):
            return transport(dns.message.make_query(name, kind), host, port=port, timeout=3)

        assert query("laptop-cris.monitor.test").rcode() == dns.rcode.NXDOMAIN
        device = registry.add_device("laptop-cris", "192.168.0.101", 161)
        registry.add_device("ipv6", "2001:db8::1", 161)
        assert query("LAPTOP-CRIS.monitor.test").answer[0][0].to_text() == "192.168.0.101"
        assert query("ipv6.monitor.test", "AAAA").answer[0][0].to_text() == "2001:db8::1"
        for kind in ("AAAA", "MX"):
            answer = query("laptop-cris.monitor.test", kind)
            assert answer.rcode() == dns.rcode.NOERROR and not answer.answer
        rows, _ = registry.administration.page("devices", q="laptop-cris")
        assert rows[0]["dns_name"] == "laptop-cris.monitor.test"
        with sqlite3.connect(database) as connection:
            connection.execute(
                "UPDATE devices SET host=? WHERE id=?", ("192.168.0.105", device["id"])
            )
        assert query("laptop-cris.monitor.test").answer[0][0].to_text() == "192.168.0.105"
        with sqlite3.connect(database) as connection:
            connection.execute("DELETE FROM devices WHERE id=?", (device["id"],))
        assert query("laptop-cris.monitor.test").rcode() == dns.rcode.NXDOMAIN
        assert query("router.monitor.test").answer[0][0].to_text() == "127.0.0.1"
        assert query("example.com").rcode() == dns.rcode.REFUSED
    finally:
        service.stop()
        registry.close()


def test_short_name_dns_job_uses_real_inventory_dns(tmp_path):
    registry = DeviceRegistry(str(tmp_path / "devices.db"))
    registry.add_device("laptop-cris", "192.168.0.101", 161)
    service = DNSService(LabSettings(database=str(tmp_path / "devices.db"), dns_port=0)).start()
    jobs = DNSJobs(DNSClient(DNSSettings(port=service.address[1])))
    try:
        job = jobs.submit("laptop-cris", "A")
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            result = jobs.get(job["id"])
            if result["status"] in {"completed", "failed"}:
                break
            time.sleep(0.01)
        assert result["name"] == "laptop-cris.monitor.test."
        assert result["status"] == "completed"
        assert result["result"]["values"] == ("192.168.0.101",)
        assert result["result"]["source"] == "dns"
    finally:
        jobs.shutdown()
        service.stop()
        registry.close()


def test_lab_loads_configured_registry_path(tmp_path):
    env = tmp_path / ".env"
    env.write_text("DNM_DATABASE=inventory.db\n")
    settings = load_lab_settings(env, environ={})
    assert settings.database == str(tmp_path / "inventory.db")


def test_unavailable_inventory_returns_dns_error_without_creating_or_mutating_it(tmp_path):
    database = tmp_path / "inventory.db"
    query = dns.message.make_query("laptop-cris.monitor.test", "A").to_wire()
    answer = dns.message.from_wire(response(query, database=str(database)))
    assert answer.rcode() == dns.rcode.NXDOMAIN
    assert not database.exists()
    database.write_bytes(b"invalid database")
    answer = dns.message.from_wire(response(query, database=str(database)))
    assert answer.rcode() == dns.rcode.SERVFAIL
    assert database.read_bytes() == b"invalid database"
    query = dns.message.make_query("router.monitor.test", "A").to_wire()
    answer = dns.message.from_wire(response(query, database=str(database)))
    assert answer.answer[0][0].to_text() == "127.0.0.1"
