import pytest

from cam.moves import CutMove, RapidMove, RetractMove, SetRpmMove
from cam.post.gcode import write_gcode
from validation.core import Verdict
from validation.invariants.gcode_invariants import check_gcode_invariants_from_content
from validation.metrics.gcode_metrics import extract_gcode_metrics_from_content


def _program():
    return write_gcode(
        [
            SetRpmMove(12000),
            RapidMove(11.1254, 17, 7),
            CutMove(z=-1.25, feed=150),
            CutMove(x=14.1254, y=21, feed=500),
            RetractMove(7),
            RapidMove(x=40, y=55),
            CutMove(z=-2, feed=150),
            RetractMove(7),
        ],
        safe_z=7,
    )


def test_absolute_mm_program_preserves_modal_position_feed_and_order():
    lines = _program().splitlines()
    assert lines[:5] == ["(begin)", "G90", "G21", "G17", "G94"]
    assert lines[5] == "M3 S12000"
    axes = {}
    path = []
    for line in lines:
        command, *words = line.split()
        if command in ("G0", "G1"):
            axes.update({word[0]: float(word[1:]) for word in words})
            path.append((command, axes["X"], axes["Y"], axes["Z"], axes.get("F")))
    assert path == [
        ("G0", 11.125, 17, 7, None),
        ("G1", 11.125, 17, -1.25, 150),
        ("G1", 14.125, 21, -1.25, 500),
        ("G0", 14.125, 21, 7, 500),
        ("G0", 40, 55, 7, 500),
        ("G1", 40, 55, -2, 150),
        ("G0", 40, 55, 7, 150),
    ]
    assert lines[-3:] == ["M5", "M2", "(end)"]


@pytest.mark.parametrize("retract", [True, False], ids=["safe", "missing-lift"])
def test_transfer_clearance_and_metrics_agree(retract):
    program = _program()
    if not retract:
        program = program.replace("G0 Z7.000\n", "", 1)
    metrics = extract_gcode_metrics_from_content(program)
    assert metrics.motion.total_feed_distance_mm == pytest.approx(8.25 + 5 + (9 if retract else 0.75))
    assert metrics.motion.g0_count == (4 if retract else 3)
    checks = {r.id: r.status for r in check_gcode_invariants_from_content(program, safe_z_mm=7, max_stepdown_mm=10)}
    assert checks["GCODE_PARSEABLE"] == Verdict.PASS
    assert checks["GCODE_SAFE_Z_RESPECTED"] == (Verdict.PASS if retract else Verdict.FAIL)


def test_inch_output_selects_inch_mode_and_metrics_warn_about_units():
    program = write_gcode([RapidMove(1.23456, 2, 0.5)], unit="inch", prec=4, safe_z=0.5)
    assert "G20" in program.splitlines() and "G21" not in program.splitlines()
    assert "G0 X1.2346 Y2.0000 Z0.5000" in program.splitlines()
    with pytest.warns(RuntimeWarning, match="inch mode"):
        extract_gcode_metrics_from_content(program)
