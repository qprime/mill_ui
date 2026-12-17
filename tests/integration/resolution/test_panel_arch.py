"""Independent span and rise from authored Arch to placed pocket outlines."""

import math
from xml.etree import ElementTree

import pytest
from shapely.geometry import LineString, Point

from adapters.ast_to_removal import ast_to_removal_intents
from cam.pipeline import run_pipeline
from cli.nest import nest_machining_job
from layout_ast.layout import Sheet
from pml.yaml_formatter import format_nest_yaml, format_pml_yaml
from pml.yaml_parser import NestParseError, PMLParseError, parse_nest_yaml, parse_pml_yaml
from resolution.layout_resolver import resolve_layout
from templates.loader import bind_template, load_pml_template

_SHEET = "Sheet: {width: 200, height: 300, thickness: 19}\nchildren:\n"


@pytest.mark.parametrize("shape", ["cathedral", "eyebrow"])
def test_literal_arch_round_trip(shape):
    source = (
        _SHEET
        + f"""
  - Arch:
      id: field
      label: Recess
      shape: {shape}
      span: "85.25%"
      rise: 38.1mm
      width: 160mm
      height: 250mm
      feature: {{type: pocket, depth: 5mm}}
"""
    )
    ast = parse_pml_yaml(source)
    text = format_pml_yaml(ast)
    assert parse_pml_yaml(text) == ast
    assert format_pml_yaml(parse_pml_yaml(text)) == text
    (intent,) = ast_to_removal_intents(resolve_layout(ast))
    assert intent.bounds.center == (100, 150)
    assert intent.bounds.width == 160
    assert intent.bounds.height == 250


@pytest.mark.parametrize("shape", ["cathedral", "eyebrow"])
@pytest.mark.parametrize(
    ("width", "height", "overrides", "curved_width", "rise"),
    [
        pytest.param(381, 609.6, {}, 279.4, 22.225, id="defaults"),
        pytest.param(381, 609.6, {"arch_span": "85%"}, 237.49, 22.225, id="span"),
        pytest.param(381, 609.6, {"arch_rise": 38.1}, 279.4, 38.1, id="rise"),
        pytest.param(381, 609.6, {"arch_span": "85%", "arch_rise": 38.1}, 237.49, 38.1, id="both"),
        pytest.param(304.8, 457.2, {}, 203.2, 22.225, id="small"),
        pytest.param(457.2, 762, {}, 355.6, 22.225, id="large"),
    ],
)
def test_arched_panel_geometry(shape, width, height, overrides, curved_width, rise):
    ast, params = bind_template(
        *load_pml_template("arched_panel"), {"arch_shape": shape, **overrides}, Sheet(width, height, 19)
    )
    assert params["arch_span"] == overrides.get("arch_span", "100%")
    assert parse_pml_yaml(format_pml_yaml(ast)) == ast
    profile, pocket = ast_to_removal_intents(resolve_layout(ast))
    assert profile.bounds.center == pytest.approx((width / 2, height / 2))
    assert pocket.bounds.center == pytest.approx(profile.bounds.center)
    assert pocket.depth_profile.z_bottom == -5
    points = pocket.shape_geometry.points
    assert points and len(set(points)) == len(points)
    side, top = width / 2 - 50.8, height / 2 - 50.8
    a, shoulder = curved_width / 2, top - rise
    assert points[0] == pytest.approx((-side, -top))
    assert points[1] == pytest.approx((side, -top))
    roof = points[2:]
    assert roof[0] == pytest.approx((side, shoulder))
    assert roof[-1] == pytest.approx((-side, shoulder))
    assert roof[len(roof) // 2] == pytest.approx((0, top))
    assert roof[1 if "arch_span" in overrides else 0] == pytest.approx((a, shoulder))
    for (x, y), (mx, my) in zip(roof, reversed(roof), strict=True):
        assert (x, y) == pytest.approx((-mx, my), abs=1e-9)

    # Sample independently of the resolver's vertices, including between chords.
    outline = LineString(roof)
    radius = (a**2 + rise**2) / (2 * rise)
    for i in range(201):
        x = a * (i / 100 - 1)
        if shape == "cathedral":
            y = rise * (1 + math.cos(math.pi * x / a)) / 2
        else:
            y = math.sqrt(radius**2 - x**2) - (radius - rise)
        assert outline.distance(Point(x, shoulder + y)) <= 0.01


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ("width: 180, height: 250, radius: 50, span: 80%", "radius"),
        ("radius: 50, shape: eyebrow, span: 80%, rise: 25", "radius"),
        ("radius: 50, rise: 25", "radius"),
        ("width: 180, height: 250", "radius"),
        ("width: .inf, height: 250, radius: 50", "width"),
        ("width: 180, height: 250, radius: .nan", "radius"),
        ("shape: pointed, span: 100%, rise: 25", "shape"),
        ("shape: [cathedral], span: 100%, rise: 25", "shape"),
        ("span: 85%, rise: 25", "shape"),
        ("shape: cathedral, rise: 25", "span"),
        ("shape: cathedral, span: 85%", "rise"),
        ("shape: cathedral, span: 80mm, rise: 25", "span"),
        ("shape: cathedral, span: 80, rise: 25", "span"),
        ("shape: eyebrow, span: 0%, rise: 25", "span"),
        ("shape: eyebrow, span: -1%, rise: 25", "span"),
        ("shape: eyebrow, span: 100.1%, rise: 25", "span"),
        ("shape: eyebrow, span: NaN%, rise: 25", "span"),
        ("shape: eyebrow, span: inf%, rise: 25", "span"),
        ("shape: cathedral, span: 100%, rise: .inf", "rise"),
        ("shape: cathedral, span: 100%, rise: .nan", "rise"),
        ("shape: cathedral, span: 100%, rise: true", "rise"),
        ("shape: cathedral, span: 100%, rise: 0", "rise"),
        ("shape: cathedral, span: 100%, rise: -1", "rise"),
    ],
)
def test_invalid_arch_fields(fields, message):
    with pytest.raises(PMLParseError, match=message):
        parse_pml_yaml(_SHEET + "  - Arch: {" + fields + "}")


@pytest.mark.parametrize(
    ("shape", "rise", "constraint"),
    [("cathedral", 260, "height"), ("cathedral", 261, "height"), ("eyebrow", 40.01, "half-span")],
)
def test_arch_must_fit_after_frame(shape, rise, constraint):
    ast = parse_pml_yaml(
        _SHEET
        + f"""
  - Frame:
      width: 20
      children:
        - Arch: {{shape: {shape}, span: 50%, rise: {rise}}}
"""
    )
    with pytest.raises(ValueError, match=constraint):
        resolve_layout(ast)


def test_eyebrow_allows_semicircle_limit():
    ast, _ = bind_template(
        *load_pml_template("arched_panel"),
        {"arch_shape": "eyebrow", "arch_span": "85%", "arch_rise": 118.745},
        Sheet(381, 609.6, 19),
    )
    _, intent = ast_to_removal_intents(resolve_layout(ast))
    points = intent.shape_geometry.points
    assert points
    for x, y in points[3:-1]:
        assert math.hypot(x, y - (254 - 118.745)) == pytest.approx(118.745)


def test_very_low_rise_survives_dimension_formatting():
    ast = parse_pml_yaml(_SHEET + "  - Arch: {shape: eyebrow, span: 100%, rise: 0.00001mm}")
    assert parse_pml_yaml(format_pml_yaml(ast)) == ast


def test_rise_cannot_use_the_entire_clear_height():
    ast, _ = bind_template(*load_pml_template("arched_panel"), {"arch_rise": 508}, Sheet(381, 609.6, 19))
    with pytest.raises(ValueError, match="height"):
        resolve_layout(ast)


@pytest.mark.parametrize("value", ['"not-a-number%"', '"1e999%"', ".inf", "true"])
def test_bad_nest_argument_fails_before_template_substitution(value):
    with pytest.raises(NestParseError, match="arch_span"):
        parse_nest_yaml(f"""
Nest:
  algorithm: maxrects
  Sheet: {{width: 475, height: 700, thickness: 19}}
  parts:
    - name: door
      width: 381
      height: 609.6
      template:
        name: arched_panel
        params: {{arch_span: {value}}}
""")


@pytest.mark.usefixtures("machining_config")
@pytest.mark.parametrize("shape", ["cathedral", "eyebrow"])
@pytest.mark.parametrize("rotated", [False, True])
def test_nested_pocket_and_blueprint_use_the_local_outline(shape, rotated):
    width, height = (700, 475) if rotated else (475, 700)
    job = parse_nest_yaml(f"""
Nest:
  algorithm: maxrects
  Sheet: {{width: {width}, height: {height}, thickness: 19}}
  parts:
    - name: door
      width: 381
      height: 609.6
      template:
        name: arched_panel
        params: {{arch_shape: {shape}, arch_span: "85%", arch_rise: 38.1mm}}
""")
    assert parse_nest_yaml(format_nest_yaml(job)) == job
    params = job.parts[0].template_params
    assert params["arch_span"] == "85%"
    local, _ = bind_template(*load_pml_template("arched_panel"), params, Sheet(381, 609.6, 19))
    _, pocket = ast_to_removal_intents(resolve_layout(local))
    expected = pocket.shape_geometry.points
    assert expected
    if rotated:
        expected = tuple((-y, x) for x, y in expected)

    packed, context = nest_machining_job(job)
    (sheet,) = packed["output"]
    result = run_pipeline(sheet, context=context)
    assert not result.errors
    assert result.gcode and result.svg
    profile, placed = result.intents
    assert placed.part_id == profile.part_id
    assert placed.bounds.center == pytest.approx(profile.bounds.center)
    assert placed.shape_geometry.points == expected
    (cut,) = (p for p in result.passes if p.op == "pocket")
    assert cut.cut_move_count and any(placed.original_id in ids for _, _, ids in cut.move_ranges)

    path = ElementTree.fromstring(result.svg).find(f".//*[@id='{placed.original_id}']")
    assert path is not None
    commands = path.attrib["d"].split()
    cx, cy = placed.bounds.center
    margin = job.margin_mm
    for x, y, (dx, dy) in zip(commands[1::3], commands[2::3], expected, strict=True):
        assert float(x) == pytest.approx(margin + cx + dx, abs=0.00051)
        assert float(y) == pytest.approx(height - margin - cy - dy, abs=0.00051)
