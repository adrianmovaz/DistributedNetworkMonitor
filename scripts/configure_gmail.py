#!/usr/bin/env python3
"""Configure Gmail interactively; never accept a password on the command line."""

import getpass
import sys
from dataclasses import replace
from pathlib import Path

from dotenv import set_key

from network_monitor.config import load_settings
from network_monitor.protocols.smtp import SMTPClient, SMTPDeliveryError

RECIPIENT = "car.vaz.montero@gmail.com"


def main():
    path = Path(__file__).resolve().parents[1] / ".env"
    sender = input(f"Cuenta Gmail remitente [{RECIPIENT}]: ").strip() or RECIPIENT
    password = getpass.getpass("Contraseña de aplicación de Google (oculta): ").replace(" ", "")
    if not password:
        print("Falta la contraseña de aplicación; no se modificó la configuración.")
        return 2
    try:
        settings = replace(
            load_settings(path).smtp,
            host="smtp.gmail.com",
            port=587,
            sender=sender,
            recipient=RECIPIENT,
            security="starttls",
            username=sender,
            password=password,
        )
        client = SMTPClient(settings)
        client.check()
        client.notify(
            "[DNM] Prueba de notificaciones por Gmail",
            "El sistema Distributed Network Monitor pudo enviar este correo mediante "
            "SMTP autenticado con STARTTLS. Las nuevas alertas usarán este destinatario "
            "después de reiniciar la aplicación con la configuración actualizada.",
        )
    except (ValueError, OSError, SMTPDeliveryError) as exc:
        print(f"No se completó la configuración: {exc}", file=sys.stderr)
        return 1
    path.chmod(0o600)
    for name, value in {
        "SMTP_HOST": settings.host,
        "SMTP_PORT": str(settings.port),
        "SMTP_FROM": settings.sender,
        "SMTP_TO": settings.recipient,
        "SMTP_SECURITY": settings.security,
        "SMTP_USERNAME": settings.username,
        "SMTP_PASSWORD": settings.password,
    }.items():
        set_key(path, name, value)
    path.chmod(0o600)
    print(f"Gmail aceptó el correo de prueba para {RECIPIENT}.")
    print("Configuración guardada en .env. Reinicia la aplicación para activar las alertas.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
