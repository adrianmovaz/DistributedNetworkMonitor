"""An evidence run must not claim completeness when cases or teardown are missing."""

import hashlib
import json
from copy import deepcopy

import pytest

from . import presentation
from .reporting import BACKENDS, CHECKS, MODES, TITLES, coverage


def records():
    observations = [
        {"backend": backend, "mode": mode, "scenario": scenario}
        for backend in BACKENDS
        for mode in MODES
        for scenario in TITLES
    ]
    observations += [
        {"backend": "python", "mode": mode, "check": check} for mode in MODES for check in CHECKS
    ]
    return [
        {
            "status": "passed",
            "phases": dict.fromkeys(("setup", "call", "teardown"), "passed"),
            "observations": observation,
        }
        for observation in observations
    ]


def test_both_laboratories_and_additional_checks_are_required():
    complete = coverage(records())
    assert complete["passed_scenarios"] == 40
    assert complete["passed_operational_checks"] == 4
    assert not complete["missing_scenarios"] and not complete["missing_operational_checks"]
    controlled = [row for row in records() if row["observations"]["backend"] == "controlled"]
    incomplete = coverage(controlled)
    assert incomplete["passed_scenarios"] == 20
    assert len(incomplete["missing_scenarios"]) == 20
    assert len(incomplete["missing_operational_checks"]) == 4


def test_missing_failed_or_skipped_teardown_cannot_count_as_passed():
    for outcome in (None, "failed", "skipped"):
        values = deepcopy(records())
        values[0]["phases"]["teardown"] = outcome
        assert coverage(values)["passed_scenarios"] == 39


def test_duplicate_case_cannot_replace_a_missing_scenario():
    values = records()
    values[0] = deepcopy(values[1])
    assert coverage(values)["passed_scenarios"] == 39


@pytest.mark.parametrize("problem", [None, "teardown", "skipped", "missing", "empty"])
def test_presentation_success_requires_every_selected_case(tmp_path, monkeypatch, problem):
    monkeypatch.setattr(presentation, "source_metadata", lambda _: {})
    record = {
        "test": "selected-case",
        "status": "passed",
        "seconds": 0.1,
        "phases": dict.fromkeys(("setup", "call", "teardown"), "passed"),
        "observations": {"backend": "python", "mode": "threaded", "scenario": 1},
    }
    expected = ["selected-case"]
    if problem == "teardown":
        record["phases"]["teardown"] = "failed"
    if problem == "skipped":
        record["status"] = "skipped"
    if problem == "missing":
        expected.append("missing-case")
    rows = [] if problem == "empty" else [record]
    result = presentation.build_presentation(rows, 0, expected, tmp_path)
    assert result["status"] == ("passed" if problem is None else "incomplete_or_failed")
    assert result["full_acceptance"] is False
    assert result["scope"] == "selected_presentation_cases"


def test_presentation_report_preserves_artifacts_and_escapes_html(tmp_path):
    artifact = tmp_path / "message.eml"
    artifact.write_text("From: test@example.test\n\nTest message")
    result = {
        "status": "passed",
        "passed_cases": 1,
        "expected_cases": 1,
        "comparison_by_backend": {},
        "tests": [
            {
                "test": "<script>case</script>",
                "status": "passed",
                "seconds": 0.1,
                "observations": {"backend": "python", "mode": "threaded"},
                "summary": ["<script>alert</script>"],
            }
        ],
    }
    presentation.write_presentation(tmp_path, result)
    content = (tmp_path / "index.html").read_text()
    assert "<script>" not in content
    assert "&lt;script&gt;" in content
    assert 'href="message.eml"' in content
    manifest = json.loads((tmp_path / "manifest.json").read_text())
    for filename, digest in manifest.items():
        assert hashlib.sha256((tmp_path / filename).read_bytes()).hexdigest() == digest
    assert {"index.html", "presentation.json", "message.eml"} <= manifest.keys()
