"""Evidence completeness and rendering for controlled and operational laboratories."""

import hashlib
import html
import json
import platform
import statistics
import subprocess
import sys
from datetime import datetime, timezone
from importlib.metadata import PackageNotFoundError, version

TITLES = {
    1: "Conexiones simultáneas",
    2: "Múltiples solicitudes en una conexión",
    3: "Monitoreo simultáneo",
    4: "Generación concurrente de incidentes",
    5: "Notificaciones SMTP",
    6: "Transferencia FTP de reportes",
    7: "Resolución DNS",
    8: "Desconexión inesperada durante monitoreo",
    9: "Consistencia bajo accesos concurrentes",
    10: "Comparación de modalidades",
}
BACKENDS = ("controlled", "python")
MODES = ("threaded", "select")
CHECKS = ("persistence_restart", "limits_cleanup")


def passed(record):
    return record["status"] == "passed" and all(
        record.get("phases", {}).get(phase) == "passed" for phase in ("setup", "call", "teardown")
    )


def coverage(records):
    expected = {
        (backend, scenario, mode) for backend in BACKENDS for scenario in TITLES for mode in MODES
    }
    observed = {
        (
            row["observations"].get("backend"),
            row["observations"].get("scenario"),
            row["observations"].get("mode"),
        )
        for row in records
        if passed(row)
    }
    extra_expected = {(name, mode) for name in CHECKS for mode in MODES}
    extra_observed = {
        (row["observations"].get("check"), row["observations"].get("mode"))
        for row in records
        if passed(row) and row["observations"].get("backend") == "python"
    }
    return {
        "expected_scenarios": len(expected),
        "passed_scenarios": len(expected & observed),
        "expected_operational_checks": len(extra_expected),
        "passed_operational_checks": len(extra_expected & extra_observed),
        "missing_scenarios": sorted(expected - observed),
        "missing_operational_checks": sorted(extra_expected - extra_observed),
    }


def comparisons(records):
    result = {}
    for backend in BACKENDS:
        result[backend] = {}
        for mode in MODES:
            samples = [
                sample
                for row in records
                if passed(row)
                and row["observations"].get("backend") == backend
                and row["observations"].get("mode") == mode
                and row["observations"].get("scenario") == 10
                for sample in row["observations"].get("measurements", [])
            ]
            result[backend][mode] = {}
            for clients in (1, 10):
                selected = [row for row in samples if row["clients"] == clients]
                if selected:
                    result[backend][mode][str(clients)] = {
                        "samples": len(selected),
                        "median_wall_seconds": statistics.median(
                            row["wall_seconds"] for row in selected
                        ),
                        "median_cpu_seconds": statistics.median(
                            row["cpu_seconds"] for row in selected
                        ),
                        "max_process_threads": max(row["peak_process_threads"] for row in selected),
                    }
    return result


def source_metadata(root):
    try:
        commit = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=root, stderr=subprocess.DEVNULL, text=True
        ).strip()
        dirty = bool(
            subprocess.check_output(
                ["git", "status", "--porcelain"], cwd=root, text=True, stderr=subprocess.DEVNULL
            ).strip()
        )
    except (OSError, subprocess.CalledProcessError):
        commit, dirty = None, None
    paths = [
        path for path in (root / "src").rglob("*") if path.suffix in {".py", ".html", ".css", ".js"}
    ]
    paths += list((root / "tests").rglob("*.py")) + list((root / "scripts").rglob("*.sh"))
    paths += list((root / "scripts").rglob("*.py"))
    paths += [root / "pyproject.toml", root / ".env.example", root / ".gitignore"]
    packages = {}
    for name in ("pytest", "dnspython", "pysnmp", "aiosmtpd", "psutil"):
        try:
            packages[name] = version(name)
        except PackageNotFoundError:
            packages[name] = None
    return {
        "source_revision": {"commit": commit, "working_tree_dirty": dirty},
        "source_files_sha256": {
            str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(paths)
        },
        "dependencies": packages,
        "source_pdf_sha256": hashlib.sha256((root / "PROYECTO FINAL.pdf").read_bytes()).hexdigest(),
    }


def build_result(records, exitstatus, root):
    counts = coverage(records)
    complete = (
        exitstatus == 0
        and not counts["missing_scenarios"]
        and not counts["missing_operational_checks"]
        and all(passed(row) for row in records)
    )
    by_backend = comparisons(records)
    return {
        "schema_version": 2,
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": "passed" if complete else "incomplete_or_failed",
        "pytest_exit_code": int(exitstatus),
        "coverage": counts,
        "python": sys.version,
        "platform": platform.platform(),
        **source_metadata(root),
        "scope": "Diez escenarios por modalidad: entorno controlado y supervisor Python operativo.",
        "backend_descriptions": {
            "controlled": "Fixtures con datos controlados y tráfico TCP/UDP real.",
            "python": "Supervisor y servicios del paquete; métricas reales del anfitrión.",
        },
        "limitations": [
            "Ejecución local; no acredita rendimiento productivo ni varios equipos físicos.",
            "CPU e hilos miden HTTP y clientes. Los servicios supervisados están en otro proceso; "
            "los controlados están en el mismo proceso. Comparar modos dentro del mismo entorno.",
            "Las caídas usan un relay SNMP que descarta datagramas; "
            "no se modifican interfaces del equipo.",
            "El agente conserva estados reales up/abnormal; "
            "no reemplaza métricas para forzar resultados.",
            "SERVFAIL, timeout DNS y truncamiento se cubren en el entorno controlado; "
            "el operativo comprueba A/AAAA/MX, TCP, NXDOMAIN, NODATA y REFUSED.",
            "Se conservan EML, sobres, reportes y registros; no se capturan paquetes PCAP.",
            "Otras combinaciones de SO/Python quedan pendientes de validar.",
        ],
        "scenarios": {str(key): title for key, title in TITLES.items()},
        "tests": records,
        "comparison_backend": "python",
        "comparison": by_backend["python"],
        "comparison_by_backend": by_backend,
    }


def write_report(directory, result):
    # The repository ignores *.log; bundled protocol logs must survive a fresh clone.
    (directory / ".gitignore").write_text("!**/*.log\n", encoding="utf-8")
    (directory / "evidence.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    escape = html.escape
    rows = "".join(
        f"<tr><td>{escape(row['observations'].get('backend', '?'))}</td>"
        f"<td>{escape(row['observations'].get('mode', '?'))}</td>"
        f"<td>{escape(row['test'])}</td><td>{escape(row['status'])}</td>"
        f"<td>{row['seconds']:.3f}</td></tr>"
        for row in result["tests"]
    )
    measurements = "".join(
        f"<tr><td>{backend}</td><td>{mode}</td><td>{clients}</td>"
        f"<td>{sample['samples']}</td><td>{sample['median_wall_seconds'] * 1000:.3f}</td>"
        f"<td>{sample['median_cpu_seconds'] * 1000:.3f}</td>"
        f"<td>{sample['max_process_threads']}</td></tr>"
        for backend, modes in result["comparison_by_backend"].items()
        for mode, counts in modes.items()
        for clients, sample in counts.items()
    )
    files = sorted(
        path
        for path in directory.rglob("*")
        if path.is_file()
        and path.name not in {"index.html", "manifest.json", "evidence.json", ".gitignore"}
    )
    links = "".join(
        f'<li><a href="{escape(path.relative_to(directory).as_posix(), quote=True)}">'
        f"{escape(path.relative_to(directory).as_posix())}</a></li>"
        for path in files
    )
    report = (
        '<!doctype html><html lang="es"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        "<title>Aceptación del laboratorio Python</title>"
        "<style>body{font:16px system-ui;max-width:1200px;margin:2rem auto;padding:1rem}"
        "table{border-collapse:collapse;width:100%;font-size:14px}"
        "td,th{padding:.5rem;border:1px solid #aaa}"
        ".scroll{overflow:auto}td{overflow-wrap:anywhere}pre{white-space:pre-wrap}</style>"
        "<h1>Aceptación del laboratorio Python</h1>"
        f"<p>Resultado: <strong>{escape(result['status'])}</strong>. "
        f"{escape(result['created_at_utc'])}</p>"
        f"<p>{escape(result['scope'])}</p><p>"
        f"Escenarios aprobados: {result['coverage']['passed_scenarios']}/40; "
        f"reinicio y límites: {result['coverage']['passed_operational_checks']}/4.</p>"
        '<p><a href="evidence.json">Datos, huellas del código y observaciones</a> · '
        '<a href="manifest.json">Manifiesto SHA-256</a></p>'
        "<h2>Comparación de modalidades</h2><p>Tres repeticiones, 20 solicitudes por conexión. "
        "CPU/hilos corresponden a HTTP y clientes. "
        "Los servicios operativos están en otro proceso. "
        "Estas muestras locales no establecen un ganador general.</p>"
        '<div class="scroll"><table><tr><th>Entorno</th><th>Modo</th>'
        "<th>Clientes</th><th>Muestras</th>"
        "<th>Mediana real (ms)</th><th>Mediana CPU (ms)</th><th>Máximo hilos</th></tr>"
        + measurements
        + "</table></div><h2>Resultados por caso</h2>"
        '<div class="scroll"><table><tr><th>Entorno</th><th>Modo</th><th>Caso</th><th>Estado</th>'
        "<th>Segundos con preparación/cierre</th></tr>" + rows + "</table></div>"
        "<h2>Alcance y límites</h2><ul>"
        + "".join(f"<li>{escape(value)}</li>" for value in result["limitations"])
        + "</ul><h2>Archivos conservados</h2><ul>"
        + links
        + "</ul></html>"
    )
    (directory / "index.html").write_text(report, encoding="utf-8")
    manifest = {
        path.relative_to(directory).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(directory.rglob("*"))
        if path.is_file() and path != directory / "manifest.json"
    }
    (directory / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
