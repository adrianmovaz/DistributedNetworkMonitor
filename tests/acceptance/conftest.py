"""Acceptance evidence collection, independent of the normal application database."""

from pathlib import Path

import pytest

from .reporting import build_result, write_report


def pytest_addoption(parser):
    parser.addoption("--evidence-dir", help="Directorio nuevo para evidencias de aceptación")


def pytest_configure(config):
    config._acceptance_records = {}
    directory = config.getoption("--evidence-dir")
    config._acceptance_directory = Path(directory).resolve() if directory else None
    target = config._acceptance_directory
    if target:
        if target.exists():
            raise pytest.UsageError(f"El directorio de salida ya existe: {target}")
        target.mkdir(parents=True, exist_ok=False)


@pytest.fixture
def evidence(request):
    data = {}
    request.node._acceptance_data = data

    def save(name, content):
        directory = request.config._acceptance_directory
        if directory:
            destination = directory / request.node.path.stem / request.node.name / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(content if isinstance(content, bytes) else content.encode())
            return str(destination.relative_to(directory))
        return None

    return data, save


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    if item.get_closest_marker("acceptance") is None:
        return
    records = item.config._acceptance_records
    record = records.setdefault(
        item.nodeid, {"test": item.nodeid, "status": "passed", "seconds": 0, "phases": {}}
    )
    record["seconds"] += report.duration
    record["phases"][report.when] = report.outcome
    record["observations"] = getattr(item, "_acceptance_data", {})
    if report.failed:
        record["status"] = "failed"
        record["failure"] = report.longreprtext
    elif report.skipped and record["status"] != "failed":
        record["status"] = "skipped"


def pytest_sessionfinish(session, exitstatus):
    directory = session.config._acceptance_directory
    if directory is None:
        return
    records = list(session.config._acceptance_records.values())
    root = Path(__file__).resolve().parents[2]
    result = build_result(records, int(exitstatus), root)
    write_report(directory, result)
    if exitstatus == 0 and result["status"] != "passed":
        session.exitstatus = pytest.ExitCode.TESTS_FAILED
