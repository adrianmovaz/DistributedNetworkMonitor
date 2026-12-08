"""An evidence run must not claim completeness when cases or teardown are missing."""

from copy import deepcopy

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
