"""The interactive Gmail setup saves credentials only after a successful test send."""

import importlib.util
from pathlib import Path

import pytest

from network_monitor.config import Settings, load_settings
from network_monitor.protocols.smtp import SMTPDeliveryError


@pytest.mark.parametrize("failed", [False, True])
def test_gmail_setup_validates_before_saving(tmp_path, monkeypatch, capsys, failed):
    script = Path(__file__).resolve().parents[1] / "scripts" / "configure_gmail.py"
    spec = importlib.util.spec_from_file_location("configure_gmail", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    module.__file__ = str(scripts / "configure_gmail.py")
    config = tmp_path / ".env"
    config.write_text("DNM_PORT=8080\n")
    monkeypatch.setattr("builtins.input", lambda _: "sender@gmail.com")
    monkeypatch.setattr(module.getpass, "getpass", lambda _: "private app password")
    monkeypatch.setattr(module, "load_settings", lambda _: Settings())
    calls = []

    class Client:
        def __init__(self, settings):
            assert settings.security == "starttls"
            assert settings.password == "privateapppassword"
            assert settings.recipient == "car.vaz.montero@gmail.com"

        def check(self):
            calls.append("check")
            if failed:
                raise SMTPDeliveryError("connection_error", "SMTP unavailable", retryable=True)

        def notify(self, subject, body):
            calls.append("notify")
            assert "Prueba" in subject

    monkeypatch.setattr(module, "SMTPClient", Client)
    assert module.main() == (1 if failed else 0)
    if failed:
        assert calls == ["check"]
        assert config.read_text() == "DNM_PORT=8080\n"
    else:
        assert calls == ["check", "notify"]
        settings = load_settings(config, environ={})
        assert settings.smtp.username == "sender@gmail.com"
        assert settings.smtp.recipient == module.RECIPIENT
        assert settings.smtp.password == "privateapppassword"
        assert config.stat().st_mode & 0o777 == 0o600
    output = capsys.readouterr()
    assert "privateapppassword" not in output.out + output.err
