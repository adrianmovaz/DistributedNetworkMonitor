"""Foreground laboratory composition, independent of the HTTP application."""

import logging

from network_monitor.lab.config import client_settings

LOG = logging.getLogger(__name__)


class Laboratory:
    def __init__(self, settings):
        self.settings = settings
        self.services = {}

    @property
    def addresses(self):
        return {name: service.address for name, service in self.services.items()}

    @property
    def clients(self):
        return client_settings(self.settings, self.addresses)

    @property
    def healthy(self):
        return len(self.services) == 4 and all(s.healthy for s in self.services.values())

    def start(self):
        if self.services:
            raise RuntimeError("Esta instancia del laboratorio ya fue iniciada.")
        try:
            from network_monitor.lab.dns import DNSService
            from network_monitor.lab.ftp import FTPService
            from network_monitor.lab.smtp import SMTPService
            from network_monitor.lab.snmp import SNMPService
        except ImportError as exc:
            raise RuntimeError(
                'Faltan dependencias: instala el proyecto con el extra "lab".'
            ) from exc
        try:
            for name, factory in (
                ("dns", DNSService),
                ("snmp", SNMPService),
                ("smtp", SMTPService),
                ("ftp", FTPService),
            ):
                service = factory(self.settings)
                self.services[name] = service
                service.start()
                logging.getLogger(f"network_monitor.lab.{name}").info(
                    "Servicio disponible en %s:%s", *service.address
                )
        except BaseException:
            logging.getLogger(f"network_monitor.lab.{name}").error(
                "No se pudo iniciar %s en 127.0.0.1:%s; revisa puertos y permisos.",
                name,
                getattr(self.settings, f"{name}_port"),
            )
            self.stop()
            raise
        return self

    def stop(self):
        failures = []
        for name, service in reversed(tuple(self.services.items())):
            try:
                service.stop()
                logging.getLogger(f"network_monitor.lab.{name}").info("Servicio detenido.")
            except Exception as exc:
                LOG.error("No se pudo cerrar el servicio %s.", name)
                failures.append(exc)
        self.services.clear()
        if failures:
            raise RuntimeError(
                "No se pudieron cerrar todos los servicios del laboratorio."
            ) from failures[0]

    def __enter__(self):
        return self.start()

    def __exit__(self, *_):
        self.stop()
