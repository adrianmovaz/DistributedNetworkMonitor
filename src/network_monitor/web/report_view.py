"""Printable presentation of a verified canonical report, with no external assets."""

import base64
import hashlib
from datetime import datetime, timezone
from html import escape
from urllib.parse import quote

STATES = {
    "up": "Disponible",
    "down": "Sin respuesta",
    "abnormal": "Con anomalías",
    "unknown": "Sin monitoreo previo",
    "error": "Error de consulta",
}
EVENTS = {
    "down": ("Equipo sin respuesta", "El agente de monitoreo del equipo dejó de responder."),
    "abnormal": (
        "Anomalía detectada",
        "El equipo respondió, pero se detectó una condición anormal en el monitoreo.",
    ),
    "recovered": (
        "Servicio recuperado",
        "La consulta de monitoreo volvió a completarse correctamente.",
    ),
    "monitoring_error": (
        "No se pudo completar el monitoreo",
        "Un error impidió consultar el equipo. Se conserva su disponibilidad anterior; "
        "este error no demuestra que esté apagado.",
    ),
}
CAUSES = {
    "timeout": "El agente SNMP no respondió a tiempo. Puede deberse a la conexión, al agente "
    "o a una comunidad SNMP incorrecta; no confirma por sí solo que el equipo esté apagado.",
    "dns_nxdomain": "El nombre del equipo no existe en el servidor DNS configurado.",
    "dns_no_records": "El nombre existe en DNS, pero no tiene una dirección IPv4 publicada.",
    "dns_timeout": "El servidor DNS no respondió a tiempo; no fue posible resolver el nombre.",
    "dns_resolver_failure": "El servidor DNS no pudo resolver el nombre del equipo.",
    "missing_oid": "El agente no proporciona uno de los datos de monitoreo solicitados.",
    "protocol_error": "El agente devolvió un error en la consulta SNMP.",
    "communication_error": "No fue posible comunicarse correctamente con el agente SNMP.",
    "limit_exceeded": "La consulta superó el límite de datos de monitoreo permitido.",
    "invalid_target": "El destino registrado no es válido para esta consulta.",
}
INTERFACE_STATES = {
    "1": "Activa",
    "2": "Inactiva",
    "3": "En pruebas",
    "4": "Desconocida",
    "5": "En espera",
    "6": "No presente",
    "7": "Inactiva por otra interfaz",
}
SCRIPT = """"use strict";
const format = new Intl.DateTimeFormat("es-MX", {
  dateStyle: "long", timeStyle: "long"
});
for (const element of document.querySelectorAll("time[datetime]")) {
  const date = new Date(element.dateTime);
  if (!Number.isNaN(date.getTime())) element.textContent = format.format(date);
}
document.getElementById("timezone").textContent =
  "Hora local del navegador · " + format.resolvedOptions().timeZone;
document.getElementById("print").addEventListener("click", () => window.print());
"""
STYLE = """
:root { color-scheme: light; font-family: system-ui, sans-serif; color: #17293d; }
* { box-sizing: border-box; }
body { margin: 0; background: #eef2f6; line-height: 1.55; }
main { max-width: 980px; margin: 32px auto; padding: 36px; background: white;
  border: 1px solid #d9e1e9; border-radius: 12px; }
nav { display: flex; flex-wrap: wrap; gap: 12px; margin-bottom: 30px; }
a, button { font: inherit; color: #194d7a; }
nav a, button { border: 1px solid #b6c6d5; border-radius: 6px; padding: 8px 14px;
  background: white; text-decoration: none; cursor: pointer; }
h1 { font-size: 2rem; line-height: 1.2; margin: 10px 0; }
h2 { font-size: 1.15rem; margin: 0 0 14px; }
h3 { font-size: 1rem; }
.eyebrow { text-transform: uppercase; letter-spacing: .08em; font-size: .8rem; }
.muted, footer { color: #4e6274; font-size: .9rem; }
.summary { padding: 20px; border-left: 4px solid #246b8c; background: #f1f7fa; }
section { border-top: 1px solid #d9e1e9; padding-top: 22px; margin-top: 24px; }
dl { display: grid; grid-template-columns: minmax(140px, 1fr) 3fr; gap: 8px 20px; }
dt { font-weight: 600; } dd { margin: 0; white-space: pre-wrap; }
dd, th, td, p, li { overflow-wrap: anywhere; }
.hash { font-family: ui-monospace, monospace; font-size: .85rem; }
.table-wrap { overflow-x: auto; }
table { width: 100%; border-collapse: collapse; font-size: .9rem; }
th, td { text-align: left; vertical-align: top; padding: 9px; border-bottom: 1px solid #d9e1e9; }
thead { background: #f1f5f8; } footer { margin-top: 30px; }
@media (max-width: 600px) {
  main { margin: 0; padding: 20px; border: 0; border-radius: 0; }
  dl { grid-template-columns: 1fr; gap: 4px; } dd { margin-bottom: 10px; }
}
@page { size: A4; margin: 16mm; }
@media print {
  body, main { background: white; color: black; }
  main { max-width: none; margin: 0; padding: 0; border: 0; border-radius: 0; }
  nav, .print-help { display: none; }
  h1 { font-size: 24pt; } h2, h3 { break-after: avoid; }
  tr, dl, .summary { break-inside: avoid; }
  thead { display: table-header-group; }
  .table-wrap { overflow: visible; } table { table-layout: fixed; font-size: 9pt; }
  th, td { padding: 5px; } a { color: black; }
}
"""


def _mapping(value):
    return value if isinstance(value, dict) else {}


def _text(value):
    if value is None or value == "" or isinstance(value, (dict, list)):
        return "No disponible"
    return str(value)


def _html(value):
    return escape(_text(value), quote=True)


def _label(labels, value):
    return labels.get(_text(value), "No disponible" if value is None else _text(value))


def _time(value):
    try:
        date = datetime.fromisoformat(value)
        if date.tzinfo is None or date.utcoffset() is None:
            raise ValueError
        fallback = date.astimezone(timezone.utc).strftime("%d/%m/%Y %H:%M:%S UTC")
    except (ValueError, TypeError, OverflowError):
        return "Fecha no disponible"
    return f'<time datetime="{escape(date.isoformat(), quote=True)}">{fallback}</time>'


def _details(items):
    return (
        "<dl>"
        + "".join(f"<dt>{escape(label)}</dt><dd>{_html(value)}</dd>" for label, value in items)
        + "</dl>"
    )


def _value(fields, key):
    return _mapping(fields.get(key)).get("value")


def _interfaces(data):
    interfaces = _mapping(data.get("interfaces"))
    if not interfaces:
        return "<p>No se guardaron datos de interfaces en este reporte.</p>"
    rows = []
    for index, item in interfaces.items():
        fields = _mapping(item)
        values = (
            index,
            _value(fields, "description"),
            _label(
                {"1": "Habilitada", "2": "Deshabilitada", "3": "En pruebas"},
                _value(fields, "admin_status"),
            ),
            _label(INTERFACE_STATES, _value(fields, "oper_status")),
            _value(fields, "in_octets"),
            _value(fields, "out_octets"),
            _value(fields, "in_errors"),
            _value(fields, "out_errors"),
        )
        rows.append("<tr>" + "".join(f"<td>{_html(value)}</td>" for value in values) + "</tr>")
    headings = (
        "N.º",
        "Interfaz",
        "Configuración",
        "Operación",
        "Bytes recibidos",
        "Bytes enviados",
        "Errores de entrada",
        "Errores de salida",
    )
    return (
        '<p class="muted">Contadores acumulados del agente; no representan una tasa de tráfico. '
        'Un dato ausente no equivale a cero.</p><div class="table-wrap"><table><thead><tr>'
        + "".join(f'<th scope="col">{label}</th>' for label in headings)
        + "</tr></thead><tbody>"
        + "".join(rows)
        + "</tbody></table></div>"
    )


def _cause(incident, result, data):
    error = _mapping(result.get("error"))
    code = _text(error.get("code"))
    if error:
        explanation = CAUSES.get(
            code, "La consulta no pudo completarse. Revisa el detalle registrado."
        )
        return f"<p>{escape(explanation)}</p>" + _details(
            [
                ("Detalle registrado", error.get("message")),
                ("Código de referencia", code),
            ]
        )
    event = incident.get("event_type")
    if event == "abnormal":
        anomalies = data.get("anomalies")
        notes = []
        for anomaly in anomalies if isinstance(anomalies, list) else []:
            item = _mapping(anomaly)
            if item.get("code") == "interface_down":
                text = (
                    f"La interfaz {_text(item.get('interface_index'))} está habilitada, "
                    "pero no está operativa."
                )
            else:
                text = _text(item.get("message"))
            notes.append(f"<li>{escape(text)}</li>")
        return (
            "<ul>" + "".join(notes) + "</ul>"
            if notes
            else (
                "<p>Se detectó una condición anormal. "
                "Consulta los datos de interfaces disponibles.</p>"
            )
        )
    if event == "recovered":
        return "<p>El agente volvió a responder y la consulta terminó sin anomalías detectadas.</p>"
    return "<p>No se guardó una causa específica adicional.</p>"


def _delivery(report):
    receipt = _mapping(report.get("transfer_receipt"))
    verified = (
        report.get("status") == "uploaded"
        and receipt.get("verified") is True
        and receipt.get("sha256") == report.get("sha256")
    )
    states = {
        "pending": "Entrega pendiente",
        "ready": "Pendiente de entrega",
        "uploading": "Enviando por FTP",
        "failed": "Entrega fallida",
    }
    status = "Entrega verificada por FTP" if verified else _label(states, report.get("status"))
    if report.get("status") == "uploaded" and not verified:
        status = "No se dispone de una verificación FTP coincidente"
    return (
        f"<p><strong>{_html(status)}</strong></p>"
        '<p class="muted">Estado guardado al abrir esta vista; '
        "no se consulta de nuevo el servidor FTP.</p>"
        + _details(
            [
                ("Servidor FTP", report.get("ftp_host")),
                ("Puerto FTP", report.get("ftp_port")),
                ("Ruta de entrega", report.get("remote_path")),
                ("SHA-256 del recibo", receipt.get("sha256")),
                ("Bytes verificados", receipt.get("byte_count")),
                ("Último error de entrega", _mapping(report.get("last_error")).get("message")),
            ]
        )
        + f"<p>Fecha de entrega: {_time(report.get('uploaded_at'))}</p>"
    )


def page(title, content):
    return (
        '<!doctype html><html lang="es"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{escape(title)} · DNM</title><style>{STYLE}</style></head><body>"
        f"<main>{content}</main></body></html>"
    ).encode("utf-8")


def error_page(message):
    return page(
        "Reporte no disponible",
        '<nav><a href="/#reports">Volver a Reportes</a></nav>'
        f"<h1>Reporte no disponible</h1><p>{escape(message)}</p>",
    )


def render(document, report):
    incident = _mapping(document.get("incident"))
    result = _mapping(document.get("monitoring_result"))
    data = _mapping(result.get("data"))
    system = _mapping(data.get("system"))
    title, summary = EVENTS.get(
        _text(incident.get("event_type")),
        ("Reporte de incidente", "Consulta el resumen del incidente registrado."),
    )
    report_id = quote(str(report["id"]), safe="")
    content = (
        '<nav><a href="/#reports">Volver a Reportes</a>'
        f'<a href="/reports/{report_id}/download">Descargar JSON oficial</a>'
        '<button type="button" id="print">Imprimir / Guardar PDF</button></nav>'
        '<header><p class="eyebrow">Distributed Network Monitor · Reporte de incidente</p>'
        f"<h1>{escape(title)}</h1><p>{_html(incident.get('device_name'))}</p></header>"
        f'<div class="summary"><p>{escape(summary)}</p>'
        f"<p>{_html(incident.get('description'))}</p></div>"
        '<p id="timezone" class="muted">Fechas en UTC; '
        "activa JavaScript para ver la hora local.</p>"
        "<section><h2>Dispositivo y momento del incidente</h2>"
        + _details(
            [
                ("Nombre", incident.get("device_name")),
                ("Host registrado", incident.get("device_host")),
                (
                    "IP consultada",
                    result.get("resolved_address") or incident.get("resolved_address"),
                ),
                ("Puerto SNMP", result.get("port")),
                ("Estado anterior", _label(STATES, incident.get("previous_status"))),
                ("Estado nuevo", _label(STATES, incident.get("new_status"))),
                ("Resultado de la consulta", _label(STATES, result.get("outcome"))),
            ]
        )
        + f"<p>Fecha del incidente: {_time(incident.get('observed_at'))}</p>"
        + f"<p>Fecha de la consulta: {_time(result.get('observed_at'))}</p></section>"
        "<section><h2>Qué ocurrió y causa registrada</h2>"
        + _cause(incident, result, data)
        + "</section><section><h2>Datos de monitoreo guardados</h2>"
        + _details(
            [
                ("Nombre comunicado por el agente", _value(system, "name")),
                ("Descripción del equipo", _value(system, "description")),
                ("Ubicación", _value(system, "location")),
                ("Cantidad de interfaces", _value(system, "interface_count")),
            ]
        )
        + "<h3>Interfaces de red</h3>"
        + _interfaces(data)
        + "</section><section><h2>Relación con el reporte oficial</h2>"
        "<p>Vista de lectura derivada del JSON guardado en SQLite, verificado contra su SHA-256. "
        "El JSON es el documento oficial; esta página y el PDF son representaciones de lectura.</p>"
        + _details(
            [
                ("Identificador del reporte", document.get("report_id") or report["id"]),
                ("Identificador del incidente", incident.get("id")),
                ("Identificador del dispositivo", incident.get("device_id")),
                ("Archivo JSON", report.get("filename")),
            ]
        )
        + f"<p>Generado: {_time(document.get('generated_at'))}</p>"
        + f'<p>SHA-256 del JSON: <span class="hash">{_html(report.get("sha256"))}</span></p>'
        "</section><section><h2>Entrega por FTP</h2>"
        + _delivery(report)
        + "</section><footer><p>Este reporte refleja una observación histórica, "
        'no el estado actual del equipo.</p><p class="print-help">'
        "Usa «Imprimir / Guardar PDF» y selecciona "
        "«Guardar como PDF» en el diálogo del navegador.</p></footer>"
        f"<script>{SCRIPT}</script>"
    )
    return page(title, content)


def security_headers():
    digest = base64.b64encode(hashlib.sha256(SCRIPT.encode()).digest()).decode("ascii")
    return {
        "Content-Security-Policy": (
            f"default-src 'none'; script-src 'sha256-{digest}'; style-src 'unsafe-inline'; "
            "base-uri 'none'; frame-ancestors 'none'; form-action 'none'"
        ),
        "Referrer-Policy": "same-origin",
    }
