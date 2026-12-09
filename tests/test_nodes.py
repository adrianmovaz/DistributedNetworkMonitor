"""Registro de nodos, arranque portátil y agente SNMP por sockets reales."""

import importlib.util
import json
import socket
import threading
from pathlib import Path

import pytest

from network_monitor.agent import (
    AgentSettings,
    Registrar,
    RegistrationError,
    default_name,
    local_address,
    parse_args,
    parse_server,
    register,
)
from network_monitor.config import Settings, SNMPSettings
from network_monitor.runtime import create_server
from network_monitor.storage import DeviceRegistry
from network_monitor.web.http import Application, Request

LOOPBACK = socket.gethostbyname("localhost")


@pytest.fixture
def registry():
    instance = DeviceRegistry(":memory:")
    try:
        yield instance
    finally:
        instance.close()


@pytest.fixture(params=["threaded", "select"])
def server(request, tmp_path):
    with create_server(Settings(port=0, mode=request.param, database=str(tmp_path / "db"))) as srv:
        thread = threading.Thread(target=srv.serve_forever)
        thread.start()
        try:
            yield srv
        finally:
            srv.stop()
            thread.join(5)
            assert not thread.is_alive()


def test_upsert_preserves_state_and_identity(registry):
    first, created = registry.register_node("pc", LOOPBACK, 1161)
    assert created
    with registry._lock, registry._db:
        registry._db.execute("UPDATE devices SET status = 'up' WHERE id = ?", (first["id"],))
    updated, created = registry.register_node("pc", "::1", 1162)
    assert not created
    assert updated["id"] == first["id"]
    assert (updated["host"], updated["snmp_port"], updated["status"]) == ("::1", 1162, "up")
    assert registry.list_devices() == [updated]


def request(app, data, method="POST"):
    raw = app.handle(Request(method, "/nodes", json.dumps(data).encode(), False))
    headers, body = raw.split(b"\r\n\r\n", 1)
    return int(headers.split()[1]), json.loads(body), headers


def test_application_upsert(registry):
    app = Application(registry)
    data = dict(name="pc", host=LOOPBACK, snmp_port=1161)
    status, first, headers = request(app, data)
    assert status == 201 and first["created"]
    assert f"Location: /devices/{first['id']}".encode() in headers
    status, second, _ = request(app, {**data, "snmp_port": 1162})
    assert status == 200 and not second["created"] and first["id"] == second["id"]


@pytest.mark.parametrize(
    "change",
    [
        {"host": "invalid"},
        {"snmp_port": None},
        {"snmp_port": 70000},
        {"name": ""},
        {"extra": 1},
        {"snmp_port": True},
    ],
)
def test_application_rejects_invalid(registry, change):
    data = dict(name="pc", host=LOOPBACK, snmp_port=1161)
    assert request(Application(registry), {**data, **change})[0] == 400


def test_missing_port_and_methods(registry):
    app = Application(registry)
    assert request(app, dict(name="pc", host=LOOPBACK))[0] == 400
    for method in ("GET", "PUT", "DELETE"):
        status, _, headers = request(app, {}, method)
        assert status == 405 and b"Allow: POST\r\n" in headers + b"\r\n"


def test_register_real_server(server):
    first = register(*server.address, "pc", LOOPBACK, 1161)
    updated = register(*server.address, "pc", LOOPBACK, 1162)
    assert first["created"] and not updated["created"]
    assert first["id"] == updated["id"]
    with pytest.raises(RegistrationError, match="Solicitud inválida"):
        register(*server.address, "bad", "invalid", 1161)


def test_registrar_stops(server):
    registrar = Registrar(*server.address, "pc", 1161, refresh=5)
    registrar.start()
    try:
        assert registrar.registered.wait(5)
    finally:
        registrar.stop()
    assert not registrar.is_alive()


def test_registrar_unreachable():
    with socket.socket() as closed:
        closed.bind((LOOPBACK, 0))
        address = closed.getsockname()
    stopping = threading.Event()
    registrar = Registrar(*address, "pc", 1161, stopping=stopping)
    registrar.start()
    assert not registrar.registered.wait(0.1)
    stopping.set()
    registrar.join(5)
    assert not registrar.is_alive()


@pytest.mark.parametrize(
    "text,expected",
    [
        (LOOPBACK, (LOOPBACK, 8080)),
        (f"http://{LOOPBACK}:9000/", (LOOPBACK, 9000)),
        ("[::1]:8081", ("::1", 8081)),
    ],
)
def test_parse_server(text, expected):
    assert parse_server(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "",
        ":8080",
        f"{LOOPBACK}:0",
        f"{LOOPBACK}/ruta",
        f"{LOOPBACK}:",
        "localhost",
        "https://example.test",
    ],
)
def test_invalid_server(text):
    with pytest.raises(ValueError):
        parse_server(text)


@pytest.mark.parametrize(
    "args",
    [
        ["--port", "0"],
        ["--refresh", "4"],
        ["--refresh", "3601"],
        ["--bind", "bad"],
        ["--name", " "],
        ["--community", ""],
    ],
)
def test_invalid_arguments(args):
    with pytest.raises(SystemExit) as exc:
        parse_args(args)
    assert exc.value.code == 2


def test_identity_and_address():
    assert default_name().startswith("nodo-")
    assert default_name() == default_name()
    assert local_address(LOOPBACK, 8080) == LOOPBACK


@pytest.fixture
def bootstrap():
    path = Path(__file__).parents[1] / "scripts" / "nodo.py"
    spec = importlib.util.spec_from_file_location("nodo_bootstrap", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    "wheel,system,machine,version,expected",
    [
        ("pyasn1-0.6-py3-none-any.whl", "linux", "x86_64", (3, 10), True),
        ("python_dotenv-1.0-py3-none-any.whl", "win32", "AMD64", (3, 12), True),
        ("psutil-7.0-cp36-abi3-manylinux2014_x86_64.whl", "linux", "amd64", (3, 10), True),
        ("psutil-7.0-cp36-abi3-win_amd64.whl", "win32", "x86_64", (3, 10), True),
        ("psutil-7.0-cp36-abi3-manylinux2014_aarch64.whl", "linux", "arm64", (3, 12), True),
        ("psutil-7.0-cp36-abi3-manylinux2014_aarch64.whl", "linux", "amd64", (3, 12), False),
        ("psutil-7.0-cp36-abi3-musllinux_1_2_x86_64.whl", "linux", "x86_64", (3, 12), False),
        ("psutil-7.0-cp312-cp312-win_amd64.whl", "win32", "AMD64", (3, 10), False),
        ("psutil-7.0-cp310-cp310-win_amd64.whl", "win32", "AMD64", (3, 10), True),
        ("psutil-7.0-cp312-abi3-win_amd64.whl", "win32", "AMD64", (3, 10), False),
        ("psutil-7.0-cp310-cp310-win_amd64.whl", "linux", "AMD64", (3, 10), False),
        ("psutil-7.0-cp36-abi3-macosx_11_0_arm64.whl", "darwin", "aarch64", (3, 12), True),
    ],
)
def test_wheel_compatibility(bootstrap, wheel, system, machine, version, expected):
    assert (
        bootstrap.compatible_wheel(wheel, system=system, machine=machine, version=version)
        is expected
    )


def test_bootstrap_extract_and_reuse(bootstrap, tmp_path):
    import zipfile

    wheels = tmp_path / "wheels"
    wheels.mkdir()
    for name, module in bootstrap.REQUIRED.items():
        wheel = wheels / f"{name.replace('-', '_')}-1.0-py3-none-any.whl"
        with zipfile.ZipFile(wheel, "w") as archive:
            archive.writestr(f"{module}/__init__.py", "")
    destination = bootstrap.prepare(tmp_path)
    assert (destination / ".complete").is_file()
    assert (destination / "psutil" / "__init__.py").is_file()
    marker_time = (destination / ".complete").stat().st_mtime_ns
    assert bootstrap.prepare(tmp_path) == destination
    assert (destination / ".complete").stat().st_mtime_ns == marker_time


def test_snmp_real_node():
    from network_monitor.lab.snmp import SNMPService
    from network_monitor.protocols.snmp import SNMPClient

    service = SNMPService(AgentSettings(snmp_port=0), host="0.0.0.0", system_name="nodo-prueba")
    service.start()
    try:
        result = SNMPClient(SNMPSettings()).poll(LOOPBACK, service.address[1])
        assert result.system["name"].value == "nodo-prueba"
        assert result.system["location"].value == "Laboratorio Python en el equipo anfitrión"
    finally:
        service.stop()


def test_registration_refreshes_address(monkeypatch):
    import network_monitor.agent as agent

    addresses = iter([LOOPBACK, "::1"])
    calls = []
    changed = threading.Event()

    def capture(*args):
        calls.append(args)
        if len(calls) == 2:
            changed.set()
        return {"created": len(calls) == 1}

    monkeypatch.setattr(agent, "local_address", lambda *_: next(addresses))
    monkeypatch.setattr(agent, "register", capture)
    registrar = Registrar(LOOPBACK, 8080, "pc", 1161, refresh=0.05)
    registrar.start()
    try:
        assert changed.wait(3)
    finally:
        registrar.stop()
    assert [call[3] for call in calls] == [LOOPBACK, "::1"]


def test_busy_snmp_port_exits_cleanly():
    import os
    import subprocess
    import sys

    root = Path(__file__).parents[1]
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as busy:
        busy.bind((LOOPBACK, 0))
        result = subprocess.run(
            [
                sys.executable,
                str(root / "scripts/nodo.py"),
                "--bind",
                LOOPBACK,
                "--port",
                str(busy.getsockname()[1]),
            ],
            capture_output=True,
            text=True,
            timeout=20,
            env={**os.environ, "PYTHONPATH": str(root / "src")},
        )
    assert result.returncode == 1
    assert "puerto ocupado" in result.stderr
    assert "Traceback" not in result.stderr


def test_usb_downloads_each_platform_separately(tmp_path):
    import os
    import subprocess

    root = tmp_path / "copia con espacios"
    scripts = root / "scripts"
    (scripts / "lib").mkdir(parents=True)
    source = Path(__file__).parents[1] / "scripts"
    for relative in ("lib/common.sh", "preparar_usb.sh"):
        (scripts / relative).write_bytes((source / relative).read_bytes())
    interpreter = root / ".venv/bin/python"
    interpreter.parent.mkdir(parents=True)
    interpreter.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> "$USB_TEST_CALLS"\n')
    interpreter.chmod(0o755)
    calls = tmp_path / "calls"
    result = subprocess.run(
        ["bash", str(scripts / "preparar_usb.sh")],
        capture_output=True,
        text=True,
        env={**os.environ, "USB_TEST_CALLS": str(calls)},
        timeout=10,
    )
    assert result.returncode == 0, result.stderr
    lines = calls.read_text().splitlines()
    assert len(lines) == 2
    assert "--platform manylinux2014_x86_64" in lines[0]
    assert "--platform win_amd64" in lines[1]
    assert all(line.count("--platform") == 1 for line in lines)
    assert "IP_DEL_SERVIDOR" in result.stdout


def test_node_process_down_recovered_and_mail(tmp_path):
    import os
    import subprocess
    import sys
    import time
    from dataclasses import replace

    from network_monitor.lab.config import LabSettings
    from network_monitor.lab.runtime import Laboratory

    root = Path(__file__).parents[1]
    lab_settings = LabSettings(
        directory=tmp_path / "lab",
        dns_port=0,
        snmp_port=0,
        smtp_port=0,
        ftp_port=0,
        passive_start=0,
        passive_end=0,
    )
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as available:
        available.bind((LOOPBACK, 0))
        node_port = available.getsockname()[1]
    with Laboratory(lab_settings) as lab:
        settings = replace(
            lab.clients,
            host="0.0.0.0",
            port=0,
            database=str(tmp_path / "db"),
            reports=replace(lab.clients.reports, directory=str(tmp_path / "reports")),
            snmp=replace(lab.clients.snmp, timeout=0.2, retries=0, poll_timeout=5),
        )
        with create_server(settings) as srv:
            thread = threading.Thread(target=srv.serve_forever)
            thread.start()
            log = tmp_path / "nodo.log"
            command = [
                sys.executable,
                str(root / "scripts/nodo.py"),
                "--server",
                f"{LOOPBACK}:{srv.address[1]}",
                "--name",
                "pc01",
                "--port",
                str(node_port),
            ]
            registry = srv.application.registry

            def launch():
                with log.open("a") as output:
                    return subprocess.Popen(
                        command,
                        stdout=output,
                        stderr=output,
                        env={**os.environ, "PYTHONPATH": str(root / "src")},
                    )

            def wait_for(predicate):
                deadline = time.monotonic() + 10
                while time.monotonic() < deadline:
                    if predicate():
                        return
                    time.sleep(0.05)
                pytest.fail(log.read_text())

            process = launch()
            try:
                wait_for(lambda: registry.list_devices())
                device = registry.list_devices()[0]
                assert device["snmp_port"] == node_port
                receipt = srv.coordinator.submit(device["id"]).future.result(10)
                assert receipt["storage"]["device_status"] == "up"
                process.terminate()
                assert process.wait(10) == 0
                receipt = srv.coordinator.submit(device["id"]).future.result(10)
                assert receipt["storage"]["device_status"] == "down"
                process = launch()
                wait_for(lambda: "actualizado" in log.read_text())
                receipt = srv.coordinator.submit(device["id"]).future.result(10)
                assert receipt["storage"]["device_status"] == "up"
                assert len(registry.list_devices()) == 1
                assert [row["event_type"] for row in registry.monitoring.list_incidents()] == [
                    "recovered",
                    "down",
                ]
                wait_for(
                    lambda: len(list((lab_settings.directory / "mail").glob("*/message.eml"))) >= 2
                )
            finally:
                if process.poll() is None:
                    process.terminate()
                    process.wait(10)
                srv.stop()
                thread.join(5)
                assert not thread.is_alive()
