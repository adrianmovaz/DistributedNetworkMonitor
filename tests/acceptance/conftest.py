"""Acceptance evidence collection, independent of the normal application database."""

from pathlib import Path

import pytest

from .presentation import build_presentation, write_presentation
from .reporting import build_result, write_report


def pytest_addoption(parser):
    parser.addoption("--evidence-dir", help="Directorio nuevo para evidencias de aceptación")
    parser.addoption("--presentation-dir", help="Directorio nuevo para casos de exposición")


def pytest_configure(config):
    config._acceptance_records = {}
    directory = config.getoption("--evidence-dir")
    presentation = config.getoption("--presentation-dir")
    if directory and presentation:
        raise pytest.UsageError("Usa --evidence-dir o --presentation-dir, no ambos.")
    config._acceptance_directory = Path(directory).resolve() if directory else None
    config._presentation_directory = Path(presentation).resolve() if presentation else None
    target = config._acceptance_directory or config._presentation_directory
    if target:
        if target.exists():
            raise pytest.UsageError(f"El directorio de salida ya existe: {target}")
        target.mkdir(parents=True, exist_ok=False)


def pytest_collection_finish(session):
    session.config._presentation_expected = [
        item.nodeid for item in session.items if item.get_closest_marker("acceptance") is not None
    ]


@pytest.fixture
def evidence(request):
    data = {}
    request.node._acceptance_data = data

    def save(name, content):
        directory = request.config._acceptance_directory or request.config._presentation_directory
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
    presentation = session.config._presentation_directory
    if presentation is not None:
        result = build_presentation(
            list(session.config._acceptance_records.values()),
            int(exitstatus),
            getattr(session.config, "_presentation_expected", []),
            Path(__file__).resolve().parents[2],
        )
        write_presentation(presentation, result)
        if exitstatus == 0 and result["status"] != "passed":
            session.exitstatus = pytest.ExitCode.TESTS_FAILED
        return
    directory = session.config._acceptance_directory
    if directory is None:
        return
    records = list(session.config._acceptance_records.values())
    root = Path(__file__).resolve().parents[2]
    result = build_result(records, int(exitstatus), root)
    write_report(directory, result)
    if exitstatus == 0 and result["status"] != "passed":
        session.exitstatus = pytest.ExitCode.TESTS_FAILED
