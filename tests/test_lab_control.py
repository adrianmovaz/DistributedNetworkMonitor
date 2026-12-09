"""Real subprocess lifecycle, authenticated control and integrated HTTP startup."""

import json
import os
import re
import signal
import socket
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from dataclasses import replace
from pathlib import Path

import pytest

pytest.importorskip("aiosmtpd")
pytest.importorskip("psutil")

from network_monitor.lab.config import (  # noqa: E402
    LabSettings,
    client_settings,
    load_lab_directory,
    load_lab_settings,
)
from network_monitor.lab.control import LabController, read_state  # noqa: E402
from network_monitor.lab.supervisor import write_state  # noqa: E402
from network_monitor.protocols.dns import DNSClient  # noqa: E402
from network_monitor.protocols.ftp import FTPClient  # noqa: E402
from network_monitor.protocols.smtp import SMTPClient  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def environment():
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("DNM_", "FTP_", "SNMP_", "SMTP_", "DNS_"))
    }
    env["PYTHONPATH"] = str(ROOT / "src")
    return env


def ephemeral(directory):
    return LabSettings(
        directory=directory,
        dns_port=0,
        snmp_port=0,
        smtp_port=0,
        ftp_port=0,
        passive_start=0,
        passive_end=0,
    )


@pytest.fixture
def managed(tmp_path, monkeypatch):
    monkeypatch.setenv("PYTHONPATH", str(ROOT / "src"))
    settings = ephemeral(tmp_path / "lab with spaces")
    controller = LabController(settings.directory)
    try:
        yield settings, controller
    finally:
        controller.stop()
        if controller.child:
            controller.child.wait(timeout=5)


def run_cli(config, *args, timeout=15):
    return subprocess.run(
        [sys.executable, "-m", "network_monitor", "--env-file", str(config), *args],
        cwd=config.parent,
        env=environment(),
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def write_config(tmp_path):
    # Reserve DNS TCP/UDP on one port, plus the other protocol endpoints.
    with ExitStack() as stack:
        for _ in range(30):
            tcp = stack.enter_context(socket.socket())
            tcp.bind(("127.0.0.1", 0))
            udp = stack.enter_context(socket.socket(socket.AF_INET, socket.SOCK_DGRAM))
            try:
                udp.bind(tcp.getsockname())
                break
            except OSError:
                tcp.close()
                udp.close()
        else:
            raise RuntimeError("No hay puerto DNS libre.")
        sockets = {}
        for name, kind in (
            ("FTP", socket.SOCK_STREAM),
            ("SMTP", socket.SOCK_STREAM),
            ("SNMP", socket.SOCK_DGRAM),
        ):
            connection = stack.enter_context(socket.socket(socket.AF_INET, kind))
            connection.bind(("127.0.0.1", 0))
            sockets[name] = connection.getsockname()[1]
        config = tmp_path / "configuration with spaces.env"
        config.write_text(
            "DNM_PORT=0\nDNM_LAB_DIRECTORY=private lab\nDNM_LAB_FTP_PASSIVE_START=0\n"
            f"DNM_LAB_FTP_PASSIVE_END=0\nDNS_PORT={tcp.getsockname()[1]}\n"
            + "".join(f"{name}_PORT={port}\n" for name, port in sockets.items())
        )
    return config


def test_start_status_repeat_stop_and_restart_preserve_data(managed):
    settings, controller = managed
    started, owned = controller.start(settings)
    assert owned and started["status"] == "ready"
    repeated, owned_again = controller.start(settings)
    assert not owned_again and repeated["instance"] == started["instance"]
    clients = client_settings(settings, started["services"])
    FTPClient(clients.ftp).upload("kept.json", b'{"kept":true}')
    SMTPClient(clients.smtp).notify("Persistencia", "Correo conservado")
    state = read_state(settings.directory)
    assert state["token"] not in json.dumps(started)
    assert settings.ftp_password not in (settings.directory / "run/state.json").read_text()
    if os.name != "nt":
        assert (settings.directory / "run").stat().st_mode & 0o077 == 0
        assert (settings.directory / "run/state.json").stat().st_mode & 0o077 == 0
    assert controller.stop()["status"] == "stopped"
    assert controller.stop()["status"] == "stopped"
    restarted, _ = controller.start(settings)
    assert restarted["instance"] != started["instance"]
    assert FTPClient(client_settings(settings, restarted["services"]).ftp).download("kept.json")
    assert len(list((settings.directory / "mail").glob("*/message.eml"))) == 1


def test_concurrent_starts_create_only_one_supervisor(managed):
    settings, owner = managed
    controllers = [owner, LabController(settings.directory)]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda controller: controller.start(settings), controllers))
    try:
        assert sum(created for _, created in results) == 1
        assert len({status["instance"] for status, _ in results}) == 1
    finally:
        owner.stop()
        for controller in controllers:
            if controller.child:
                controller.child.wait(timeout=5)


def test_configuration_changes_require_stop_and_old_owner_cannot_stop_new_instance(managed):
    settings, controller = managed
    original, _ = controller.start(settings)
    with pytest.raises(RuntimeError, match="otra configuración"):
        controller.start(replace(settings, ftp_password="different"))
    assert controller.status()["instance"] == original["instance"]
    controller.stop()
    current, _ = controller.start(settings)
    assert controller.stop(expected_instance=original["instance"])["status"] == "unchanged"
    assert controller.status()["instance"] == current["instance"]


def test_dns_hosts_snapshot_reaches_supervisor_and_changes_require_restart(tmp_path, monkeypatch):
    monkeypatch.setenv("PYTHONPATH", str(ROOT / "src"))
    config = write_config(tmp_path)
    hosts = tmp_path / "hosts.txt"
    hosts.write_text("pc-01 10.100.0.21\n")
    config.write_text(config.read_text() + "DNM_LAB_DNS_HOSTS_FILE=hosts.txt\n")
    settings = load_lab_settings(config, environ={})
    controller = LabController(settings.directory)
    hosts.write_text("pc-01 10.100.0.22\n")
    try:
        started, _ = controller.start(settings)
        client = DNSClient(client_settings(settings, started["services"]).dns)
        assert client.resolve("PC-01.monitor.test", "A") == ["10.100.0.21"]
        changed = load_lab_settings(config, environ={})
        with pytest.raises(RuntimeError, match="otra configuración"):
            controller.start(changed)
        assert client.resolve("pc-01.monitor.test", "A") == ["10.100.0.21"]
        controller.stop()
        restarted, _ = controller.start(changed)
        client = DNSClient(client_settings(changed, restarted["services"]).dns)
        assert client.resolve("pc-01.monitor.test", "A") == ["10.100.0.22"]
        hosts.write_text("invalid\n")
        assert controller.stop()["status"] == "stopped"
    finally:
        controller.stop()


def test_control_rejects_wrong_token_and_instance_without_stopping_services(managed):
    settings, controller = managed
    controller.start(settings)
    state = read_state(settings.directory)
    for token, instance in (("0" * 64, state["instance"]), (state["token"], "0" * 32)):
        with socket.create_connection(("127.0.0.1", state["port"]), timeout=2) as connection:
            connection.sendall(
                json.dumps({"token": token, "instance": instance, "action": "stop"}).encode()
                + b"\n"
            )
            assert connection.recv(1) == b""
        assert controller.status()["status"] == "ready"


def test_incomplete_control_request_has_a_deadline(managed):
    settings, controller = managed
    controller.start(settings)
    state = read_state(settings.directory)
    with socket.create_connection(("127.0.0.1", state["port"]), timeout=3) as connection:
        connection.sendall(b'{"token":')
        assert connection.recv(1) == b""
    assert controller.status()["status"] == "ready"


def test_stale_identity_does_not_stop_a_live_process(managed):
    settings, controller = managed
    controller.start(settings)
    state = read_state(settings.directory)
    try:
        write_state(settings.directory, {**state, "created": state["created"] - 1})
        assert controller.status()["status"] == "stopped"
        assert controller.stop()["status"] == "stopped"
        assert controller.child.poll() is None
    finally:
        write_state(settings.directory, state)
    assert controller.status()["status"] == "ready"


def test_cancelled_start_creates_no_child(managed):
    settings, controller = managed
    cancelled = threading.Event()
    cancelled.set()
    with pytest.raises(RuntimeError, match="cancelado"):
        controller.start(settings, stopped=cancelled)
    assert controller.child is None
    assert controller.status()["status"] == "stopped"


def test_partial_background_start_failure_reaps_child_and_releases_ports(managed):
    settings, controller = managed
    with socket.socket() as occupied:
        occupied.bind(("127.0.0.1", 0))
        settings = replace(settings, ftp_port=occupied.getsockname()[1])
        with pytest.raises(RuntimeError, match="no inició"):
            controller.start(settings)
    assert controller.child.poll() is not None
    assert controller.status()["status"] == "stopped"
    assert not (settings.directory / "run/state.json").exists()


def test_commands_from_another_directory_read_logs_mail_and_stop_after_config_change(tmp_path):
    config = write_config(tmp_path)
    directory = load_lab_directory(config, environ={})
    controller = LabController(directory)
    try:
        assert run_cli(config, "lab", "validate").returncode == 0
        assert not directory.exists()
        result = run_cli(config, "lab", "start")
        assert result.returncode == 0, result.stderr
        started = json.loads(result.stdout)
        assert (
            json.loads(run_cli(config, "lab", "status").stdout)["instance"] == started["instance"]
        )
        settings = load_lab_settings(config, environ={})
        SMTPClient(client_settings(settings, started["services"]).smtp).notify("Asunto", "Body")
        result = run_cli(config, "lab", "mail", "list")
        assert result.returncode == 0, result.stderr
        messages = json.loads(result.stdout)
        assert len(messages) == 1
        result = run_cli(config, "lab", "mail", "show", messages[0]["id"])
        assert result.returncode == 0 and "Subject: Asunto" in result.stdout
        result = run_cli(config, "lab", "logs", "smtp", "--tail", "1")
        assert result.returncode == 0 and "Correo guardado" in result.stdout
        for args in (("lab", "logs", "--tail", "0"), ("lab", "mail", "show", "../bad")):
            assert run_cli(config, *args).returncode == 2
        config.write_text(config.read_text() + "FTP_HOST=remote.monitor.test\nFTP_PORT=invalid\n")
        assert run_cli(config, "lab", "stop").returncode == 0
        assert run_cli(config, "lab", "status").returncode == 1
    finally:
        controller.stop()


def start_http(config):
    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "network_monitor",
            "--env-file",
            str(config),
            "start",
            "--wait",
            "0",
        ],
        env=environment(),
        cwd=config.parent,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    lines = []
    reader = threading.Thread(target=lambda: lines.append(process.stderr.readline()))
    reader.start()
    reader.join(timeout=15)
    if not lines:
        process.kill()
        process.communicate(timeout=5)
        reader.join(timeout=2)
        pytest.fail("No se recibió el registro de inicio de HTTP.")
    match = re.search(r"HTTP listening on 127\.0\.0\.1:(\d+)", lines[0])
    if not match:
        process.kill()
        _, stderr = process.communicate(timeout=5)
        pytest.fail(f"No inició HTTP: {lines[0]} {stderr}")
    with socket.create_connection(("127.0.0.1", int(match[1])), timeout=3) as connection:
        connection.sendall(b"GET /health HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n")
        assert b"HTTP/1.1 200 OK" in connection.recv(4096)
    return process


@pytest.mark.parametrize("preexisting", [False, True])
def test_integrated_start_closes_only_its_own_lab(tmp_path, preexisting):
    config = write_config(tmp_path)
    controller = LabController(load_lab_directory(config, environ={}))
    process = None
    try:
        if preexisting:
            result = run_cli(config, "lab", "start")
            assert result.returncode == 0, result.stderr
        process = start_http(config)
        assert controller.status()["status"] == "ready"
        process.send_signal(signal.SIGTERM)
        stdout, stderr = process.communicate(timeout=15)
        assert process.returncode == 0, (stdout, stderr)
        assert controller.status()["status"] == ("ready" if preexisting else "stopped")
    finally:
        if process and process.poll() is None:
            process.kill()
            process.communicate(timeout=5)
        controller.stop()


def test_http_bind_failure_rolls_back_owned_lab(tmp_path):
    config = write_config(tmp_path)
    with socket.socket() as occupied:
        occupied.bind(("127.0.0.1", 0))
        occupied.listen()
        config.write_text(config.read_text() + f"DNM_PORT={occupied.getsockname()[1]}\n")
        result = run_cli(config, "start", "--wait", "0")
    assert result.returncode == 1, result.stdout
    assert "HTTP listening" not in result.stderr
    assert LabController(load_lab_directory(config, environ={})).status()["status"] == "stopped"


def test_stopping_lab_stops_integrated_http(tmp_path):
    config = write_config(tmp_path)
    controller = LabController(load_lab_directory(config, environ={}))
    process = None
    try:
        process = start_http(config)
        controller.stop()
        _, stderr = process.communicate(timeout=10)
        assert process.returncode == 1
        assert "HTTP fue detenido" in stderr
    finally:
        if process and process.poll() is None:
            process.kill()
            process.communicate(timeout=5)
        controller.stop()


def test_fixed_ports_can_restart_immediately(tmp_path):
    config = write_config(tmp_path)
    controller = LabController(load_lab_directory(config, environ={}))
    try:
        for _ in range(2):
            result = run_cli(config, "lab", "start")
            assert result.returncode == 0, result.stderr
            assert controller.stop()["status"] == "stopped"
    finally:
        controller.stop()


def test_abrupt_supervisor_exit_is_recoverable_without_reusing_pid(managed):
    settings, controller = managed
    original, _ = controller.start(settings)
    controller.child.kill()
    controller.child.wait(timeout=5)
    assert controller.status()["status"] == "stopped"
    current, owned = controller.start(settings)
    assert owned and current["instance"] != original["instance"]
    assert current["status"] == "ready"


def test_failed_readiness_closes_owned_lab_and_invalid_args_have_no_effects(tmp_path):
    config = write_config(tmp_path)
    directory = load_lab_directory(config, environ={})
    result = run_cli(config, "start", "--wait", "nan")
    assert result.returncode == 2 and not directory.exists()
    result = run_cli(config, "start", "--wait", "0", "--dns-name", "missing.monitor.test")
    assert result.returncode == 1, result.stderr
    assert "HTTP listening" not in result.stderr
    assert LabController(directory).status()["status"] == "stopped"


def test_log_follow_reads_appends_and_rotation(tmp_path, monkeypatch, capsys):
    from network_monitor.lab.command import read_logs

    logs = tmp_path / "logs"
    logs.mkdir()
    path = logs / "smtp.log"
    path.write_text("old\nlast\n")
    ticks = []

    def tick(_):
        if not ticks:
            with path.open("a") as output:
                output.write("appended\n")
        elif len(ticks) == 1:
            path.rename(logs / "smtp.log.1")
            path.write_text("rotated\n")
        else:
            raise KeyboardInterrupt
        ticks.append(True)

    monkeypatch.setattr("network_monitor.lab.command.time.sleep", tick)
    assert read_logs(tmp_path, "smtp", 1, True) == 130
    output = capsys.readouterr().out
    assert output.splitlines() == ["[smtp] last", "[smtp] appended", "[smtp] rotated"]
