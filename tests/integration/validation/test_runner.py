from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from cli.mill import write_recipe_outputs
from pml import parse_pml
from validation.core import CAMValidationResult, Verdict
from validation.recipes import recipe_at
from validation.runner import (
    ValidationInput,
    ValidationOptions,
    _merge_gcode_metrics,
    validate,
    validate_recipe,
)

pytestmark = pytest.mark.usefixtures("machining_config")

PLATE_PML = (Path(__file__).parents[2] / "fixtures" / "plate.pml.yml").read_text()


def _make_recipe(tmp_path: Path, pml: str) -> Path:
    recipe_dir = tmp_path / "recipe"
    recipe_dir.mkdir()
    source = recipe_dir / "example.pml.yml"
    source.write_text(pml)
    recipe = recipe_at(recipe_dir)
    assert recipe is not None
    write_recipe_outputs(recipe, recipe_dir / "output")
    return recipe_dir


def test_validate_recipe_extracts_metrics_and_passes_invariants(tmp_path: Path):
    result = validate_recipe(_make_recipe(tmp_path, PLATE_PML))

    assert "svg" in result.metrics
    assert "gcode" in result.metrics
    assert result.invariants.total > 0
    assert result.invariants.failed == 0


def test_validate_recipe_with_ast_passes_assertions(tmp_path: Path):
    result = validate_recipe(_make_recipe(tmp_path, PLATE_PML), ast=parse_pml(PLATE_PML))

    assert result.assertions.total > 0
    assert result.assertions.failed == 0


def make_minimal_svg() -> str:
    return """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 450 650" width="450mm" height="650mm">
        <rect x="0" y="0" width="450" height="650" fill="#1a1a1a"/>
        <g id="SHEET_OUTLINE"><rect x="0" y="0" width="450" height="650"/></g>
        <g id="PROFILE_CUTS"><rect x="125" y="250" width="200" height="150"/></g>
        <g id="POCKET_REGIONS"/>
        <g id="HOLES"/>
        <g id="DIMENSIONS"><text x="10" y="10">200mm</text></g>
        <g id="NOTES"><text x="10" y="20">Sheet: 450 x 650 x 19mm</text></g>
    </svg>"""


def test_validation_input_defaults():
    inputs = ValidationInput()
    assert inputs.source_file is None
    assert inputs.ast is None
    assert inputs.svg_path is None
    assert inputs.gcode_paths == []


def test_validation_options_defaults():
    options = ValidationOptions()
    assert options.extract_metrics is True
    assert options.check_invariants is True
    assert options.check_assertions is True
    assert options.check_regressions is True


def test_validate_with_svg_content():
    inputs = ValidationInput(
        svg_content=make_minimal_svg(),
    )
    options = ValidationOptions(
        check_assertions=False,
        check_regressions=False,
    )

    result = validate(inputs, options)

    assert isinstance(result, CAMValidationResult)
    assert "svg" in result.metrics
    assert result.invariants.total > 0


def test_validation_rejects_preview_for_a_different_sheet():
    inputs = ValidationInput(
        svg_content=make_minimal_svg(),
        ast=parse_pml(PLATE_PML),
    )
    options = ValidationOptions(
        check_regressions=False,
    )

    result = validate(inputs, options)

    (dimensions,) = [r for r in result.assertions.results if r.id == "SHEET_DIMENSIONS"]
    assert dimensions.status == result.verdict == Verdict.FAIL
    assert dimensions.expected["width_mm"] == 220
    assert dimensions.actual["width_mm"] == 450


@pytest.mark.parametrize("width, expected", [(450.0, Verdict.PASS), (460.0, Verdict.FAIL)])
def test_validate_with_golden_metrics(width, expected):
    inputs = ValidationInput(
        svg_content=make_minimal_svg(),
        golden_metrics={"svg": {"document": {"width_mm": width}}},
        golden_file="/path/to/golden.json",
    )
    options = ValidationOptions(
        check_assertions=False,
    )

    result = validate(inputs, options)

    assert result.regressions.compared is True
    assert result.regressions.golden_file == "/path/to/golden.json"
    (measurement,) = [r for r in result.regressions.results if r.metric_path == "svg.document.width_mm"]
    assert measurement.status == result.verdict == expected
    assert measurement.current_value == 450
    assert measurement.delta == 450 - width


def test_validate_empty_inputs():
    inputs = ValidationInput()
    options = ValidationOptions(
        check_assertions=False,
        check_regressions=False,
    )

    result = validate(inputs, options)

    assert isinstance(result, CAMValidationResult)
    assert result.verdict == Verdict.PASS


def test_validate_with_gcode_content():
    gcode_content = """(begin)
G90
G21
G17
M3 S14000
G0 X0 Y0 Z6.0
G1 Z-1.0 F300.0
G1 X100.0 Y0 F900.0
G1 X100.0 Y100.0
G1 X0 Y100.0
G1 X0 Y0
G0 Z6.0
M5
M2
(end)
"""
    inputs = ValidationInput(
        gcode_content=[gcode_content],
    )
    options = ValidationOptions(
        check_assertions=False,
        check_regressions=False,
    )

    result = validate(inputs, options)

    assert isinstance(result, CAMValidationResult)
    assert "gcode" in result.metrics
    gcode_invariants = [i for i in result.invariants.results if i.artifact == "gcode"]
    assert len(gcode_invariants) > 0


def test_merge_gcode_metrics_empty():
    result = _merge_gcode_metrics([])
    assert result == {}


def test_merge_gcode_metrics_single():
    class MockGCodeMetrics:
        def to_dict(self):
            return {"gcode": {"summary": {"total_lines": 100}}}

    result = _merge_gcode_metrics([MockGCodeMetrics()])  # type: ignore[list-item]
    assert result["summary"]["total_lines"] == 100


def test_merge_gcode_metrics_sums_counts():
    class MockGCodeMetrics:
        def __init__(self, total_lines):
            self._total_lines = total_lines

        def to_dict(self):
            return {
                "gcode": {
                    "summary": {"total_lines": self._total_lines},
                    "motion": {"g1_count": self._total_lines // 2},
                }
            }

    metrics_list: list[Any] = [MockGCodeMetrics(100), MockGCodeMetrics(200)]
    result = _merge_gcode_metrics(metrics_list)

    assert result["summary"]["total_lines"] == 300
    assert result["motion"]["g1_count"] == 150
    assert result["file_count"] == 2


def test_output_format_matches_schema():
    inputs = ValidationInput(
        source_file="test.pml.yml",
        svg_content=make_minimal_svg(),
    )
    options = ValidationOptions(
        check_assertions=False,
        check_regressions=False,
    )

    result = validate(inputs, options)
    assert result.verdict == Verdict.PASS
    assert result.verdict_reason
    assert result.execution_time_ms > 0
    output = json.loads(result.to_json())
    assert output["validation_result"]["summary"] == result.to_dict()["validation_result"]["summary"]
    assert output["validation_result"]["verdict"] == "pass"

    assert "validation_result" in output
    vr = output["validation_result"]

    assert "version" in vr
    assert "timestamp" in vr
    assert "input_file" in vr
    assert "verdict" in vr
    assert "metrics" in vr
    assert "invariants" in vr
    assert "assertions" in vr
    assert "regressions" in vr
    assert "summary" in vr

    inv = vr["invariants"]
    assert "total" in inv
    assert "passed" in inv
    assert "warned" in inv
    assert "failed" in inv
    assert "results" in inv

    assertions = vr["assertions"]
    assert "total" in assertions
    assert "passed" in assertions
    assert "failed" in assertions
    assert "results" in assertions

    reg = vr["regressions"]
    assert "compared" in reg
    assert "golden_file" in reg
    assert "total" in reg
    assert "within_tolerance" in reg
    assert "exceeded_tolerance" in reg
    assert "results" in reg

    summary = vr["summary"]
    assert "verdict_reason" in summary
    assert "execution_time_ms" in summary
