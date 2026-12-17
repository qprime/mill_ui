from pathlib import Path

import pytest

from adapters.ast_to_removal import ast_to_removal_intents
from cam.moves import CutMove, RapidMove, RetractMove, SetRpmMove
from cam.planner.passes.pen import PlotError, plan_pen
from cam.planner.passes.tools import ToolSelection
from config.machine_loader import CNCMachine2D, MachineConfig
from pml import parse_pml


def _plot(clearance):
    plate = parse_pml((Path(__file__).parents[2] / "fixtures" / "plate.pml.yml").read_text())
    outlines = [i for i in ast_to_removal_intents(plate) if i.hint_type in ("profile", "pocket")]
    return plan_pen(
        outlines,
        tool=ToolSelection("marker", 0.5, "pen", 0, 800, 200),
        sheet=plate.sheet,
        machine=MachineConfig(
            machine=CNCMachine2D(
                name="plot", envelope_x_min=0, envelope_x_max=250, envelope_y_min=0, envelope_y_max=180
            ),
            cutting_preset="test",
        ),
        y_origin="front",
        clearance_mm=clearance,
    )


def test_pen_lifts_before_crossing_between_plate_outlines():
    plan = _plot(0.0409)
    assert [(f.intent.original_id, f.intent.depth_mm()) for f in plan.features] == [("plate", 19), ("plate_recess", 3)]
    assert not any(isinstance(m, SetRpmMove) for m in plan.moves)
    motion = [m for m in plan.moves if isinstance(m, (CutMove, RapidMove, RetractMove))]
    (transfer,) = [i for i, m in enumerate(motion) if isinstance(m, RapidMove)]
    assert motion[transfer - 1 : transfer + 2] == [RetractMove(0.041), RapidMove(x=60, y=110), CutMove(z=0, feed=200)]
    assert motion[-1] == RetractMove(0.041)
    assert [(m.x, m.y) for m in motion if isinstance(m, CutMove) and m.x is not None] == [
        (200, 140),
        (200, 20),
        (20, 20),
        (20, 140),
        (160, 110),
        (160, 50),
        (60, 50),
        (60, 110),
    ]
    assert all(m.z is None or m.z >= 0 for m in motion)


def test_pen_clearance_rounding_below_sender_minimum_is_rejected():
    with pytest.raises(PlotError, match=r"0\.041"):
        _plot(0.0401)
