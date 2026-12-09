"""Interoperate with the actual Python laboratory over TCP/UDP, without Docker."""

import asyncio
import hashlib
import json
import os
import signal
import smtplib
import socket
import struct
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from email import policy
from email.parser import BytesParser
from pathlib import Path
from types import SimpleNamespace

import dns.message
import dns.query
import dns.rcode
import pytest
from pysnmp.hlapi.v3arch.asyncio import (
    CommunityData,
    ContextData,
    ObjectIdentity,
    ObjectType,
    SnmpEngine,
    UdpTransportTarget,
    next_cmd,
)

pytest.importorskip("aiosmtpd")
psutil = pytest.importorskip("psutil")

from network_monitor.doctor_command import check_services  # noqa: E402
from network_monitor.lab.config import LabSettings, load_lab_settings  # noqa: E402
from network_monitor.lab.dns import DNSService  # noqa: E402
from network_monitor.lab.ftp import FTPService  # noqa: E402
from network_monitor.lab.runtime import Laboratory  # noqa: E402
from network_monitor.lab.smtp import MailStore, SMTPService  # noqa: E402
from network_monitor.lab.snmp import HostMetrics  # noqa: E402
from network_monitor.protocols.dns import DNSClient  # noqa: E402
from network_monitor.protocols.ftp import (  # noqa: E402
    FTPAuthenticationError,
    FTPClient,
    FTPCommandError,
)
from network_monitor.protocols.smtp import SMTPClient, SMTPDeliveryError  # noqa: E402
from network_monitor.protocols.snmp import (  # noqa: E402
    INTERFACE_ROOT,
    SYSTEM_OIDS,
    SNMPClient,
    SNMPMissingOID,
    SNMPTimeout,
    numeric_oid,
)


def ephemeral_settings(directory, **overrides):
    return LabSettings(
        directory=directory,
        dns_port=0,
        snmp_port=0,
        smtp_port=0,
        ftp_port=0,
        passive_start=0,
        passive_end=0,
        **overrides,
    )


@pytest.fixture
def python_lab(tmp_path):
    with Laboratory(ephemeral_settings(tmp_path / "lab with spaces")) as lab:
        yield lab


def test_actual_clients_pass_doctor_and_expose_host_interfaces(python_lab):
    lab = python_lab
    assert check_services(lab.clients)["status"] == "ready"
    result = SNMPClient(lab.clients.snmp).poll(*lab.addresses["snmp"])
    assert "DNM Python laboratory" in result.system["description"].value
    assert result.system["location"].encoding == "utf-8"
    assert result.system["interface_count"].value == len(result.interfaces)
    names = {row["description"].value for row in result.interfaces.values()}
    assert names & set(psutil.net_if_stats())
    for row in result.interfaces.values():
        if "in_octets" in row:
            assert row["in_octets"].syntax == "Counter32"
            assert 0 <= row["in_octets"].value < 2**32
    assert lab.healthy


@pytest.mark.parametrize("kind,expected", [("A", "127.0.0.1"), ("AAAA", "::1")])
def test_dns_client_and_tcp_agree(python_lab, kind, expected):
    client = DNSClient(python_lab.clients.dns)
    assert client.resolve("router.monitor.test", kind) == [expected]
    query = dns.message.make_query("RoUtEr.monitor.test", kind)
    answer = dns.query.tcp(
        query, *python_lab.addresses["dns"][:1], port=python_lab.addresses["dns"][1], timeout=2
    )
    assert answer.answer[0][0].to_text() == expected


@pytest.mark.parametrize(
    "name,kind,rcode,answers",
    [
        ("missing.monitor.test", "A", dns.rcode.NXDOMAIN, 0),
        ("router.monitor.test", "MX", dns.rcode.NOERROR, 0),
        ("example.com", "A", dns.rcode.REFUSED, 0),
        ("monitor.test", "MX", dns.rcode.NOERROR, 1),
        ("mail.monitor.test", "A", dns.rcode.NOERROR, 1),
        ("ftp.monitor.test", "A", dns.rcode.NOERROR, 1),
    ],
)
def test_dns_response_semantics(python_lab, name, kind, rcode, answers):
    host, port = python_lab.addresses["dns"]
    answer = dns.query.udp(dns.message.make_query(name, kind), host, port=port, timeout=2)
    assert answer.rcode() == rcode
    assert len(answer.answer) == answers


def test_malformed_datagrams_do_not_stop_services(python_lab):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as connection:
        for service in ("dns", "snmp"):
            for wire in (b"not a protocol message", b"\x30\x00", b"\x30\x82\xff\xff", b"x" * 9000):
                connection.sendto(wire, python_lab.addresses[service])
    assert check_services(python_lab.clients)["status"] == "ready"


def test_snmp_unknown_oid_community_and_end_of_mib(python_lab):
    settings = python_lab.clients.snmp
    client = SNMPClient(settings)
    with pytest.raises(SNMPMissingOID):
        client.query(*python_lab.addresses["snmp"], ["1.3.6.1.2.1.999.0"])
    with pytest.raises(SNMPTimeout):
        SNMPClient(replace(settings, community="wrong", timeout=0.1, retries=0)).query(
            *python_lab.addresses["snmp"], [SYSTEM_OIDS["name"]]
        )

    async def query_next():
        engine = SnmpEngine()
        try:
            target = await UdpTransportTarget.create(python_lab.addresses["snmp"], timeout=1)
            return await next_cmd(
                engine,
                CommunityData(settings.community, mpModel=1),
                target,
                ContextData(),
                ObjectType(ObjectIdentity("1.3.6.1.9")),
                lookupMib=False,
            )
        finally:
            engine.close_dispatcher()

    indication, status, _, bindings = asyncio.run(query_next())
    assert not indication and not status
    assert type(bindings[0][1]).__name__ == "EndOfMibView"


def test_host_metrics_mapping_wraps_real_source_and_keeps_indices(monkeypatch):
    import network_monitor.lab.snmp as agent

    stats = {"eth-test": SimpleNamespace(mtu=1500, speed=100, flags="up", isup=True)}
    counters = {
        "eth-test": SimpleNamespace(
            bytes_recv=2**32 + 9, bytes_sent=15, dropin=2, dropout=3, errin=4, errout=5
        )
    }
    monkeypatch.setattr(agent.psutil, "net_if_stats", lambda: stats)
    monkeypatch.setattr(agent.psutil, "net_io_counters", lambda **_: counters)
    monkeypatch.setattr(agent.psutil, "net_if_addrs", lambda: {})
    metrics = HostMetrics()
    values = metrics.snapshot()
    assert int(values[numeric_oid(INTERFACE_ROOT + ".10.1")]) == 9
    assert int(values[numeric_oid(INTERFACE_ROOT + ".14.1")]) == 4
    stats["another"] = stats["eth-test"]
    metrics.snapshot()
    assert metrics.indices["eth-test"] == 1
    assert metrics.indices["another"] == 2


def test_ftp_binary_subdirectories_and_concurrent_uploads(python_lab):
    root = python_lab.settings.directory / "ftp"
    (root / "reports").mkdir()
    content = bytes(range(256)) * 32 + b"\r\n\x00"

    def transfer(index):
        client = FTPClient(python_lab.clients.ftp)
        name = f"reports/report-{index}.bin"
        receipt = client.upload_verified(name, content)
        assert receipt.verified
        assert receipt.sha256 == hashlib.sha256(content).hexdigest()
        assert client.download(name) == content

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(transfer, range(8)))
    assert len(FTPClient(python_lab.clients.ftp).list_files("reports")) == 8
    assert not list(root.rglob(".upload-*"))


@pytest.mark.parametrize("remote", ["../outside.txt", "/outside.txt", "bad\\path", "link/file"])
def test_ftp_rejects_root_escape(python_lab, tmp_path, remote):
    root = python_lab.settings.directory / "ftp"
    (root / "link").symlink_to(tmp_path, target_is_directory=True)
    with pytest.raises(FTPCommandError):
        FTPClient(python_lab.clients.ftp).upload_verified(remote, b"data")
    assert not (tmp_path / "file").exists()
    assert not (tmp_path / "outside.txt").exists()


def test_ftp_rejects_bad_credentials_and_missing_files(python_lab):
    with pytest.raises(FTPAuthenticationError):
        FTPClient(replace(python_lab.clients.ftp, password="wrong")).list_files()
    with pytest.raises(FTPCommandError):
        FTPClient(python_lab.clients.ftp).download("missing")


def ftp_control(address):
    connection = socket.create_connection(address, timeout=3)
    stream = connection.makefile("rb")
    assert stream.readline().startswith(b"220")

    def command(text):
        connection.sendall(text.encode() + b"\r\n")
        return stream.readline()

    assert command("USER lab").startswith(b"331")
    assert command("PASS lab-only").startswith(b"230")
    assert command("TYPE I").startswith(b"200")
    return connection, stream, command


def passive_address(command):
    reply = command("PASV")
    assert reply.startswith(b"227")
    numbers = [int(v) for v in reply.split(b"(")[1].split(b")")[0].split(b",")]
    return "127.0.0.1", numbers[-2] * 256 + numbers[-1]


def test_ftp_oversized_and_reset_uploads_never_publish_partial_files(tmp_path):
    settings = ephemeral_settings(tmp_path, max_file_bytes=8)
    service = FTPService(settings).start()
    try:
        (tmp_path / "ftp/over.bin").write_bytes(b"original")
        connection, stream, command = ftp_control(service.address)
        with connection, stream:
            data = socket.create_connection(passive_address(command), timeout=2)
            assert command("STOR over.bin").startswith(b"150")
            data.sendall(b"123456789")
            data.close()
            assert stream.readline().startswith(b"552")
            data = socket.create_connection(passive_address(command), timeout=2)
            assert command("STOR reset.bin").startswith(b"150")
            data.sendall(b"123")
            data.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
            data.close()
            assert stream.readline().startswith(b"426")
        assert (tmp_path / "ftp/over.bin").read_bytes() == b"original"
        assert [path.name for path in (tmp_path / "ftp").iterdir()] == ["over.bin"]
    finally:
        service.stop()


def test_smtp_persists_eml_and_envelope_before_reply_and_after_restart(python_lab):
    lab = python_lab
    client = SMTPClient(lab.clients.smtp)
    client.notify("Incidente de prueba", "Texto con acentos: recuperación.\n.punto\n")
    stored = list((lab.settings.directory / "mail").iterdir())
    assert len(stored) == 1
    content = (stored[0] / "message.eml").read_bytes()
    message = BytesParser(policy=policy.default).parsebytes(content)
    assert message["Subject"] == "Incidente de prueba"
    assert ".punto" in message.get_content()
    metadata = json.loads((stored[0] / "envelope.json").read_text())
    assert metadata["sender"] == lab.clients.smtp.sender
    assert metadata["recipients"] == [lab.clients.smtp.recipient]
    assert metadata["byte_count"] == len(content)
    lab.stop()
    lab.start()
    assert (stored[0] / "message.eml").read_bytes() == content


def test_smtp_storage_failure_does_not_acknowledge_message(python_lab, monkeypatch):
    def fail(*args, **kwargs):
        raise OSError("No space")

    monkeypatch.setattr(python_lab.services["smtp"].store, "save", fail)
    with pytest.raises(SMTPDeliveryError) as error:
        SMTPClient(python_lab.clients.smtp).notify("Subject", "Body")
    assert error.value.smtp_code == 451
    assert error.value.retryable


def test_mail_store_failed_publication_cleans_temporary_directory(tmp_path, monkeypatch):
    def fail(*args):
        raise OSError("Failed rename")

    monkeypatch.setattr(os, "replace", fail)
    with pytest.raises(OSError):
        MailStore(tmp_path).save(b"content", sender="a", recipients=["b"], peer=None)
    assert not list(tmp_path.iterdir())


def test_smtp_size_and_connection_limits(tmp_path):
    settings = ephemeral_settings(tmp_path, max_message_bytes=64, max_connections=1)
    service = SMTPService(settings).start()
    try:
        with smtplib.SMTP(*service.address, timeout=2) as first:
            with pytest.raises(smtplib.SMTPConnectError) as error:
                smtplib.SMTP(*service.address, timeout=2)
            assert error.value.smtp_code == 421
            first.ehlo()
            with pytest.raises(smtplib.SMTPSenderRefused) as error:
                first.sendmail("a@monitor.test", ["b@monitor.test"], b"x" * 100)
            assert error.value.smtp_code == 552
    finally:
        service.stop()


def test_close_interrupts_idle_clients_and_passive_transfer(python_lab):
    lab = python_lab
    addresses = lab.addresses
    connection, stream, command = ftp_control(addresses["ftp"])
    with connection, stream, socket.create_connection(addresses["dns"], timeout=2):
        passive_address(command)
        assert command("STOR never-connects").startswith(b"150")
        started = time.monotonic()
        lab.stop()
        assert time.monotonic() - started < 3
    # A listener must no longer accept connections after explicit stop.
    for name in ("dns", "ftp", "smtp"):
        with pytest.raises(OSError):
            socket.create_connection(addresses[name], timeout=0.2)


def test_partial_start_failure_releases_already_started_listeners(tmp_path):
    with socket.socket() as occupied:
        occupied.bind(("127.0.0.1", 0))
        settings = replace(ephemeral_settings(tmp_path), ftp_port=occupied.getsockname()[1])
        lab = Laboratory(settings)
        with pytest.raises(OSError):
            lab.start()
        assert not lab.services
        lab.stop()


def test_dns_udp_bind_failure_closes_tcp_listener(tmp_path):
    # Choose a port free for TCP as well as UDP, including after earlier TCP tests.
    with socket.socket() as candidate, socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as occupied:
        candidate.bind(("127.0.0.1", 0))
        port = candidate.getsockname()[1]
        occupied.bind(("127.0.0.1", port))
        candidate.close()
        service = DNSService(replace(ephemeral_settings(tmp_path), dns_port=port))
        with pytest.raises(OSError):
            service.start()
        with socket.socket() as available:
            available.bind(("127.0.0.1", port))


def test_configuration_is_separate_validates_conflicts_and_anchors_paths(tmp_path):
    config = tmp_path / ".env"
    config.write_text("DNM_LAB_DIRECTORY=custom\nFTP_PORT=2424\n")
    settings = load_lab_settings(config, environ={})
    assert settings.directory == tmp_path / "custom"
    assert settings.ftp_port == 2424
    assert not settings.directory.exists()
    assert "lab-only" not in repr(settings)
    with pytest.raises(ValueError):
        load_lab_settings(config, environ={"FTP_HOST": "remote.monitor.test"})
    with pytest.raises(ValueError):
        load_lab_settings(config, environ={"FTP_PORT": "1053"})
    with pytest.raises(ValueError):
        load_lab_settings(config, environ={"DNM_PORT": "30001"})


def test_external_smtp_coexists_with_local_lab(tmp_path):
    config = tmp_path / ".env"
    config.write_text(
        "SMTP_HOST=smtp.gmail.com\nSMTP_PORT=587\nSMTP_SECURITY=starttls\n"
        "SMTP_USERNAME=sender@example.test\nSMTP_PASSWORD=test-secret\n"
    )
    settings = load_lab_settings(config, environ={})
    assert settings.smtp_port == 1025
    assert settings.dns_port == 1053
    assert settings.snmp_port == 1161
    assert settings.ftp_port == 2121
    assert load_lab_settings(config, environ={"DNM_LAB_SMTP_PORT": "1026"}).smtp_port == 1026
    with pytest.raises(ValueError):
        load_lab_settings(config, environ={"DNM_LAB_SMTP_PORT": "2121"})


def test_foreground_entrypoint_stops_on_signal_without_docker(tmp_path):
    config = tmp_path / ".env"
    # Reserve ports until the configuration is written; release just before starting.
    with (
        socket.socket() as smtp,
        socket.socket() as ftp,
        socket.socket() as dns_sock,
        socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as snmp,
    ):
        smtp.bind(("127.0.0.1", 0))
        ftp.bind(("127.0.0.1", 0))
        dns_sock.bind(("127.0.0.1", 0))
        snmp.bind(("127.0.0.1", 0))
        config.write_text(
            f"SMTP_PORT={smtp.getsockname()[1]}\nFTP_PORT={ftp.getsockname()[1]}\n"
            f"DNS_PORT={dns_sock.getsockname()[1]}\nDNM_LAB_FTP_PASSIVE_START=0\n"
            f"DNM_LAB_FTP_PASSIVE_END=0\nSNMP_PORT={snmp.getsockname()[1]}\n"
        )
    environment = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("DNM_", "FTP_", "SNMP_", "SMTP_", "DNS_"))
    }
    environment["PYTHONPATH"] = str(Path(__file__).resolve().parents[1] / "src")
    args = [sys.executable, "-m", "network_monitor.lab", "--env-file", str(config)]
    validated = subprocess.run(
        args + ["--validate-only"], env=environment, cwd=tmp_path, capture_output=True, timeout=10
    )
    assert validated.returncode == 0, validated.stderr
    assert not (tmp_path / "data").exists()
    process = subprocess.Popen(
        args,
        env=environment,
        cwd=tmp_path,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        # communicate() has a hard timeout even if startup never produces stdout.
        import threading

        ready = []
        thread = threading.Thread(target=lambda: ready.append(process.stdout.readline()))
        thread.start()
        thread.join(timeout=10)
        assert ready, "El laboratorio no inició dentro del plazo."
        assert json.loads(ready[0])["status"] == "ready"
        process.send_signal(signal.SIGTERM)
        _, stderr = process.communicate(timeout=10)
        assert process.returncode == 0, stderr
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate(timeout=5)
