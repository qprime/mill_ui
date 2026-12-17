"""Negative controls for the verification decision."""

from __future__ import annotations

import pytest
import verify


def test_consolidation_requires_review():
    prior = {"default": verify.module_ids(["a::left", "a::right"])}
    merged = {"default": verify.module_ids(["a::both"])}
    for changed in (merged, {"default": verify.module_ids(["a::left", "a::other"])}, {}):
        with pytest.raises(ValueError, match="default"):
            verify.compare(prior, changed)
    verify.compare(merged, merged)


@pytest.mark.parametrize("outcome", ["skipped", "failed", "rerun"])
def test_non_passing_phase_cannot_count_as_success(outcome):
    record = {
        "selected": ["a"],
        "excluded": [],
        "phases": {"a": [["setup", "passed"], ["call", outcome], ["teardown", "passed"]]},
        "exit": 0,
        "collection_errors": [],
    }
    with pytest.raises(ValueError, match="pytest report"):
        verify.check_pytest(record, {})


def test_cannot_reuse_a_stale_extension(tmp_path):
    binary = tmp_path / "_native.so"
    binary.write_bytes(b"build 1")
    report = {
        "extension": str(verify.ROOT / "src/python/cam/native" / binary.name),
        "extension_sha256": verify.digest(binary),
    }
    verify.check_extension(report, binary)
    binary.write_bytes(b"build 2")
    with pytest.raises(ValueError, match="stale"):
        verify.check_extension(report, binary)


def test_native_case_must_reach_assertion_result(tmp_path):
    report = tmp_path / "native.xml"
    report.write_text('<doctest><TestSuite><TestCase name="partial"/></TestSuite></doctest>')
    with pytest.raises(ValueError, match="partial"):
        verify.native_ids(report)


def test_failed_stage_does_not_prevent_independent_checks(tmp_path):
    run = verify.Verification(tmp_path)
    run.stage("broken", lambda: verify.compare({"native": ["one"]}, {}))
    run.stage("next", lambda: verify.compare({}, {}))
    assert not run.results["broken"]["passed"]
    assert run.results["next"]["passed"]


def test_missing_stage_blocks_success():
    results = {name: {"passed": True} for name in verify.REQUIRED}
    assert verify.complete(results)
    del results["shipped"]
    assert not verify.complete(results)
