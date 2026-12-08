"""PDF scenarios against the actual supervised services, plus restart and limits."""

import hashlib
import http.client
import json
import re
import smtplib
import socket
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import asdict, replace
from email import policy
from email.parser import BytesParser
from pathlib import Path
from uuid import uuid4

import dns.message
import dns.query
import pytest

pytest.importorskip("aiosmtpd")
psutil = pytest.importorskip("psutil")

from network_monitor.config import MonitoringSettings, ReportSettings  # noqa: E402
from network_monitor.demo_command import SNMPRelay, running_server  # noqa: E402
from network_monitor.lab.config import LabSettings, client_settings  # noqa: E402
from network_monitor.lab.control import LabController  # noqa: E402
from network_monitor.protocols.dns import DNSClient, DNSQueryError  # noqa: E402
from network_monitor.protocols.ftp import FTPClient, FTPCommandError  # noqa: E402
from network_monitor.protocols.smtp import SMTPClient, SMTPDeliveryError  # noqa: E402

from .helpers import call, load, monitor_many, wait_for  # noqa: E402

pytestmark = pytest.mark.acceptance


@pytest.fixture(params=["threaded", "select"])
def mode(request, evidence):
    evidence[0].update(mode=request.param, backend="python")
    return request.param


def released(endpoints):
    result = {}
    for name in ("dns", "smtp", "ftp"):
        try:
            with socket.create_connection(tuple(endpoints[name]), timeout=0.5):
                raise AssertionError(f"La escucha {name} sigue abierta.")
        except OSError:
            result[name + "_tcp"] = "closed"
    for name in ("dns", "snmp"):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as connection:
            connection.bind(tuple(endpoints[name]))
        result[name + "_udp"] = "released"
    return result


@pytest.fixture
def services(tmp_path, evidence, monkeypatch):
    data, save = evidence
    monkeypatch.setenv("PYTHONPATH", str(Path(__file__).resolve().parents[2] / "src"))
    settings = LabSettings(
        directory=tmp_path / "services",
        dns_port=0,
        snmp_port=0,
        smtp_port=0,
        ftp_port=0,
        passive_start=0,
        passive_end=0,
    )
    controller = LabController(settings.directory)
    state, created = controller.start(settings)
    assert created
    data["services"] = state
    data["lab_process_threads_at_start"] = psutil.Process(state["pid"]).num_threads()
    value = {"settings": settings, "controller": controller, "state": state}
    try:
        yield value
    finally:
        endpoints = controller.status().get("services", value["state"]["services"])
        controller.stop()
        if controller.child:
            controller.child.wait(timeout=5)
        data["service_cleanup"] = released(endpoints)
        assert controller.status()["status"] == "stopped"
        assert "Laboratorio disponible" in (settings.directory / "logs/supervisor.log").read_text()
        for path in sorted((settings.directory / "logs").glob("*.log")):
            save("logs/" + path.name, path.read_bytes())


@contextmanager
def relay_for(services):
    address = services["state"]["services"]["snmp"]
    relay = SNMPRelay(*address, timeout=0.5)
    try:
        yield relay
    finally:
        relay.close()
        assert not relay.thread.is_alive()


def application_settings(services, mode, directory):
    clients = client_settings(services["settings"], services["state"]["services"])
    return replace(
        clients,
        port=0,
        mode=mode,
        database=str(directory / "monitor.db"),
        dns=replace(clients.dns, timeout=0.5),
        snmp=replace(clients.snmp, timeout=0.3, retries=0),
        ftp=replace(clients.ftp, host="ftp.monitor.test"),
        reports=ReportSettings(directory=str(directory / "reports")),
        monitoring=MonitoringSettings(workers=4, queue_capacity=16),
    )


@pytest.fixture
def python_lab(mode, services, tmp_path, evidence):
    data, _ = evidence
    settings = application_settings(services, mode, tmp_path)
    with relay_for(services) as relay, running_server(settings) as server:
        original = server.coordinator.monitor.observe
        lock = threading.Lock()
        activity = {"active": 0, "peak_active": 0}
        data["monitoring_activity"] = activity
        data["relay"] = relay.stats

        def observe(device, *, observation_id):
            with lock:
                activity["active"] += 1
                activity["peak_active"] = max(activity["peak_active"], activity["active"])
            try:
                return original(device, observation_id=observation_id)
            finally:
                with lock:
                    activity["active"] -= 1

        server.coordinator.monitor.observe = observe
        yield server, relay, services


def device(server, relay, name):
    status, result = call(
        server,
        "/devices",
        "POST",
        {
            "name": name,
            "host": "router.monitor.test",
            "snmp_port": relay.port,
        },
    )
    assert status == 201
    return result


def delivery(server, reports=1):
    def poll():
        result = {
            "reports": call(server, "/reports")[1],
            "notifications": call(server, "/notifications")[1],
        }
        assert not any(row["status"] == "failed" for rows in result.values() for row in rows), (
            result
        )
        return result

    return wait_for(
        poll,
        lambda value: (
            len(value["reports"]) == reports
            and all(row["status"] == "uploaded" for row in value["reports"])
            and len(value["notifications"]) == reports * 2
            and all(row["status"] == "sent" for row in value["notifications"])
        ),
        timeout=30,
    )


def mail_files(services):
    return sorted((services["settings"].directory / "mail").glob("*/message.eml"))


def test_01_simultaneous_connections(python_lab, evidence):
    server, _, _ = python_lab
    data, _ = evidence
    data.update(scenario=1, measurement=load(server, 10, requests=1))
    assert data["measurement"]["successful_responses"] == 10


def test_02_persistent_connection(python_lab, evidence):
    server, _, _ = python_lab
    data, _ = evidence
    data.update(scenario=2, measurement=load(server, 1))
    assert data["measurement"]["successful_responses"] == 20


def test_03_simultaneous_monitoring(python_lab, evidence):
    server, relay, _ = python_lab
    data, _ = evidence
    data["scenario"] = 3
    devices = [device(server, relay, f"host-{index}") for index in range(4)]
    data["jobs"] = monitor_many(server, devices)
    results = call(server, "/results")[1]
    assert {row["device_id"] for row in results} == {row["id"] for row in devices}
    assert all(row["outcome"] in {"up", "abnormal"} and row["applied"] for row in results)
    assert data["monitoring_activity"]["peak_active"] >= 2
    data["results"] = []
    for row in results:
        payload = call(server, f"/results/{row['id']}")[1]["data"]
        interfaces = payload["interfaces"]
        assert interfaces and "DNM Python laboratory" in payload["system"]["description"]["value"]
        # Keep actual counters and names, without publishing physical NIC addresses.
        metrics = [
            {
                key: value
                for key, value in interface.items()
                if key
                in {
                    "description",
                    "oper_status",
                    "in_octets",
                    "out_octets",
                    "in_errors",
                    "out_errors",
                }
            }
            for interface in interfaces.values()
        ]
        data["results"].append(
            {
                "id": row["id"],
                "device_id": row["device_id"],
                "outcome": row["outcome"],
                "interfaces": metrics,
            }
        )
    assert relay.stats["responses"] > 0


def test_04_concurrent_incidents(python_lab, evidence):
    server, relay, _ = python_lab
    data, _ = evidence
    data["scenario"] = 4
    devices = [device(server, relay, f"unresponsive-{index}") for index in range(4)]
    relay.drop.set()
    data["jobs"] = monitor_many(server, devices)
    incidents = call(server, "/incidents")[1]
    assert len(incidents) == 4 and len({row["id"] for row in incidents}) == 4
    assert {row["device_id"] for row in incidents} == {row["id"] for row in devices}
    assert all(row["event_type"] == "down" for row in incidents)
    assert data["monitoring_activity"]["peak_active"] >= 2
    data["incidents"] = incidents
    assert relay.stats["dropped"] >= 4


def test_05_smtp_notifications(python_lab, evidence):
    server, relay, services = python_lab
    data, save = evidence
    data["scenario"] = 5
    target = device(server, relay, "mail-host")
    relay.drop.set()
    monitor_many(server, [target])
    relay.drop.clear()
    recovered = monitor_many(server, [target])[0]
    assert recovered["outcome"] in {"up", "abnormal"}
    expected = "recovered" if recovered["outcome"] == "up" else "abnormal"
    assert {row["event_type"] for row in call(server, "/incidents")[1]} == {"down", expected}
    data.update(delivery(server, reports=2))
    paths = mail_files(services)
    assert len(paths) == 4
    data["messages"] = []
    for index, path in enumerate(paths):
        raw = path.read_bytes()
        message = BytesParser(policy=policy.default).parsebytes(raw)
        body = message.get_content()
        assert "mail-host" in body and "Fecha y hora UTC:" in body
        assert "Descripción:" in body and "Tipo de incidente:" in body
        metadata = json.loads((path.parent / "envelope.json").read_text())
        assert metadata["byte_count"] == len(raw)
        assert metadata["recipients"] == [server.settings.smtp.recipient]
        data["messages"].append(
            {
                "subject": str(message["Subject"]),
                "message_id": str(message["Message-ID"]),
                "path": save(f"message-{index}.eml", raw),
                "envelope": save(f"envelope-{index}.json", json.dumps(metadata, indent=2)),
            }
        )
    data["returned_availability"] = recovered["outcome"]
    assert sum("Reporte" in row["subject"] for row in data["messages"]) == 2


def test_06_ftp_report_integrity(python_lab, evidence):
    server, relay, services = python_lab
    data, save = evidence
    data["scenario"] = 6
    target = device(server, relay, "report-host")
    relay.drop.set()
    monitor_many(server, [target])
    report = delivery(server)["reports"][0]
    local = (Path(server.settings.reports.directory) / report["filename"]).read_bytes()
    received = (services["settings"].directory / "ftp" / report["remote_path"]).read_bytes()
    client = FTPClient(server.settings.ftp, dns_client=DNSClient(server.settings.dns))
    downloaded, receipt = client.download_with_receipt(
        report["remote_path"], expected_sha256=report["sha256"]
    )
    connection = http.client.HTTPConnection(*server.address, timeout=5)
    try:
        connection.request("GET", f"/reports/{report['id']}/download")
        response = connection.getresponse()
        http_copy = response.read()
        assert response.status == 200
    finally:
        connection.close()
    assert local == received == downloaded == http_copy
    assert receipt.verified and report["transfer_receipt"]["verified"]
    data.update(
        report=report,
        receipt=asdict(receipt),
        sha256=hashlib.sha256(local).hexdigest(),
        local=save("local-report.json", local),
        received=save("received-report.json", received),
        downloaded=save("downloaded-report.json", downloaded),
        http_copy=save("http-report.json", http_copy),
    )


def test_07_dns_records_and_errors(python_lab, evidence):
    server, _, _ = python_lab
    data, _ = evidence
    data["scenario"] = 7
    client = DNSClient(server.settings.dns)
    data["answers"] = [
        asdict(client.query(name, kind))
        for name, kind in (
            ("router.monitor.test", "A"),
            ("router.monitor.test", "AAAA"),
            ("monitor.test", "MX"),
        )
    ]
    assert all(row["values"] for row in data["answers"])
    answer = dns.query.tcp(
        dns.message.make_query("router.monitor.test", "A"),
        server.settings.dns.host,
        port=server.settings.dns.port,
        timeout=2,
    )
    assert answer.answer[0][0].to_text() == "127.0.0.1"
    data["tcp_answer"] = answer.to_text()
    data["errors"] = []
    for name, kind, code in (
        ("missing.monitor.test", "A", "nxdomain"),
        ("router.monitor.test", "MX", "no_records"),
        ("outside.test", "A", "resolver_failure"),
    ):
        with pytest.raises(DNSQueryError) as failure:
            client.query(name, kind)
        assert failure.value.code == code
        data["errors"].append({"name": name, "kind": kind, "code": code})


def test_08_disconnect_during_monitoring(python_lab, evidence):
    server, relay, _ = python_lab
    data, _ = evidence
    data["scenario"] = 8
    target = device(server, relay, "disconnected-client")
    relay.drop.set()
    connection = http.client.HTTPConnection(*server.address, timeout=5)
    try:
        connection.request(
            "POST",
            "/monitoring/jobs",
            json.dumps({"device_id": target["id"]}),
            {"Content-Type": "application/json"},
        )
        response = connection.getresponse()
        assert response.status == 202
        job = json.loads(response.read())
        wait_for(lambda: relay.stats["dropped"], bool)
        assert call(server, f"/monitoring/jobs/{job['id']}")[1]["status"] == "running"
    finally:
        connection.close()
    with socket.create_connection(server.address, timeout=3) as partial:
        partial.sendall(b"POST /monitoring/jobs HTTP/1.1\r\nContent-Length: 100\r\n\r\n{")
    assert call(server, "/health")[0] == 200
    completed = wait_for(
        lambda: call(server, f"/monitoring/jobs/{job['id']}")[1],
        lambda row: row["status"] == "completed",
    )
    assert completed["outcome"] == "down"
    incidents = call(server, "/incidents")[1]
    assert len(incidents) == 1 and incidents[0]["device_id"] == target["id"]
    data.update(job=completed, incidents=incidents, health_after_disconnect=200)


def test_09_shared_state_consistency(python_lab, evidence):
    server, relay, _ = python_lab
    data, _ = evidence
    data["scenario"] = 9
    target = device(server, relay, "shared-host")
    relay.drop.set()
    observation = server.coordinator.monitor.observe(target, observation_id=str(uuid4()))
    assert observation.outcome == "down"
    registry = server.application.registry
    barrier = threading.Barrier(10)

    def write(_):
        barrier.wait(timeout=5)
        receipt = registry.monitoring.record(observation)
        assert call(server, "/devices")[1][0]["status"] == "down"
        return receipt

    with ThreadPoolExecutor(max_workers=10) as pool:
        receipts = list(pool.map(write, range(10)))
    assert sum(not row["duplicate"] for row in receipts) == 1
    assert len(call(server, "/results")[1]) == len(call(server, "/incidents")[1]) == 1
    assert len(registry.reports.list()) == 1
    assert len([row for row in registry.notifications.list() if row["kind"] == "down"]) == 1
    data.update(
        observation=asdict(observation),
        receipts=receipts,
        results=call(server, "/results")[1],
        incidents=call(server, "/incidents")[1],
    )


def test_10_compare_modalities(python_lab, evidence):
    server, _, _ = python_lab
    data, _ = evidence
    data["scenario"] = 10
    data["measurements"] = [load(server, clients) for _ in range(3) for clients in (1, 10)]
    assert all(row["successful_responses"] == row["clients"] * 20 for row in data["measurements"])


def test_11_persistence_and_restart(mode, services, tmp_path, evidence):
    data, save = evidence
    data["check"] = "persistence_restart"
    settings = application_settings(services, mode, tmp_path)
    with relay_for(services) as relay:
        with running_server(settings) as server:
            target = device(server, relay, "persistent-host")
            relay.drop.set()
            monitor_many(server, [target])
            delivered = delivery(server)
            before = {
                name: call(server, "/" + name)[1]
                for name in ("devices", "results", "incidents", "reports", "notifications")
            }
        endpoints = services["state"]["services"]
        stored = {
            str(path.relative_to(services["settings"].directory)): hashlib.sha256(
                path.read_bytes()
            ).hexdigest()
            for pattern in ("mail/*/message.eml", "mail/*/envelope.json", "ftp/*")
            for path in services["settings"].directory.glob(pattern)
            if path.is_file()
        }
        services["controller"].stop()
        data["ports_after_stop"] = released(endpoints)
        pinned = replace(
            services["settings"],
            **{name + "_port": address[1] for name, address in endpoints.items()},
        )
        restarted, created = services["controller"].start(pinned)
        assert created and restarted["instance"] != services["state"]["instance"]
        services["state"] = restarted
        with running_server(settings) as server:
            after = {name: call(server, "/" + name)[1] for name in before}
            assert after == before
            for name, digest in stored.items():
                assert hashlib.sha256((pinned.directory / name).read_bytes()).hexdigest() == digest
            report = delivered["reports"][0]
            content = FTPClient(settings.ftp, dns_client=DNSClient(settings.dns)).download(
                report["remote_path"]
            )
            assert hashlib.sha256(content).hexdigest() == report["sha256"]
            # The persistent device still points to the unchanged relay and can be polled again.
            relay.drop.clear()
            job = monitor_many(server, [target])[0]
            assert job["outcome"] in {"up", "abnormal"}
            delivery(server, reports=2)
            data.update(
                before_restart=before,
                after_restart=after,
                restarted=restarted,
                recovered_job=job,
                persisted_files=stored,
                report=save("persisted-report.json", content),
            )


def test_12_limits_and_cleanup(mode, services, tmp_path, evidence):
    data, _ = evidence
    data["check"] = "limits_cleanup"
    services["controller"].stop()
    limited = replace(
        services["settings"], max_connections=1, max_file_bytes=8, max_message_bytes=128
    )
    state, _ = services["controller"].start(limited)
    services["state"] = state
    clients = client_settings(limited, state["services"])
    ftp = FTPClient(clients.ftp)
    ftp.upload("original", b"original")
    with pytest.raises(FTPCommandError) as ftp_failure:
        ftp.upload("original", b"x" * 32)
    assert ftp_failure.value.reply_code == 552
    assert ftp.download("original") == b"original"
    with smtplib.SMTP(*state["services"]["smtp"], timeout=2):
        with pytest.raises(smtplib.SMTPConnectError) as excess:
            smtplib.SMTP(*state["services"]["smtp"], timeout=2)
        assert excess.value.smtp_code == 421
    with pytest.raises(SMTPDeliveryError) as smtp_failure:
        SMTPClient(clients.smtp).notify("Too large", "x" * 256)
    assert smtp_failure.value.smtp_code == 552
    assert not mail_files(services)
    assert SMTPClient(clients.smtp).check()["code"] == 250
    with socket.create_connection(tuple(state["services"]["ftp"]), timeout=2) as connection:
        with connection.makefile("rb") as stream:
            assert stream.readline().startswith(b"220")
            for command, expected in (
                (b"USER lab", b"331"),
                (b"PASS lab-only", b"230"),
                (b"PASV", b"227"),
            ):
                connection.sendall(command + b"\r\n")
                response = stream.readline()
                assert response.startswith(expected)
            numbers = list(map(int, re.search(rb"\(([^)]+)\)", response)[1].split(b",")))
            passive = ("127.0.0.1", numbers[-2] * 256 + numbers[-1])
            services["controller"].stop()
            assert stream.readline() == b""
    with socket.socket() as available:
        available.bind(passive)
    data.update(
        ftp_size_rejected=552,
        smtp_size_rejected=552,
        smtp_connection_limit=421,
        original_file_preserved=True,
        passive_port_released=passive[1],
        ports_after_stop=released(state["services"]),
    )
