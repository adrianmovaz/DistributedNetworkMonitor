"""An evidence run must not claim completeness when cases or teardown are missing."""

import hashlib
import json
from copy import deepcopy

from .reporting import BACKENDS, CHECKS, MODES, TITLES, coverage, write_report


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


def test_report_preserves_artifacts_escapes_html_and_hashes_output(tmp_path):
    artifact = tmp_path / "message.eml"
    artifact.write_text("From: test@example.test\n\nTest message")
    result = {
        "status": "incomplete_or_failed",
        "created_at_utc": "2026-12-08T00:00:00+00:00",
        "scope": "Partial <script>case</script>",
        "coverage": coverage([]),
        "comparison_by_backend": {},
        "limitations": ["Selected cases only"],
        "tests": [
            {
                "test": "<script>case</script>",
                "status": "passed",
                "seconds": 0.1,
                "observations": {"backend": "python", "mode": "threaded"},
            }
        ],
    }
    write_report(tmp_path, result)
    content = (tmp_path / "index.html").read_text()
    assert "<script>" not in content
    assert "&lt;script&gt;" in content
    assert 'href="message.eml"' in content
    assert "incomplete_or_failed" in content
    saved = json.loads((tmp_path / "evidence.json").read_text())
    assert saved["status"] == "incomplete_or_failed"
    assert saved["coverage"]["passed_scenarios"] == 0
    assert len(saved["coverage"]["missing_scenarios"]) == 40
    assert saved["tests"] == result["tests"]
    manifest = json.loads((tmp_path / "manifest.json").read_text())
    for filename, digest in manifest.items():
        assert hashlib.sha256((tmp_path / filename).read_bytes()).hexdigest() == digest
    assert {"index.html", "evidence.json", "message.eml"} <= manifest.keys()
