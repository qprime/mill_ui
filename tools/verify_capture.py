"""Record both selections and all pytest phases for a single verification process."""

from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

import pytest

_selected: list[str] = []
_excluded: list[str] = []
_errors: list[str] = []
_reports: dict[str, list[tuple[str, str]]] = {}


def pytest_deselected(items: list[pytest.Item]) -> None:
    _excluded.extend(item.nodeid for item in items)


def pytest_collection_finish(session: pytest.Session) -> None:
    _selected.extend(item.nodeid for item in session.items)


def pytest_collectreport(report: pytest.CollectReport) -> None:
    if not report.passed:
        _errors.append(report.nodeid)


def pytest_runtest_logreport(report: pytest.TestReport) -> None:
    _reports.setdefault(report.nodeid, []).append(
        (report.when, "xfail" if hasattr(report, "wasxfail") else report.outcome)
    )


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    extension = getattr(sys.modules.get("cam.native._native"), "__file__", None)
    record = {
        "extension": str(Path(extension).resolve()) if extension else None,
        "extension_sha256": hashlib.sha256(Path(extension).read_bytes()).hexdigest() if extension else None,
        "selected": _selected,
        "excluded": _excluded,
        "phases": _reports,
        "exit": exitstatus,
        "collection_errors": _errors,
    }
    with Path(os.environ["MILL_VERIFY_REPORT"]).open("x", encoding="utf-8") as stream:
        json.dump(record, stream, indent=2)
