from __future__ import annotations

import pytest

from adapters.ast_to_removal import ast_to_removal_intents
from adapters.removal_to_planner import removal_intents_to_planner_input
from cam.config import Config
from cam.model.machine import Machine
from cam.model.stock import Stock
from cam.planner.passes import plan_passes
from cam.planner.passes.tools import normalize_tool_entries
from cam.post.gcode import write_gcode
from nesting import nest_and_generate

TEST_TOOL_DB = [
    {
        "name": "1_4_endmill",
        "diameter": 6.35,
        "kind": "flat",
        "rpm": 12000,
        "feed_xy": 800,
        "feed_z": 280,
    },
]


@pytest.mark.parametrize(
    "parts,width,height,sheet_count,pockets",
    [
        pytest.param([{"name": "panel", "width_mm": 200, "height_mm": 150}], 500, 500, 1, 0, id="single"),
        pytest.param(
            [
                {"name": "door", "width_mm": 300, "height_mm": 400, "quantity": 2},
                {"name": "drawer", "width_mm": 150, "height_mm": 100, "quantity": 3},
            ],
            1000,
            800,
            1,
            0,
            id="mixed",
        ),
        pytest.param(
            [
                {
                    "name": "cabinet_door",
                    "width_mm": 400,
                    "height_mm": 600,
                    "template": "shaker",
                    "template_params": {"stile_w": 50, "panel_recess": 6},
                }
            ],
            600,
            800,
            1,
            1,
            id="recess",
        ),
        pytest.param(
            [{"name": "large_panel", "width_mm": 400, "height_mm": 400, "quantity": 5}], 500, 500, 5, 0, id="separate"
        ),
    ],
)
def test_each_nested_sheet_reaches_cutting_moves(parts, width, height, sheet_count, pockets):
    result = nest_and_generate(
        parts=parts,
        sheet_width_mm=width,
        sheet_height_mm=height,
        sheet_thickness_mm=19,
        kerf_mm=6.35,
        output_format="ast",
    )
    assert len(result["output"]) == result["total_sheets"] == sheet_count
    expected = sorted(f"{p['name']}_{i}_" for p in parts for i in range(p.get("quantity", 1)))
    ids: list[str] = []
    for ast in result["output"]:
        assert (ast.sheet.width_mm, ast.sheet.height_mm, ast.sheet.thickness_mm) == (width, height, 19)
        features = [item.feature.type for item in ast.items if item.feature]
        assert features.count("pocket") == pockets
        intents = ast_to_removal_intents(ast)
        sheet_ids = {intent.part_id for intent in intents}
        for part_id in sheet_ids:
            assert part_id is not None
            ids.append(part_id)
        assert features.count("profile") == len(sheet_ids)
        planner_input = removal_intents_to_planner_input(intents, kerf_width_mm=6.35)
        assert len(planner_input.profiles) == len(sheet_ids)
        assert len(planner_input.pockets) == pockets
        passes, *_ = plan_passes(
            planner_input,
            config=Config(),
            tool_db=normalize_tool_entries(TEST_TOOL_DB),
            machine=Machine(name="default_grbl"),
            stock=Stock(width=width, height=height, thickness=19),
            safe_z=6.0,
        )
        assert passes
        for planned in passes:
            lines = write_gcode(planned.moves, safe_z=planned.setup.safe_z).splitlines()
            assert any(line.startswith("G1 ") and ("X" in line or "Y" in line) for line in lines)
            assert any(line.startswith("G1 ") and "Z-" in line for line in lines)
    assert sorted(ids) == expected
