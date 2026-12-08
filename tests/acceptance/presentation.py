"""Reports for selected presentation cases, separate from full acceptance evidence."""

import hashlib
import html
import json
from datetime import datetime, timezone
from urllib.parse import quote

from .reporting import comparisons, passed, source_metadata


def describe(data):
    lines = []
    if sample := data.get("measurement"):
        lines.append(
            f"Clientes: {sample['clients']}; respuestas: {sample['successful_responses']}; "
            f"solicitudes por conexión: {sample['requests_per_connection']}."
        )
        same = all(row["same_socket"] for row in sample["connections"])
        lines.append(f"Mismo socket por cliente: {'sí' if same else 'no'}.")
    if (activity := data.get("monitoring_activity")) and activity["peak_active"]:
        lines.append(f"Máximo de consultas SNMP solapadas: {activity['peak_active']}.")
    for sample in data.get("measurements", []):
        lines.append(
            f"Clientes: {sample['clients']}; respuestas: {sample['successful_responses']}; "
            f"tiempo: {sample['wall_seconds'] * 1000:.3f} ms; "
            f"CPU: {sample['cpu_seconds'] * 1000:.3f} ms; "
            f"máximo hilos: {sample['peak_process_threads']}."
        )
    for field, label in (("results", "Resultados"), ("incidents", "Incidentes")):
        if isinstance(data.get(field), list):
            lines.append(f"{label} registrados: {len(data[field])}.")
    if messages := data.get("messages"):
        lines.extend("Correo: " + row["subject"] for row in messages)
    if report := data.get("report"):
        if isinstance(report, dict):
            lines.append(f"Reporte {report['status']}; SHA-256: {report['sha256']}.")
    if answers := data.get("answers"):
        lines.extend(f"DNS {row['record_type']} {row['name']}: {row['values']}" for row in answers)
    if errors := data.get("errors"):
        lines.extend(f"Error DNS esperado: {row['name']} → {row['code']}." for row in errors)
    if "health_after_disconnect" in data:
        lines.append(f"HTTP tras desconexión: {data['health_after_disconnect']}.")
    if receipts := data.get("receipts"):
        lines.append(
            f"{len(receipts)} escrituras concurrentes; "
            f"{sum(not row['duplicate'] for row in receipts)} observación nueva."
        )
    if files := data.get("persisted_files"):
        lines.append(f"Archivos conservados y verificados tras reiniciar: {len(files)}.")
    for field in ("ftp_size_rejected", "smtp_size_rejected", "smtp_connection_limit"):
        if field in data:
            lines.append(f"{field}: respuesta esperada {data[field]}.")
    return lines


def build_presentation(records, exitstatus, expected, root):
    expected, observed = set(expected), {row["test"] for row in records}
    success = (
        exitstatus == 0
        and bool(expected)
        and observed == expected
        and all(passed(row) for row in records)
    )
    return {
        "schema_version": 1,
        "scope": "selected_presentation_cases",
        "full_acceptance": False,
        "status": "passed" if success else "incomplete_or_failed",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "pytest_exit_code": int(exitstatus),
        "expected_cases": len(expected),
        "passed_cases": sum(passed(row) for row in records),
        "missing_cases": sorted(expected - observed),
        "comparison_by_backend": comparisons(records),
        **source_metadata(root),
        "tests": [{**row, "summary": describe(row["observations"])} for row in records],
    }


def write_presentation(directory, result):
    (directory / "presentation.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    escape = html.escape
    sections = []
    for row in result["tests"]:
        data = row["observations"]
        sections.append(
            f"<section><h2>{escape(row['test'])}</h2>"
            f"<p>{escape(row['status'])} · {row['seconds']:.3f} s · "
            f"{escape(data.get('backend', '?'))} · {escape(data.get('mode', '?'))}</p><ul>"
            + "".join(f"<li>{escape(line)}</li>" for line in row["summary"])
            + "</ul><details><summary>Observaciones y fases</summary><pre>"
            + escape(json.dumps(row, ensure_ascii=False, indent=2))
            + "</pre></details></section>"
        )
    comparisons_html = []
    for backend, modes in result["comparison_by_backend"].items():
        for mode, samples in modes.items():
            for clients, sample in samples.items():
                comparisons_html.append(
                    f"<tr><td>{escape(backend)}</td><td>{escape(mode)}</td>"
                    f"<td>{escape(clients)}</td><td>{sample['samples']}</td>"
                    f"<td>{sample['median_wall_seconds'] * 1000:.3f}</td>"
                    f"<td>{sample['median_cpu_seconds'] * 1000:.3f}</td>"
                    f"<td>{sample['max_process_threads']}</td></tr>"
                )
    files = [
        path
        for path in sorted(directory.rglob("*"))
        if path.is_file() and path.name not in {"index.html", "manifest.json"}
    ]
    links = "".join(
        f'<li><a href="{quote(path.relative_to(directory).as_posix())}">'
        f"{escape(path.relative_to(directory).as_posix())}</a></li>"
        for path in files
    )
    document = (
        '<!doctype html><html lang="es"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        "<title>Escenarios de exposición</title><style>"
        "body{font:16px system-ui;max-width:1100px;margin:2rem auto;padding:1rem}"
        "pre{white-space:pre-wrap;overflow-wrap:anywhere}section{border-top:1px solid #aaa}"
        "table{border-collapse:collapse}td,th{border:1px solid #aaa;padding:.5rem}"
        "</style><h1>Escenarios de exposición</h1>"
        f"<p>Resultado: <strong>{escape(result['status'])}</strong>. "
        f"Casos aprobados: {result['passed_cases']}/{result['expected_cases']}.</p>"
        "<p>Esta ejecución acredita únicamente los casos seleccionados. "
        "No sustituye la aceptación completa de 40 escenarios y 4 comprobaciones.</p>"
        '<p><a href="presentation.json">Datos y huellas del código</a> · '
        '<a href="manifest.json">Manifiesto SHA-256</a></p>'
    )
    if comparisons_html:
        document += (
            "<h2>Comparación local</h2><p>Tres muestras por modo y número de clientes; "
            "20 solicitudes por conexión. CPU/hilos: proceso de HTTP y clientes; "
            "no establece un ganador general ni capacidad productiva.</p>"
            "<table><tr><th>Entorno</th><th>Modo</th><th>Clientes</th><th>Muestras</th>"
            "<th>Mediana real (ms)</th><th>Mediana CPU (ms)</th><th>Máximo hilos</th></tr>"
            + "".join(comparisons_html)
            + "</table>"
        )
    document += "".join(sections) + "<h2>Archivos conservados</h2><ul>" + links + "</ul></html>"
    (directory / "index.html").write_text(document, encoding="utf-8")
    manifest = {
        path.relative_to(directory).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(directory.rglob("*"))
        if path.is_file() and path.name != "manifest.json"
    }
    (directory / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
