"""SMTP reception with atomic EML/envelope publication before acceptance."""

import asyncio
import json
import logging
import os
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from aiosmtpd.smtp import SMTP

from network_monitor.lab.base import AsyncService

LOG = logging.getLogger(__name__)


class MailStore:
    def __init__(self, directory):
        self.directory = directory

    def save(self, content, *, sender, recipients, peer):
        self.directory.mkdir(parents=True, exist_ok=True)
        identifier = uuid4().hex
        temporary = tempfile.mkdtemp(prefix=".incoming-", dir=self.directory)
        temporary = Path(temporary)
        try:
            metadata = {
                "id": identifier,
                "received_at": datetime.now(timezone.utc).isoformat(),
                "sender": sender,
                "recipients": list(recipients),
                "peer": peer,
                "byte_count": len(content),
            }
            for name, data in (
                ("message.eml", content),
                ("envelope.json", json.dumps(metadata, ensure_ascii=False).encode()),
            ):
                with (temporary / name).open("xb") as output:
                    output.write(data)
                    output.flush()
                    os.fsync(output.fileno())
            os.replace(temporary, self.directory / identifier)
            return identifier
        finally:
            if temporary.exists():
                shutil.rmtree(temporary)


class SMTPService(AsyncService):
    def __init__(self, settings):
        super().__init__("smtp")
        self.settings = settings
        self.store = MailStore(settings.directory / "mail")
        self.server = None
        self.protocols = set()

    async def open(self):
        owner, settings = self, self.settings

        class Handler:
            async def handle_DATA(self, server, session, envelope):
                try:
                    identifier = owner.store.save(
                        envelope.original_content,
                        sender=envelope.mail_from,
                        recipients=envelope.rcpt_tos,
                        peer=session.peer,
                    )
                except OSError:
                    LOG.warning("No se pudo guardar un correo del laboratorio.")
                    return "451 Mail storage unavailable"
                LOG.info(
                    "Correo guardado: %s (%s bytes).", identifier, len(envelope.original_content)
                )
                return f"250 Stored {identifier}"

        class Protocol(SMTP):
            accepted = False

            def connection_made(self, transport):
                if len(owner.protocols) >= settings.max_connections:
                    transport.write(b"421 Too many connections\r\n")
                    transport.close()
                    return
                self.accepted = True
                owner.protocols.add(self)
                super().connection_made(transport)

            def connection_lost(self, error):
                if self.accepted:
                    owner.protocols.discard(self)
                    super().connection_lost(error)

        self.server = await self.loop.create_server(
            lambda: Protocol(
                Handler(),
                hostname="mail.monitor.test",
                ident="DNM laboratory SMTP",
                data_size_limit=settings.max_message_bytes,
                timeout=settings.timeout,
                decode_data=False,
                enable_SMTPUTF8=False,
                auth_exclude_mechanism=["LOGIN", "PLAIN"],
                command_call_limit=1000,
                loop=self.loop,
            ),
            "127.0.0.1",
            settings.smtp_port,
            # POSIX needs reuse for immediate restart after accepted SMTP sessions.
            reuse_address=os.name != "nt",
        )
        self.address = self.server.sockets[0].getsockname()

    async def close(self):
        if self.server:
            self.server.close()
            await self.server.wait_closed()
        for protocol in tuple(self.protocols):
            if protocol.transport:
                protocol.transport.close()
        await asyncio.sleep(0)
