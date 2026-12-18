"""Verify Mill UI from the repository root after installing the C++ CAM engine's Python extension."""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from collections import defaultdict
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "verification/cases.json"
NATIVE = ROOT / "build/cpp"
PYTHON = sys.executable


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source_id() -> str:
    files = subprocess.check_output(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=ROOT)
    tree = hashlib.sha256()
    for name in sorted(set(files.split(b"\0")) - {b""}):
        path = ROOT / os.fsdecode(name)
        tree.update(name + b"\0")
        tree.update(digest(path).encode() if path.is_file() else b"deleted")
    return tree.hexdigest()


def module_ids(ids: list[str]) -> dict[str, str]:
    if len(set(ids)) != len(ids):
        raise ValueError("Duplicate pytest IDs")
    groups: dict[str, list[str]] = defaultdict(list)
    for case in ids:
        groups[case.split("::", 1)[0]].append(case)
    return {
        path: f"{len(group)} " + hashlib.sha256("\n".join(sorted(group)).encode()).hexdigest()
        for path, group in sorted(groups.items())
    }


def check_pytest(record: dict[str, Any], other: dict[str, str]) -> dict[str, str]:
    if record["exit"] or record["collection_errors"] or module_ids(record["excluded"]) != other:
        raise ValueError("Check collection errors and deselected IDs")
    phases = [["setup", "passed"], ["call", "passed"], ["teardown", "passed"]]
    outcomes = record["phases"]
    if set(record["selected"]) != set(outcomes) or any(run != phases for run in outcomes.values()):
        raise ValueError("Missing, skipped, failed or repeated case in pytest report")
    return module_ids(record["selected"])


def native_ids(report: Path) -> list[str]:
    tree = ET.parse(report)
    names = []
    for case in tree.findall(".//TestCase"):
        result = case.find("OverallResultsAsserts")
        if result is None or result.get("test_case_success") != "true" or case.get("skipped") == "true":
            raise ValueError(f"Unverified C++ test case {case.get('name')}")
        names.append("native_tests::" + case.attrib["name"])
    if not names or len(set(names)) != len(names):
        raise ValueError("C++ test cases absent or duplicated")
    return sorted(names)


def check_extension(report: dict[str, Any], binary: Path) -> None:
    installed = ROOT / "src/python/cam/native" / binary.name
    if report["extension"] != str(installed) or report["extension_sha256"] != digest(binary):
        raise ValueError("Wrong or stale C++ CAM engine extension. Reinstall build/cpp as described in README.md.")


def compare(expected: dict[str, Any], observed: dict[str, Any]) -> None:
    changed = sorted(key for key in expected.keys() | observed.keys() if expected.get(key) != observed.get(key))
    if changed:
        raise ValueError(f"Review selection changes in {', '.join(changed)}")


class Verification:
    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self.expected = json.loads(MANIFEST.read_text())
        self.observed: dict[str, Any] = {}
        self.results: dict[str, Any] = {}

    def stage(self, name: str, operation: Callable[[], None]) -> None:
        started = time.monotonic()
        error = None
        try:
            operation()
        except (
            OSError,
            ValueError,
            KeyError,
            TypeError,
            RuntimeError,
            ImportError,
            ET.ParseError,
            subprocess.SubprocessError,
        ) as exc:
            error = str(exc)
        elapsed = round(time.monotonic() - started, 2)
        self.results[name] = {"passed": error is None, "error": error, "seconds": elapsed}
        print(name, "PASS" if error is None else f"FAIL {error}", elapsed, flush=True)

    def run(self, name: str, command: list[str], **variables: str) -> None:
        path = self.directory / f"{name}.log"
        with path.open("x", encoding="utf-8") as stream:
            subprocess.run(
                command, cwd=ROOT, stdout=stream, stderr=subprocess.STDOUT, env={**os.environ, **variables}, check=True
            )

    def native(self) -> None:
        self.run("native", [PYTHON, "tools/run_native_tests.py", "--build-dir", "build/cpp"])
        executable = NATIVE / "native_tests"
        report = self.directory / "native.xml"
        self.run("native-cases", [str(executable), "--reporters=xml", "--success", f"--out={report}"])
        self.observed["native"] = native_ids(report)
        compiler = json.loads((NATIVE / "compile_commands.json").read_text())[0]["command"].split()[0]
        self.results["native_build"] = {
            "compiler": subprocess.check_output([compiler, "--version"], text=True).splitlines()[0],
            "passed": True,
            "executable": digest(executable),
            "compile_commands": digest(NATIVE / "compile_commands.json"),
            "extension": digest(self.extension()),
        }

    def extension(self) -> Path:
        (binary,) = (NATIVE / "python").glob("_native*.so")
        return binary

    def python_suite(self, name: str, other: str) -> None:
        report = self.directory / f"{name}.json"
        marker = ["-m", "shipped_configuration"] if name == "shipped" else []
        self.run(
            name,
            [PYTHON, "tools/run_tests.py", *marker],
            PYTEST_PLUGINS="tools.verify_capture",
            MILL_VERIFY_REPORT=str(report),
        )
        record = json.loads(report.read_text())
        shutil.copyfile(ROOT / "build/.coverage", self.directory / f"{name}.coverage")
        self.observed[name] = check_pytest(record, self.expected[other])
        if name == "default" or record["extension"]:
            check_extension(record, self.extension())

    def recipes(self) -> None:
        from validation.recipes import find_recipes

        ids = sorted(str(recipe.path.relative_to(ROOT)) for recipe in find_recipes())
        self.run("recipes", [PYTHON, "-m", "cli.recipes"])
        if (
            f"Checked {len(ids)} recipe(s): 0 failure(s)"
            not in (self.directory / "recipes.log").read_text().splitlines()
        ):
            raise ValueError("Recipe gate did not confirm the discovered job count")
        self.check_prepared_score()
        self.observed["recipes"] = ids

    def check_prepared_score(self) -> None:
        score = ROOT / "recipes/engraving/sheet_music"
        generated = self.directory / "prepared-score"
        self.run(
            "prepare-score",
            [
                PYTHON,
                "-m",
                "recipes.engraving.sheet_music.prepare_sheet_music",
                str(score / "first-light-source.svg"),
                str(generated),
            ],
        )
        expected = {
            "notation.svg",
            "fills.svg",
            "notation-pen.svg",
            "sheet_music.pml.yml",
            "sheet_music_fills.pml.yml",
            "sheet_music_pen.pml",
        }
        if {path.name for path in generated.iterdir()} != expected:
            raise ValueError("Sheet music preparation produced a different file set")
        for name in sorted(expected):
            if (generated / name).read_bytes() != (score / name).read_bytes():
                raise ValueError(f"Prepared sheet music differs from the committed {name}")

    def selection(self) -> None:
        (self.directory / "observed.json").write_text(json.dumps(self.observed, indent=2) + "\n")
        compare(self.expected, self.observed)


REQUIRED = {
    "native",
    "native_build",
    "default",
    "shipped",
    "recipes",
    "inventory",
    "lint",
    "format",
    "types",
    "clang-format",
    "clang-tidy",
    "sanitizers",
}


def complete(results: dict[str, Any]) -> bool:
    return results.keys() >= REQUIRED and all(stage["passed"] for stage in results.values())


def main() -> int:
    os.chdir(ROOT)
    base = ROOT / "build/verification"
    base.mkdir(parents=True, exist_ok=True)
    directory = Path(tempfile.mkdtemp(dir=base))
    print("Evidence", directory, flush=True)
    check = Verification(directory)
    source = source_id()
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    check.stage("native", check.native)
    check.stage("default", lambda: check.python_suite("default", "shipped"))
    check.stage("shipped", lambda: check.python_suite("shipped", "default"))
    check.stage("recipes", check.recipes)
    check.stage("inventory", check.selection)
    for name, args in {
        "lint": ["tools/run_ruff.py"],
        "format": ["tools/run_ruff.py", "--format", "--check"],
        "types": ["tools/run_mypy.py"],
        "clang-format": ["tools/run_clang_format.py", "--check"],
        "clang-tidy": ["tools/run_clang_tidy.py"],
        "sanitizers": ["tools/run_native_tests.py", "--sanitize"],
    }.items():
        check.stage(name, partial(check.run, name, [PYTHON, *args]))
    unchanged = source_id() == source
    passed = unchanged and complete(check.results)
    decision = {
        "commit": commit,
        "manifest_sha256": digest(MANIFEST),
        "source_sha256": source,
        "unchanged": unchanged,
        "simulation": True,
        "python": platform.python_version(),
        "platform": platform.platform(),
        "packages": {
            name: importlib.metadata.version(name)
            for name in ("mill-ui", "pytest", "Pillow", "shapely", "numpy", "svgelements", "pybind11", "ruff", "mypy")
        },
        "stages": check.results,
        "regressions_passed": passed,
    }
    (directory / "decision.json").write_text(json.dumps(decision, indent=2) + "\n")
    print("Regression verification", "PASS" if passed else "FAIL", directory)
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
