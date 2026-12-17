from importlib import import_module
from types import SimpleNamespace

import pytest

from adapters.ast_to_removal import ast_to_removal_intents
from adapters.removal_to_planner import removal_intents_to_planner_input
from cam.config import Config
from cam.model.machine import Machine
from cam.model.stock import Stock
from cam.moves import CutMove, RapidMove
from cam.planner.passes import plan_passes
from cam.planner.passes.tools import normalize_tool_entries
from domains import Bounds2D
from pml.yaml_parser import parse_pml_yaml
from resolution.layout_resolver import resolve_layout


@pytest.mark.parametrize("fail", [False, True], ids=["coordinates", "native-error"])
def test_planner_receives_layout(monkeypatch, fail):
    native = import_module("cam.native._native")
    layout = resolve_layout(
        parse_pml_yaml("""
Sheet: {width: 400mm, height: 600mm, thickness: 19mm}
children:
  - Inset:
      distance: 25mm
      children:
        - Rect:
            id: panel
            feature: {type: pocket, depth: 6mm}
""")
    )
    intents = ast_to_removal_intents(layout)
    assert [x.bounds for x in intents] == [Bounds2D(25, 375, 25, 575)]
    received = []
    original = native.plan_pocket

    def record(face, tool, *args, **kwargs):
        received.append((set(face["outer"]), face["depth"], face["safe_z"], tool.diameter))
        if fail:
            raise RuntimeError("native pocket planning failed")
        return original(face, tool, *args, **kwargs)

    monkeypatch.setattr(native, "plan_pocket", record)

    def plan():
        return plan_passes(
            removal_intents_to_planner_input(intents),
            config=Config(pocket_finish_perimeter=False),
            tool_db=normalize_tool_entries(
                [dict(name="10mm", diameter=10.0, kind="flat", rpm=12000, feed_xy=900, feed_z=300)]
            ),
            machine=Machine(),
            stock=Stock(400, 600, 19),
        )

    if fail:
        with pytest.raises(RuntimeError, match="native pocket planning failed"):
            plan()
        return
    passes, _, _, errors = plan()
    assert not errors
    assert received == [({(25, 25), (375, 25), (375, 575), (25, 575)}, 6, 5, 10)]
    coords = {
        (m.x, m.y)
        for p in passes
        for m in p.moves
        if isinstance(m, (RapidMove, CutMove)) and m.x is not None and m.y is not None
    }
    assert {(30, 30), (370, 30), (370, 570), (30, 570)} <= coords


def test_native_pocket_rejects_incomplete_coordinate():
    tool = SimpleNamespace(diameter=10, rpm=12000, feed_xy=900, feed_z=300)
    with pytest.raises(ValueError, match="2 elements"):
        import_module("cam.native._native").plan_pocket({"outer": [(1,)]}, tool, 4)
