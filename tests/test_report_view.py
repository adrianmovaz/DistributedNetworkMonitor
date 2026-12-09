"""Readable reports use verified saved bytes and escape every displayed network value."""

import base64
import hashlib
import json
from html import escape
from html.parser import HTMLParser
from pathlib import Path

import pytest

from network_monitor.config import ReportSettings, Settings
from network_monitor.protocols.ftp import TransferReceipt
from network_monitor.reports.service import ReportService
from network_monitor.storage import DeviceRegistry, Observation
from network_monitor.web import report_view
from network_monitor.web.http import Application, Request

MALICIOUS = '<script>alert("equipo")</script> & <img src=x onerror="alert(1)">'


class ParsedPage(HTMLParser):
    def __init__(self, content):
        super().__init__(convert_charrefs=True)
        self.tags = []
        self.text = []
        self.feed(content)

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))

    def handle_data(self, data):
        self.text.append(data)


class VerifiedFTP:
    def upload_verified(self, remote_path, raw):
        return TransferReceipt(remote_path, len(raw), hashlib.sha256(raw).hexdigest(), True)


@pytest.fixture
def case(tmp_path):
    registry = DeviceRegistry(":memory:")
    settings = Settings(reports=ReportSettings(directory=str(tmp_path / "reports")))
    device = registry.add_device(MALICIOUS, "pc-01.monitor.test", 1161)
    registry.monitoring.record(
        Observation(
            device_id=device["id"],
            outcome="down",
            observed_at="2026-12-09T18:35:00+00:00",
            error={"code": "timeout", "message": MALICIOUS},
            resolved_address="10.100.1.21",
            port=1161,
        )
    )
    service = ReportService(registry.reports, settings, ftp_client=VerifiedFTP())
    app = Application(registry)
    report_id = registry.reports.list()[0]["id"]
    try:
        yield registry, service, app, report_id
    finally:
        registry.close()


def call(app, report_id, suffix="view", method="GET"):
    raw = app.handle(Request(method, f"/reports/{report_id}/{suffix}", b"", False))
    head, body = raw.split(b"\r\n\r\n", 1)
    lines = head.decode("ascii").split("\r\n")
    return int(lines[0].split()[1]), dict(line.split(": ", 1) for line in lines[1:]), body


def test_verified_view_preserves_official_bytes_and_escapes_html(case):
    registry, service, app, report_id = case
    service.deliver_one()
    before = registry.reports.content(report_id)
    official = before["content"].encode()
    report = registry.reports.get(report_id)
    file_path = Path(service.settings.reports.directory) / report["filename"]
    file_path.unlink()
    with registry._db:
        registry._db.execute("UPDATE devices SET name='Nombre nuevo',host='192.0.2.10'")
        registry._db.execute("UPDATE monitoring_results SET data='{}',error=NULL")
    status, headers, body = call(app, report_id)
    assert status == 200
    assert headers["Content-Type"] == "text/html; charset=utf-8"
    assert headers["Cache-Control"] == "no-store"
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["Referrer-Policy"] == "same-origin"
    assert int(headers["Content-Length"]) == len(body)
    text = body.decode()
    parsed = ParsedPage(text)
    assert MALICIOUS in "".join(parsed.text)
    assert MALICIOUS not in text and escape(MALICIOUS, quote=True) in text
    assert "Nombre nuevo" not in text and "192.0.2.10" not in text
    assert "pc-01.monitor.test" in text and "10.100.1.21" in text
    assert "Sin monitoreo previo" in text and "Sin respuesta" in text
    assert "no confirma por sí solo" in text
    assert "Entrega verificada por FTP" in text
    assert before["sha256"] in text and report_id in text
    assert 'datetime="2026-12-09T18:35:00+00:00"' in text
    assert "09/12/2026 18:35:00 UTC" in text
    assert "@media print" in text and "@page" in text
    assert not any(tag in {"img", "iframe", "link", "object"} for tag, _ in parsed.tags)
    assert not any(key.startswith("on") for _, attrs in parsed.tags for key in attrs)
    scripts = [attrs for tag, attrs in parsed.tags if tag == "script"]
    assert scripts == [{}]
    digest = base64.b64encode(hashlib.sha256(report_view.SCRIPT.encode()).digest()).decode()
    assert f"script-src 'sha256-{digest}'" in headers["Content-Security-Policy"]
    assert "default-src 'none'" in headers["Content-Security-Policy"]
    assert "frame-ancestors 'none'" in headers["Content-Security-Policy"]
    assert registry.reports.content(report_id) == before
    assert not file_path.exists()
    status, headers, downloaded = call(app, report_id, "download")
    assert status == 200 and "attachment" in headers["Content-Disposition"]
    assert downloaded == official
    assert hashlib.sha256(downloaded).hexdigest() == before["sha256"]


def test_missing_pending_and_unverified_reports_have_clear_html_errors(case, monkeypatch):
    registry, service, app, report_id = case
    status, headers, body = call(app, "missing")
    assert status == 404 and b"no existe" in body
    assert headers["Content-Type"].startswith("text/html")
    status, _, body = call(app, report_id)
    assert status == 409 and "aún no se ha generado" in body.decode()
    service.deliver_one()
    with registry._db:
        registry._db.execute("UPDATE reports SET content=?", (MALICIOUS,))

    def must_not_render(*_):
        pytest.fail("No se debe mostrar contenido sin verificar")

    monkeypatch.setattr(report_view, "render", must_not_render)
    status, headers, body = call(app, report_id)
    assert status == 409 and "integridad" in body.decode()
    assert "SHA-256" in body.decode() and MALICIOUS.encode() not in body
    assert "Content-Security-Policy" in headers


@pytest.mark.parametrize("content", ["{invalid", "[]", "null"])
def test_invalid_document_with_matching_hash_is_rejected(case, content):
    registry, service, app, report_id = case
    service.deliver_one()
    with registry._db:
        registry._db.execute(
            "UPDATE reports SET content=?,sha256=?",
            (content, hashlib.sha256(content.encode()).hexdigest()),
        )
    status, _, body = call(app, report_id)
    assert status == 409 and "formato de reporte válido" in body.decode()


@pytest.mark.parametrize(
    "document",
    [
        {},
        {"incident": None, "monitoring_result": []},
        {
            "incident": {"observed_at": "bad", "event_type": []},
            "monitoring_result": {"data": {"interfaces": {"1": None}}},
        },
        {
            "incident": {"observed_at": "2026-12-09T18:35:00"},
            "monitoring_result": {"error": None, "data": {"system": {"name": "bad"}}},
        },
    ],
)
def test_missing_and_unexpected_optional_fields_do_not_break_view(case, document):
    registry, service, app, report_id = case
    service.deliver_one()
    content = json.dumps(document)
    with registry._db:
        registry._db.execute(
            "UPDATE reports SET content=?,sha256=?",
            (content, hashlib.sha256(content.encode()).hexdigest()),
        )
    status, _, body = call(app, report_id)
    assert status == 200
    assert "No disponible" in body.decode() and "Fecha no disponible" in body.decode()


def test_interfaces_counters_and_delivery_failure_are_readable_and_escaped():
    def value(item):
        return {"value": item, "syntax": "OctetString", "oid": "1.2.3"}

    document = {
        "incident": {"event_type": "abnormal"},
        "monitoring_result": {
            "data": {
                "system": {"description": value(MALICIOUS)},
                "interfaces": {
                    MALICIOUS: {
                        "description": value(MALICIOUS),
                        "admin_status": value(1),
                        "oper_status": value(2),
                        "in_octets": value(2**64 - 1),
                        "out_errors": value(0),
                    }
                },
                "anomalies": [
                    {"code": "interface_down", "interface_index": MALICIOUS},
                    {"code": "other", "message": MALICIOUS},
                ],
            }
        },
    }
    report = {
        "id": "report",
        "status": "failed",
        "remote_path": MALICIOUS,
        "ftp_host": MALICIOUS,
        "last_error": {"message": MALICIOUS},
    }
    text = report_view.render(document, report).decode()
    parsed = ParsedPage(text)
    assert MALICIOUS in "".join(parsed.text) and MALICIOUS not in text
    assert "Habilitada" in text and "Inactiva" in text
    assert "pero no está operativa" in text
    assert str(2**64 - 1) in text
    assert "Entrega fallida" in text and "acumulados" in text
    assert "Entrega verificada" not in text


def test_view_is_get_only_and_dashboard_keeps_existing_actions(case):
    _, _, app, report_id = case
    status, headers, _ = call(app, report_id, method="POST")
    assert status == 405 and headers["Allow"] == "GET"
    script = app.assets["/assets/app.js"][0].decode()
    for text in ("Vista legible", 'action("Detalle","report"', "/download", "/view"):
        assert text in script
