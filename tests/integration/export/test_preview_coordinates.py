import re
import xml.etree.ElementTree as ET

import pytest

from cam.pipeline import run_pipeline
from cam.plot import PlotOptions, compile_plot
from config.machine_loader import CNCMachine2D, MachineConfig, Pen
from nesting.layout_generator import sheet_layout_to_ast
from nesting.types import NestedPart, PartSpec, SheetLayout, SheetSpec
from pml import parse_pml


def _layout(placed):
    if placed:
        part = NestedPart(
            PartSpec(name="off", width_mm=30, height_mm=80), x_mm=70, y_mm=55, rotated=True, instance_id=2
        )
        sheet = SheetSpec(220, 160, 19, margin_mm=10, kerf_mm=3.175)
        return sheet_layout_to_ast(SheetLayout(sheet, (part,))), "off_2_rect", "off"
    return (
        parse_pml("""
Sheet: {width: 220mm, height: 160mm, thickness: 19mm, margin: 10mm, material: mdf}
children:
  - Rect:
      id: offset
      at: {x: 60mm, y: 45mm, width: 80mm, height: 30mm}
      feature: {type: profile, side: outside, depth: through}
"""),
        "offset",
        "offset",
    )


def _feed_bounds(program):
    points = re.findall(r"^G1 X(-?[0-9.]+) Y(-?[0-9.]+)", program, re.MULTILINE)
    assert points
    xs = [float(x) for x, _ in points]
    ys = [float(y) for _, y in points]
    return min(xs), max(xs), min(ys), max(ys)


def _rect(root, identity):
    element = root.find(f".//*[@id='{identity}']")
    assert element is not None
    return tuple(float(element.attrib[key]) for key in ("x", "y", "width", "height"))


@pytest.mark.parametrize("placed", [False, True], ids=["authored", "quarter-turn"])
@pytest.mark.parametrize("origin,top,first,last", [("front", 40, 120, 90), ("back", 90, 40, 70)])
def test_preview_matches_milling_and_pen_coordinates(machining_config, placed, origin, top, first, last):
    ast, identity, name = _layout(placed)
    result = run_pipeline(ast, kerf_mm=3.175, y_origin=origin)
    assert not result.errors
    assert result.svg
    root = ET.fromstring(result.svg)
    assert _rect(root, identity) == (30, top, 80, 30)
    label = root.find(f".//*[@id='{identity}_label']")
    assert label is not None and label.text == name
    assert (float(label.attrib["x"]), float(label.attrib["y"])) == (70, top + 15)
    dimensions = root.find(".//*[@id='DIMENSIONS']")
    assert dimensions is not None
    assert {"80.0mm", "30.0mm"} <= {e.text for e in dimensions.iter()}
    radius = 1.5875
    assert _rect(root, identity + "_toolpath") == pytest.approx(
        (30 - radius, top - radius, 80 + 2 * radius, 30 + 2 * radius), abs=0.001
    )
    (program,) = result.gcode.values()
    assert _feed_bounds(program) == pytest.approx(
        (30 - radius, 110 + radius, min(first, last) - radius, max(first, last) + radius), abs=0.001
    )
    machine = MachineConfig(machine=CNCMachine2D("plot", 0, 300, 0, 300), cutting_preset="test")
    pen = compile_plot(ast, machine, Pen("marker", "marker", 0.4, 800, 200), PlotOptions(y_origin=origin))
    assert pen.review.entry_xy_mm == (30, first)
    preview = ET.fromstring(pen.svg)
    group = preview.find("{*}g")
    assert group is not None
    transform = re.fullmatch(r"translate\(0,([0-9.]+)\) scale\(1,-1\)", group.attrib["transform"])
    assert transform and float(transform[1]) == 160
    (outline,) = group.findall("{*}polyline")
    points = [tuple(map(float, point.split(","))) for point in outline.attrib["points"].split()]
    assert points == [(30, first), (110, first), (110, last), (30, last), (30, first)]
    assert _feed_bounds(pen.gcode) == (30, 110, min(first, last), max(first, last))
