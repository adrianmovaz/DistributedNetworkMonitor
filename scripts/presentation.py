#!/usr/bin/env python3
"""Run an ordered presentation using the project's actual acceptance scenarios."""

import argparse
import importlib
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCENARIOS = {
    "01": ("HTTP: 10 clientes y 20 solicitudes por conexión", (1, 2)),
    "02": ("DNS: registros y errores", (7,)),
    "03": ("SNMP: cuatro monitoreos simultáneos", (3,)),
    "04": ("Incidentes: cuatro caídas concurrentes", (4,)),
    "05": ("SMTP local: caída, recuperación y reportes", (5,)),
    "06": ("FTP: transferencia e integridad del reporte", (6,)),
    "07": ("Desconexión: el monitoreo y HTTP continúan", (8,)),
    "08": ("Sincronización: diez escrituras sin duplicados", (9,)),
    "09": ("Comparación: threaded y select", (10,)),
    "10": ("Persistencia y reinicio", (11,)),
    "11": ("Límites y liberación de recursos del laboratorio", (12,)),
}
TESTS = {
    1: "test_01_simultaneous_connections",
    2: "test_02_persistent_connection",
    3: "test_03_simultaneous_monitoring",
    4: "test_04_concurrent_incidents",
    5: "test_05_smtp_notifications",
    6: "test_06_ftp_report_integrity",
    7: "test_07_dns_records_and_errors",
    8: "test_08_disconnect_during_monitoring",
    9: "test_09_shared_state_consistency",
    10: "test_10_compare_modalities",
    11: "test_11_persistence_and_restart",
    12: "test_12_limits_and_cleanup",
}


def selected_nodes(step, mode="both", backend="python"):
    if step in {"09", "todos"} and mode != "both":
        raise ValueError("La comparación requiere --mode both.")
    if step in {"10", "11"} and backend == "controlled":
        raise ValueError("Reinicio y límites requieren --backend python o both.")
    steps = SCENARIOS if step == "todos" else (step,)
    modes = ("threaded", "select") if mode == "both" else (mode,)
    backends = ("python", "controlled") if backend == "both" else (backend,)
    nodes = []
    for key in steps:
        for number in SCENARIOS[key][1]:
            for kind in backends:
                if number > 10 and kind != "python":
                    continue
                filename = "test_python_lab.py" if kind == "python" else "test_scenarios.py"
                nodes.extend(
                    f"tests/acceptance/{filename}::{TESTS[number]}[{value}]" for value in modes
                )
    return nodes


def preflight():
    missing = []
    for module in ("pytest", "dns", "pysnmp", "aiosmtpd", "psutil", "dotenv"):
        try:
            importlib.import_module(module)
        except ImportError:
            missing.append(module)
    if missing:
        print("Faltan dependencias: " + ", ".join(missing), file=sys.stderr)
        print("Ejecuta scripts/setup.sh para instalar los extras dev,lab.", file=sys.stderr)
        return 1
    from network_monitor.lab.config import load_lab_settings

    load_lab_settings(ROOT / ".env.example", environ={})
    print("Preparación correcta: dependencias y configuración local válidas.")
    print("Los escenarios 01–11 usan servicios propios, puertos libres y bases temporales.")
    print("No requieren detener el panel ni iniciar servicios manualmente; no usan Gmail.")
    print("Orden: scripts/expo/01_http.sh hasta scripts/expo/11_limites.sh.")
    print("Guía: docs/escenarios-exposicion.md")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "step", choices=["listar", "preparar", *SCENARIOS, "todos", "completa", "gmail"]
    )
    parser.add_argument("--mode", choices=["threaded", "select", "both"], default="both")
    parser.add_argument("--backend", choices=["python", "controlled", "both"], default="python")
    parser.add_argument(
        "--output", type=Path, help="Directorio nuevo; relativo al directorio actual"
    )
    parser.add_argument(
        "--env-file", type=Path, help="Solo para gmail; por defecto .env del proyecto"
    )
    args = parser.parse_args(argv)
    if args.env_file and args.step != "gmail":
        parser.error("--env-file solo se usa con gmail; las pruebas locales son independientes.")
    if args.step == "listar":
        for key, (title, _) in SCENARIOS.items():
            print(f"{key}. {title}")
        print("gmail: envío real opcional. completa: aceptación de ambos entornos.")
        return 0
    if args.step == "preparar":
        return preflight()
    if preflight():
        return 1
    if args.step == "completa" and (args.mode != "both" or args.backend != "python"):
        parser.error("completa utiliza ambos modos y ambos entornos; omite --mode y --backend.")
    try:
        nodes = (
            selected_nodes(args.step, args.mode, args.backend)
            if args.step in SCENARIOS or args.step == "todos"
            else []
        )
    except ValueError as exc:
        parser.error(str(exc))
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    output = (args.output or ROOT / "data/expo" / f"{stamp}-{args.step}-{os.getpid()}").resolve()
    if output.exists():
        parser.error(f"El directorio de salida ya existe: {output}")
    environment = dict(os.environ)
    environment["PYTHONPATH"] = str(ROOT / "src")
    environment.pop("PYTEST_ADDOPTS", None)
    if args.step == "gmail":
        env_file = (args.env_file or ROOT / ".env").resolve()
        command = [
            sys.executable,
            "-m",
            "network_monitor",
            "--env-file",
            str(env_file),
            "demo",
            "--mode",
            args.mode,
            "--output",
            str(output),
        ]
        report_name = "summary.json"
        print("Envío real: cuatro correos por modo al SMTP_TO configurado.", flush=True)
        print("Requiere DNS/SNMP/FTP/SMTP disponibles según ese archivo.", flush=True)
    else:
        # The local scenarios must not inherit the active application's protocol targets.
        environment = {
            key: value
            for key, value in environment.items()
            if not key.startswith(("DNM_", "DNS_", "SNMP_", "SMTP_", "FTP_"))
        }
        command = [sys.executable, "-m", "pytest", "-v", "-s", "--tb=short", "--color=no"]
        if args.step == "completa":
            command += ["tests/acceptance", "--evidence-dir", str(output)]
            report_name = "evidence.json"
            print("Aceptación completa: 40 escenarios y 4 comprobaciones operativas.", flush=True)
        else:
            command += [*nodes, "--presentation-dir", str(output)]
            report_name = "presentation.json"
            title = (
                "Recorrido completo de exposición"
                if args.step == "todos"
                else SCENARIOS[args.step][0]
            )
            print(f"{title}: {len(nodes)} casos seleccionados.", flush=True)
    print(f"Resultados: {output}", flush=True)
    try:
        result = subprocess.run(command, cwd=ROOT, env=environment)
    except KeyboardInterrupt:
        print("Exposición interrumpida; revisa el resultado parcial antes de usarlo.")
        return 130
    report = output / report_name
    if report.is_file():
        document = json.loads(report.read_text())
        print(f"\nResultado: {document['status']}")
        for row in document.get("tests", []):
            print(row["test"] + ": " + row["status"])
            for line in row.get("summary", []):
                print("  " + line)
        print("Datos: " + str(report))
        if (output / "index.html").exists():
            print("Informe para mostrar: " + str(output / "index.html"))
        if document["status"] != "passed":
            return result.returncode or 1
    elif result.returncode == 0:
        print("Falta el informe esperado; no se declara éxito.", file=sys.stderr)
        return 1
    return result.returncode if result.returncode >= 0 else 128 - result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
