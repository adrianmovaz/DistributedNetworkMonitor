"""Presentation selection must cover requirements without changing active services."""

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "presentation_runner", ROOT / "scripts/presentation.py"
)
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


def test_ordered_presentation_and_complete_selection():
    local = runner.selected_nodes("todos")
    complete = runner.selected_nodes("todos", backend="both")
    assert len(local) == len(set(local)) == 24
    assert len(complete) == len(set(complete)) == 44
    assert len(runner.selected_nodes("todos", backend="controlled")) == 20
    assert all("test_python_lab.py" in node for node in local)
    for number, name in runner.TESTS.items():
        assert sum(f"::{name}[" in node for node in local) == 2
        assert sum(f"::{name}[" in node for node in complete) == (4 if number <= 10 else 2)
    assert "test_07_dns" in local[4]


def test_single_mode_and_operational_checks_cannot_misstate_comparison():
    assert len(runner.selected_nodes("01", mode="select")) == 2
    with pytest.raises(ValueError, match="both"):
        runner.selected_nodes("09", mode="select")
    with pytest.raises(ValueError, match="python"):
        runner.selected_nodes("10", backend="controlled")


def test_existing_output_is_preserved(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "preflight", lambda: 0)
    preserved = tmp_path / "output"
    preserved.mkdir()
    (preserved / "keep.txt").write_text("existing evidence")
    monkeypatch.setattr(runner.subprocess, "run", lambda *a, **k: pytest.fail("Started tests"))
    with pytest.raises(SystemExit) as error:
        runner.main(["01", "--output", str(preserved)])
    assert error.value.code == 2
    assert (preserved / "keep.txt").read_text() == "existing evidence"


def test_local_run_removes_protocol_targets_and_requires_report(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "preflight", lambda: 0)
    monkeypatch.setenv("SMTP_PASSWORD", "private-value")
    monkeypatch.setenv("DNM_DATABASE", "active.db")
    monkeypatch.setenv("PYTEST_ADDOPTS", "--evidence-dir unexpected")

    def run(command, *, cwd, env):
        assert "SMTP_PASSWORD" not in env and "DNM_DATABASE" not in env
        assert "PYTEST_ADDOPTS" not in env
        assert "--presentation-dir" in command and "--evidence-dir" not in command
        assert cwd == ROOT
        return runner.subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(runner.subprocess, "run", run)
    assert runner.main(["01", "--output", str(tmp_path / "run")]) == 1
