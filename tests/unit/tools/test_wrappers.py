"""Verify the arguments and failure statuses that reach the local workflow."""

import shutil
import subprocess
import sys
from pathlib import Path

import clang_toolchain
import pytest
import run_duplication
import run_tests


def test_pytest_selection_and_failure_status(monkeypatch):
    calls = []

    def invoke(command, cwd):
        calls.append((command, cwd))
        return 5  # pytest selected nothing

    monkeypatch.setattr(subprocess, "call", invoke)
    args = ["-x", "-q", "--lf", "--ff", "-k", "left or right", "-m", "shipped_configuration", "--maxfail=2", "tests"]
    assert run_tests.main(args) == 5
    assert calls == [([sys.executable, "-m", "pytest", *args], Path(__file__).resolve().parents[3])]


def test_duplication_excludes_generated_sources_but_accepts_explicit_test(tmp_path):
    source = tmp_path / "plan.py"
    source.touch()
    for name in ("tests", "build"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "other.py").touch()
    test = tmp_path / "tests/other.py"
    assert run_duplication.collect_sources([tmp_path, source], run_duplication.DEFAULT_EXCLUDES) == [str(source)]
    assert run_duplication.collect_sources([test], run_duplication.DEFAULT_EXCLUDES) == [str(test)]
    assert run_duplication.main([str(tmp_path / "build")]) == 1


@pytest.mark.parametrize(
    ("versions", "expected", "error"),
    [
        ({}, None, "not found"),
        ({"clang-tidy": 19}, None, "reports version 19"),
        ({"clang-tidy-18": None}, None, "reports version unknown"),
        ({"clang-tidy-18": 18, "clang-tidy": 18}, "clang-tidy-18", None),
        ({"clang-tidy-18": 17, "clang-tidy": 18}, "clang-tidy", None),
    ],
    ids=["absent", "wrong", "broken", "prefer-pinned", "fallback"],
)
def test_tool_version_selection(monkeypatch, versions, expected, error):
    monkeypatch.setattr(shutil, "which", lambda name: name if name in versions else None)
    monkeypatch.setattr(clang_toolchain, "_detect_major", versions.get)
    binary, problem = clang_toolchain.resolve("clang-tidy")
    assert binary == expected
    if error is None:
        assert problem is None
    else:
        assert problem and error in problem and "clang-tidy-18" in problem
