from __future__ import annotations

import json
import subprocess
import sys
from itertools import pairwise
from math import hypot, sqrt
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest
from shapely.geometry import LineString, Point, Polygon, box

pytestmark = pytest.mark.usefixtures("machining_config")

SIMPLE_PROFILE_PML = """Sheet:
  width: 450mm
  height: 650mm
  thickness: 19mm
  material: mdf
children:
- Rect:
    id: part
    feature:
      type: profile
      depth: through
      side: outside
    at:
      x: 225mm
      y: 325mm
      width: 200mm
      height: 150mm
"""


def _write_simple_profile(tmp_path: Path) -> Path:
    source = tmp_path / "part.pml.yml"
    source.write_text(SIMPLE_PROFILE_PML)
    return source


def _run_cli(args: list[str], check: bool = True) -> subprocess.CompletedProcess:
    result = subprocess.run(
        [sys.executable, *args],
        capture_output=True,
        text=True,
        cwd=Path(__file__).parents[3],
    )
    if check and result.returncode != 0:
        raise AssertionError(f"CLI failed with code {result.returncode}:\n{result.stderr}")
    return result


def test_export_blueprint_produces_svg(tmp_path: Path):

    output_path = tmp_path / "out"
    result = _run_cli(
        [
            "-m",
            "cli.mill",
            "--input",
            str(_write_simple_profile(tmp_path)),
            "--out",
            str(output_path),
            "--theme",
            "dark",
        ]
    )

    assert result.returncode == 0
    preview = ET.parse(output_path / "part.pml.svg").getroot()
    assert preview.find(".//*[@id='part']") is not None
    summary = json.loads((output_path / "machining_summary.json").read_text())
    metrics = json.loads((output_path / "metrics.json").read_text())
    assert not metrics["errors"]
    (program,) = summary["files"]
    assert {p.name for p in output_path.glob("*.nc")} == {program["filename"]}
    assert (output_path / program["filename"]).read_text().splitlines()[-2:] == ["M2", "(end)"]


@pytest.mark.parametrize("kind", ["layout", "assembly"])
def test_project_scaffold_protects_authored_source(tmp_path, monkeypatch, kind):
    monkeypatch.setenv("MILL_UI_PROJECTS", str(tmp_path))
    args = ["-m", "cli.mill", "--project", "project", "--init_project", kind, "--sheet", "800x600", "--thickness", "19"]
    _run_cli(args)
    source = tmp_path / "project" / "layout.pml.yml"
    scaffold = source.read_text()
    assert "margin: 10mm" in scaffold
    if kind == "layout":
        assert "working_width: 780mm" in scaffold and "working_height: 580mm" in scaffold
    else:
        assert "width: 800mm" in scaffold and "height: 600mm" in scaffold and "type: box" in scaffold
    source.write_text(SIMPLE_PROFILE_PML)
    failure = _run_cli(args, check=False)
    assert failure.returncode == 1 and "already exists" in failure.stderr
    assert source.read_text() == SIMPLE_PROFILE_PML
    if kind == "layout":
        formatted = tmp_path / "formatted.pml.yml"
        _run_cli(["-m", "cli.convert_layout", str(source), "-o", str(formatted)])
        assert "through" in formatted.read_text()
        _run_cli(["-m", "cli.mill", "--project", "project", "--input", source.name])
        assert (source.parent / "output" / "layout.pml.svg").is_file()


@pytest.mark.parametrize(
    ("extra_args", "expected_tail"),
    [
        pytest.param([], ["G0 Z3.000", "M5", "M2", "(end)"], id="default"),
        pytest.param(
            ["--park", "--work-offset", "5", "10", "-30"],
            ["G0 Z3.000", "G0 Z18.000", "G0 X0.000 Y0.000", "M5", "M2", "(end)"],
            id="profile_height",
        ),
        pytest.param(
            ["--park", "--work-offset", "5", "10", "-30", "--park-z", "25"],
            ["G0 Z3.000", "G0 Z25.000", "G0 X0.000 Y0.000", "M5", "M2", "(end)"],
            id="override",
        ),
    ],
)
def test_milling_parking_is_opt_in(tmp_path: Path, extra_args: list[str], expected_tail: list[str]):
    output = tmp_path / "out"
    source = _write_simple_profile(tmp_path)
    _run_cli(["-m", "cli.mill", "--input", str(source), "--out", str(output), *extra_args])

    (program,) = output.glob("*.nc")
    lines = program.read_text().splitlines()
    assert lines[-len(expected_tail) :] == expected_tail
    if not extra_args:
        assert "G0 X0.000 Y0.000" not in lines
        assert "G0 Z18.000" not in lines


@pytest.mark.parametrize(
    ("extra_args", "missing_z_min", "diagnostic"),
    [
        pytest.param([], False, "--work-offset X Y Z", id="missing_offset"),
        pytest.param(["--work-offset", "0", "0", "-30"], True, "envelope.z_min", id="missing_z_limit"),
        pytest.param(["--work-offset", "0", "0", "-30", "--park-z", "100"], False, "machine Z70", id="out_of_travel"),
    ],
)
def test_rejected_parking_leaves_no_program(
    tmp_path: Path, machining_config: Path, extra_args: list[str], missing_z_min: bool, diagnostic: str
):
    if missing_z_min:
        profile = machining_config / "cnc" / "test_router.yml"
        profile.write_text(profile.read_text().replace("  z_min: -77\n", ""))
    source = _write_simple_profile(tmp_path)
    output = tmp_path / "out"
    output.mkdir()
    (output / "old.nc").write_text("M2\n")
    result = _run_cli(
        ["-m", "cli.mill", "--input", str(source), "--out", str(output), "--park", *extra_args],
        check=False,
    )
    assert result.returncode == 3, result.stderr
    assert diagnostic in result.stderr
    assert list(output.glob("*.nc")) == []


def test_cli_missing_input_fails(tmp_path):

    result = _run_cli(
        [
            "-m",
            "cli.mill",
            "--input",
            str(tmp_path / "absent.pml.yml"),
            "--out",
            str(tmp_path / "output"),
        ],
        check=False,
    )

    assert result.returncode == 1
    assert not list(tmp_path.rglob("*.nc"))
    assert "not found" in result.stderr.lower() or "error" in result.stderr.lower()


def test_cli_invalid_format_fails(tmp_path: Path):
    invalid_file = tmp_path / "layout.xyz"
    invalid_file.write_text("invalid content")

    result = _run_cli(
        ["-m", "cli.mill", "--input", str(invalid_file), "--out", str(tmp_path / "out")],
        check=False,
    )

    assert result.returncode == 1, result.stderr
    assert "unsupported input format" in result.stderr.lower()


OUT_OF_BOUNDS_PML = """Sheet:
  width: 300mm
  height: 200mm
  thickness: 19mm
  margin: 10mm
  material: mdf
children:
- Rect:
    id: part
    feature:
      type: profile
      depth: through
      side: outside
    at:
      x: 52mm
      y: 100mm
      width: 100mm
      height: 50mm
"""


def test_cli_design_error_exits_3_and_lists_errors(tmp_path: Path):
    source = tmp_path / "part.pml.yml"
    source.write_text(OUT_OF_BOUNDS_PML)
    out_dir = tmp_path / "out"

    result = _run_cli(["-m", "cli.mill", "--input", str(source), "--out", str(out_dir)], check=False)

    assert result.returncode == 3, result.stderr
    metrics = json.loads((out_dir / "metrics.json").read_text())
    assert any("margin zone" in error for error in metrics["errors"]), metrics["errors"]
    assert (out_dir / "part.pml.svg").exists()


def _read_plot(out: Path):
    review = json.loads(next(out.glob("*.plot.json")).read_text())
    preview = ET.parse(out / review["preview"]).getroot()
    program = (out / review["program"]).read_text()
    marks = preview.find("{*}g")
    assert marks is not None
    strokes = [
        [tuple(map(float, point.split(","))) for point in path.attrib["points"].split()]
        for path in marks.findall("{*}polyline")
    ]
    assert float(marks.attrib["stroke-width"]) == review["mark_width_mm"]
    assert review["schema_version"] == 1
    assert review["machine_profile"] in {"test_router", "plot_router"}
    assert review["work_coordinate_system"] == "G54"
    assert review["spindle"] == "off"
    assert review["start_z_mm"] == 0
    assert tuple(review["entry_xy_mm"]) == strokes[0][0]
    x, y = (float(axis) for axis in review["entry_xy_mm"])
    z = review["start_z_mm"]
    motion = []
    drawn = []
    for line in program.splitlines():
        words = line.split()
        if words[0] in {"G0", "G1"}:
            motion.append(line)
            axes = {word[0]: float(word[1:]) for word in words[1:]}
            if "Z" in axes:
                assert "X" not in axes and "Y" not in axes
                z = axes["Z"]
                if words[0] == "G0":
                    assert z == review["clearance_mm"]
                else:
                    assert z == 0
                continue
            target = axes["X"], axes["Y"]
            if words[0] == "G1":
                assert z == 0
                drawn.append(((x, y), target))
            else:
                assert z == review["clearance_mm"]
            x, y = target
        else:
            assert words[0] not in {"M3", "M4"}
    assert motion[0].startswith("G1 X")
    assert drawn[0][0] != drawn[0][1]
    assert drawn == [pair for stroke in strokes for pair in pairwise(stroke)]
    assert motion[-1] == f"G0 Z{review['clearance_mm']:.3f}"
    assert (x, y) == strokes[-1][-1]
    return review, preview, strokes, motion


@pytest.mark.parametrize("profile_child", [False, True])
def test_plot_rectangle_closes_on_design_centerline(tmp_path: Path, profile_child: bool):
    source = _write_simple_profile(tmp_path)
    if profile_child:
        source.write_text(
            SIMPLE_PROFILE_PML.replace(
                "    feature:\n      type: profile\n      depth: through\n      side: outside",
                "    children:\n    - Profile: {side: outside, depth: through}",
            )
        )
    out = tmp_path / "plot"
    result = _run_cli(["-m", "cli.mill", "--input", str(source), "--out", str(out), "--plot"])
    assert result.stdout == ""
    review, preview, strokes, motion = _read_plot(out)
    assert strokes == [[(125, 250), (325, 250), (325, 400), (125, 400), (125, 250)]]
    assert len(motion) == 5
    assert review["tool_id"] == "whiteboard-medium"
    start = "Start G54 X125.000 Y250.000 Z0.000 mm"
    assert preview.findtext("{*}text") == start
    assert start in result.stderr


@pytest.mark.parametrize("size", ["diameter: 50mm", "radius: 25mm"])
def test_plot_circle_retains_scale(tmp_path: Path, size: str):
    source = tmp_path / "circle.pml.yml"
    source.write_text(
        "Sheet: {width: 200mm, height: 200mm, thickness: 19mm}\n"
        f"children:\n- Circle: {{id: plotted-circle, {size}}}\n"
    )
    out = tmp_path / "plot"
    _run_cli(["-m", "cli.mill", "--input", str(source), "--out", str(out), "--plot"])
    _, preview, (stroke,), _ = _read_plot(out)
    assert stroke[0] == stroke[-1] == (75, 100)
    xs, ys = zip(*stroke, strict=True)
    assert (min(xs), max(xs), min(ys), max(ys)) == (75, 125, 75, 125)
    assert all(abs((x - 100) ** 2 + (y - 100) ** 2 - 625) < 0.04 for x, y in stroke)
    _, _, width, height = map(float, preview.attrib["viewBox"].split())
    assert float(preview.attrib["width"].removesuffix("mm")) == width
    assert float(preview.attrib["height"].removesuffix("mm")) == height


def test_plot_selects_pen_from_library(tmp_path: Path, machining_config: Path):
    (machining_config / "pens.yml").write_text(
        "pens:\n"
        "  test-fine: {name: Test fine pen, mark_width_mm: 0.4, feed_xy: 250, feed_z: 75}\n"
        "  test-medium: {name: Test medium pen, mark_width_mm: 0.9, feed_xy: 350, feed_z: 90}\n"
    )
    source = _write_simple_profile(tmp_path)
    args = ["-m", "cli.mill", "--input", str(source), "--plot"]
    fine, medium = tmp_path / "fine", tmp_path / "medium"
    for out, tool_id in [(fine, "test-fine"), (medium, "test-medium")]:
        _run_cli([*args, "--out", str(out), "--pen", tool_id])
    fine_review, _, fine_strokes, fine_motion = _read_plot(fine)
    medium_review, _, medium_strokes, medium_motion = _read_plot(medium)
    assert (fine_review["tool_id"], fine_review["mark_width_mm"]) == ("test-fine", 0.4)
    assert (medium_review["tool_id"], medium_review["mark_width_mm"]) == ("test-medium", 0.9)
    assert fine_strokes == medium_strokes
    assert fine_motion[0].endswith("F250.0")
    assert medium_motion[0].endswith("F350.0")

    rejected = tmp_path / "rejected"
    result = _run_cli([*args, "--out", str(rejected), "--pen", "missing"], check=False)
    assert result.returncode == 1
    assert "Available pens: test-fine, test-medium" in result.stderr
    assert not rejected.exists()


@pytest.mark.parametrize(
    ("field", "value"), [("mark_width_mm", 0), ("feed_xy", ".inf"), ("feed_z", "true"), ("feed_z", 0.01)]
)
def test_plot_rejects_invalid_pen_settings(tmp_path: Path, machining_config: Path, field: str, value):
    settings = {"name": "Test pen", "mark_width_mm": 0.4, "feed_xy": 250, "feed_z": 75, field: value}
    fields = "\n".join(f"    {key}: {setting}" for key, setting in settings.items())
    (machining_config / "pens.yml").write_text(f"pens:\n  test-pen:\n{fields}\n")
    source = _write_simple_profile(tmp_path)
    out = tmp_path / "plot"
    result = _run_cli(
        ["-m", "cli.mill", "--input", str(source), "--out", str(out), "--plot", "--pen", "test-pen"], check=False
    )
    assert result.returncode in (1, 3)
    assert "Pen 'test-pen'" in result.stderr and field in result.stderr
    assert not out.exists()


def test_plot_rejection_never_emits_a_program(tmp_path: Path):
    source = tmp_path / "part.pml.yml"
    source.write_text(OUT_OF_BOUNDS_PML.replace("x: 52mm", "x: 40mm"))
    out = tmp_path / "plot"
    result = _run_cli(["-m", "cli.mill", "--input", str(source), "--out", str(out), "--plot"], check=False)
    assert result.returncode == 3
    assert "sheet working area" in result.stderr
    assert not out.exists()


def test_plot_rejects_unsupported_selected_feature(tmp_path: Path):
    source = _write_simple_profile(tmp_path)
    source.write_text(
        SIMPLE_PROFILE_PML
        + """
- Circle:
    id: bore
    diameter: 10mm
    feature: {type: hole, depth: 3mm}
    at: {x: 100mm, y: 100mm}
"""
    )
    out = tmp_path / "plot"
    args = ["-m", "cli.mill", "--plot", "--input", str(source), "--out", str(out)]
    result = _run_cli(args, check=False)
    assert result.returncode == 3, result.stderr
    assert "'bore' has no supported pen layout" in result.stderr
    assert not out.exists()
    _run_cli([*args, "--plot-feature", "part"])
    assert len(_read_plot(out)[2]) == 1


@pytest.mark.parametrize("machine_limit", [False, True])
def test_plot_rejects_out_of_bounds_after_rounding(tmp_path: Path, machining_config: Path, machine_limit: bool):
    source = tmp_path / "part.pml.yml"
    machine = machining_config / "cnc/plot_router.yml"
    travel = "20.0006" if machine_limit else "100"
    machine.write_text(f"name: Plot router\nenvelope: {{x_min: 0, y_min: 0, x_max: {travel}, y_max: 100}}\n")
    margin, position = ("0", "20.0003") if machine_limit else ("10.0004", "10.0003")
    source.write_text(
        f"Sheet: {{width: 140mm, height: 120mm, thickness: 6mm, margin: {margin}mm}}\n"
        f"children:\n- Rect: {{at: {{x: {position}mm, y: 35mm, width: 20.00049mm, height: 20mm}}}}\n"
    )
    out = tmp_path / "plot"
    result = _run_cli(
        ["-m", "cli.mill", "--plot", "--input", str(source), "--out", str(out), "--machine", "plot_router"],
        check=False,
    )
    assert result.returncode == 3
    assert ("X span" if machine_limit else "sheet working area") in result.stderr
    assert not out.exists()


def test_plot_uses_machine_span_without_assuming_g54_offset_or_requiring_a_preset(
    tmp_path: Path, machining_config: Path
):
    (machining_config / "cnc/plot_router.yml").write_text(
        "name: Plot router\nenvelope: {x_min: -400, y_min: -400, x_max: 0, y_max: 0}\n"
    )
    source = tmp_path / "part.pml.yml"
    source.write_text(
        "Sheet: {width: 500mm, height: 120mm, thickness: 6mm, material: paper}\n"
        "children:\n- Rect: {at: {x: 60mm, y: 60mm, width: 20mm, height: 20mm}}\n"
    )
    out = tmp_path / "plot"
    _run_cli(["-m", "cli.mill", "--plot", "--input", str(source), "--out", str(out), "--machine", "plot_router"])
    assert _read_plot(out)[0]["entry_xy_mm"] == [50, 50]


@pytest.mark.parametrize("height", ["0", "0.0004", "0.001", "0.040", "0.0404", "nan", "78"])
def test_plot_rejects_invalid_clearance(tmp_path: Path, height: str):
    source = _write_simple_profile(tmp_path)
    out = tmp_path / "plot"
    result = _run_cli(
        ["-m", "cli.mill", "--input", str(source), "--out", str(out), "--plot", "--plot-clearance", height],
        check=False,
    )
    assert result.returncode == 3
    assert "Plot clearance" in result.stderr
    assert not out.exists()


def test_plot_accepts_clearance_that_rounds_to_sender_minimum(tmp_path: Path):
    source = _write_simple_profile(tmp_path)
    out = tmp_path / "plot"
    _run_cli(["-m", "cli.mill", "--input", str(source), "--out", str(out), "--plot", "--plot-clearance", "0.0406"])
    review, _, _, motion = _read_plot(out)
    assert review["clearance_mm"] == 0.041
    assert motion[-1] == "G0 Z0.041"


@pytest.mark.parametrize("scenario", ["unsupported_input", "multiple_inputs", "existing_output"])
def test_plot_input_and_output_errors_exit_one(tmp_path: Path, scenario: str):
    source = _write_simple_profile(tmp_path)
    out = tmp_path / "plot"
    if scenario == "unsupported_input":
        source = source.rename(tmp_path / "part.nest.yml")
    elif scenario == "multiple_inputs":
        (tmp_path / "second.pml.yml").write_text(SIMPLE_PROFILE_PML)
        source = tmp_path
    else:
        out.mkdir()
        (out / "existing").write_text("keep")
    result = _run_cli(["-m", "cli.mill", "--plot", "--input", str(source), "--out", str(out)], check=False)
    assert result.returncode == 1
    assert not list(out.glob("*.nc"))
    if scenario == "existing_output":
        assert (out / "existing").read_text() == "keep"


@pytest.mark.parametrize(
    ("geometry", "vertices"),
    [
        ("Triangle: {base: 40mm, height: 30mm, feature: {type: profile, depth: through}}", 3),
        ("Polygon: {points: [[20,20],[60,20],[70,40],[40,65],[15,45]], feature: {type: profile, depth: through}}", 5),
    ],
    ids=["triangle", "pentagon"],
)
def test_plot_authored_polygon_preserves_contour(tmp_path: Path, geometry: str, vertices: int):
    source = tmp_path / "polygon.pml.yml"
    source.write_text("Sheet: {width: 150mm, height: 150mm, thickness: 19mm}\nchildren:\n- " + geometry)
    out = tmp_path / "plot"
    _run_cli(["-m", "cli.mill", "--input", str(source), "--out", str(out), "--plot"])
    _, _, (stroke,), _ = _read_plot(out)
    assert len(stroke) == vertices + 1
    assert stroke[0] == stroke[-1]


@pytest.mark.parametrize("kind", ["profile", "pocket"])
def test_plot_rejects_closed_boundary_that_collapses_after_rounding(tmp_path: Path, kind: str):
    source = tmp_path / "collapsed.pml.yml"
    source.write_text(
        "Sheet: {width: 150mm, height: 100mm, thickness: 6mm}\n"
        "children:\n"
        "- Rect:\n"
        "    id: collapsed\n"
        "    at: {x: 30mm, y: 30mm, width: 20mm, height: 0.0004mm}\n"
        f"    feature: {{type: {kind}, depth: 3mm}}\n"
    )
    out = tmp_path / "plot"
    result = _run_cli(["-m", "cli.mill", "--input", str(source), "--out", str(out), "--plot"], check=False)
    assert result.returncode == 3
    assert "'collapsed': closed boundary encloses no area at 0.001 mm output precision" in result.stderr
    assert not out.exists()


def test_plot_blueprint_preserves_selected_box_outline(tmp_path: Path):
    source = tmp_path / "box.svg"
    source.write_text("""<svg xmlns="http://www.w3.org/2000/svg" width="160mm" height="100mm" viewBox="0 0 160 100">
    <path id="ignore" d="M0 0 L5 5"/>
    <path id="left_side" d="M130 69.97 V60 H124 V50 H130 V40 H124 V30 H130 V20 H124 V10
     H26 V20 H20 V30 H26 V40 H20 V50 H26 V60 H20 V69.97 H26 V80 H124 V69.97 Z"/></svg>""")
    out = tmp_path / "plot"
    _run_cli(
        [
            "-m",
            "cli.mill",
            "--input",
            str(source),
            "--out",
            str(out),
            "--plot",
            "--plot-svg-stroke",
            "left_side",
        ]
    )
    _, preview, (stroke,), motion = _read_plot(out)
    assert len(motion) == 29
    assert stroke[0] == stroke[-1] == (110, 10.03)
    xs, ys = zip(*stroke, strict=True)
    assert (min(xs), min(ys), max(xs), max(ys)) == (0, 0, 110, 70)
    assert preview.find("{*}text") is None


@pytest.mark.parametrize("duplicates", [False, True])
def test_plot_blueprint_rejects_indeterminate_selection(tmp_path: Path, duplicates: bool):
    source = tmp_path / "blueprint.svg"
    stroke = '<path id="outline" d="M0 0 L20 0 L20 20 L0 20 Z"/>'
    marks = stroke * 2 if duplicates else stroke.replace("outline", "other")
    source.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="20mm" height="20mm" viewBox="0 0 20 20">' + marks + "</svg>"
    )
    out = tmp_path / "plot"
    result = _run_cli(
        [
            "-m",
            "cli.mill",
            "--input",
            str(source),
            "--out",
            str(out),
            "--plot",
            "--plot-svg-stroke",
            "outline",
        ],
        check=False,
    )
    assert result.returncode == 3
    assert "Select exactly one blueprint stroke ID" in result.stderr
    assert not out.exists()


def test_plot_accepts_closed_blueprint_with_crossing_and_zero_signed_area(tmp_path: Path):
    source = tmp_path / "blueprint.svg"
    source.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="20mm" height="20mm" viewBox="0 0 20 20">'
        '<path id="crossed" d="M0 0 L20 20 L0 20 L20 0 Z"/></svg>'
    )
    out = tmp_path / "plot"
    _run_cli(["-m", "cli.mill", "--input", str(source), "--out", str(out), "--plot", "--plot-svg-stroke", "crossed"])
    _, _, (stroke,), _ = _read_plot(out)
    assert stroke == [(0, 20), (20, 0), (0, 0), (20, 20), (0, 20)]


def test_plot_shaker_door_recess_and_guide(tmp_path: Path):
    original = tmp_path / "door.pml.yml"
    original.write_text("""Sheet: {working_width: 480mm, working_height: 680mm, margin: 10mm, thickness: 19mm, material: mdf}
children:
  - Rect:
      id: door
      at: {x: 213.2mm, y: 313.2mm, width: 400mm, height: 600mm}
      children:
        - Profile: {side: outside, depth: through, tab_count: 4, tab_height: 3mm}
        - Frame:
            width: 50mm
            children:
              - Pocket: {depth: 6mm}
""")
    zero = tmp_path / "zero.pml.yml"
    zero.write_text(original.read_text().replace("depth: 6mm", "depth: 0mm"))
    recessed, flat, guide = (tmp_path / name for name in ("recessed", "flat", "guide"))
    hatched, hatched_guide = (tmp_path / name for name in ("hatched", "hatched-guide"))
    for path, source, options in [
        (recessed, original, []),
        (flat, zero, []),
        (guide, zero, ["--plot-guide", "generated_pocket_1"]),
        (hatched, original, ["--plot-hatch"]),
        (hatched_guide, zero, ["--plot-hatch", "--plot-guide", "generated_pocket_1"]),
    ]:
        _run_cli(["-m", "cli.mill", "--input", str(source), "--out", str(path), "--plot", *options])
    outer = [(23.2, 23.2), (423.2, 23.2), (423.2, 623.2), (23.2, 623.2), (23.2, 23.2)]
    recess = [(73.2, 73.2), (373.2, 73.2), (373.2, 573.2), (73.2, 573.2), (73.2, 73.2)]
    assert _read_plot(recessed)[2] == [outer, recess]
    assert _read_plot(flat)[2] == [outer]
    assert _read_plot(guide)[2] == [outer, recess]
    assert _read_plot(hatched_guide)[2] == [outer, recess]
    _, _, (hatched_outer, hatched_recess, *hatches), _ = _read_plot(hatched)
    assert (hatched_outer, hatched_recess) == (outer, recess)
    assert hatches

    for source, pocket_expected in [(original, True), (zero, False)]:
        rotary = tmp_path / (source.stem + "-rotary")
        _run_cli(["-m", "cli.mill", "--input", str(source), "--out", str(rotary)])
        profile = next(rotary.glob("profile-*.nc")).read_text()
        assert "M3 S" in profile and "Z-19.200" in profile
        assert bool(list(rotary.glob("pocket-*.nc"))) is pocket_expected


def test_plot_hatch_requires_plot(tmp_path: Path):
    source = _write_simple_profile(tmp_path)
    out = tmp_path / "out"
    result = _run_cli(["-m", "cli.mill", "--input", str(source), "--out", str(out), "--plot-hatch"], check=False)
    assert "plot options require --plot" in result.stderr
    assert not out.exists()


@pytest.mark.parametrize(("pen", "spacings"), [("whiteboard-fine", (6, 6, 2, 3)), ("whiteboard-medium", (7, 7, 3, 4))])
def test_plot_hatch_depth_spacing_and_islands(
    tmp_path: Path, machining_config: Path, pen: str, spacings: tuple[int, ...]
):
    pens = machining_config / "pens.yml"
    pens.write_text(
        pens.read_text() + "  whiteboard-fine: {name: Fine marker, mark_width_mm: 0.5, feed_xy: 300, feed_z: 100}\n"
    )
    source = tmp_path / "depths.pml.yml"
    source.write_text(
        """
Sheet: {width: 450mm, height: 130mm, thickness: 19mm}
children:
- Rect:
    at: {x: 55mm, y: 65mm, width: 80mm, height: 90mm}
    feature: {type: pocket, depth: 1mm}
- Rect:
    at: {x: 155mm, y: 65mm, width: 80mm, height: 90mm}
    feature: {type: pocket, depth: 2mm}
- Rect:
    at: {x: 265mm, y: 65mm, width: 100mm, height: 90mm}
    feature: {type: pocket, depth: 8mm}
    children:
    - Island:
        children:
        - Rect: {at: {x: 243mm, y: 65mm, width: 20mm, height: 20mm}}
        - Circle: {diameter: 20mm, at: {x: 283mm, y: 65mm}}
- Rect:
    at: {x: 375mm, y: 65mm, width: 100mm, height: 90mm}
    feature: {type: pocket, depth: 5mm}
"""
    )
    plain, hatched = (tmp_path / name for name in ("plain", "hatched"))
    for output, options in ((plain, []), (hatched, ["--plot-hatch"])):
        _run_cli(["-m", "cli.mill", "--input", str(source), "--out", str(output), "--plot", "--pen", pen, *options])
    review, _, strokes, _ = _read_plot(hatched)
    assert [stroke for stroke in strokes if stroke[0] == stroke[-1]] == _read_plot(plain)[2]

    pockets = [box(15, 20, 95, 110), box(115, 20, 195, 110), box(215, 20, 315, 110), box(325, 20, 425, 110)]
    exclusions = [box(233, 55, 253, 75), Point(283, 65).buffer(10, quad_segs=64)]
    radius = review["mark_width_mm"] / 2
    for index, (pocket, spacing) in enumerate(zip(pockets, spacings, strict=True)):
        offsets = set()
        for stroke in strokes:
            if stroke[0] == stroke[-1] or not pocket.covers(Point(stroke[0])):
                continue
            segment = LineString(stroke)
            assert pocket.covers(segment)
            assert pocket.boundary.distance(segment) >= radius
            if index == 2:
                assert all(segment.distance(exclusion) >= radius for exclusion in exclusions)
            (x0, y0), (x1, y1) = stroke
            assert y1 - y0 == pytest.approx(x1 - x0, abs=0.002)
            offset = (y0 - x0) / sqrt(2)
            row = round(offset / spacing)
            assert offset == pytest.approx(row * spacing, abs=0.001)
            offsets.add(row)
        assert len(offsets) > 10
        assert max(offsets) - min(offsets) + 1 == len(offsets)


@pytest.mark.parametrize(("y_shift_mm", "width_mm", "hatch_count"), [(0.0, 4.0, 1), (4.243, 4.0, 1), (4.243, 0.9, 0)])
def test_plot_hatch_narrow_recess(tmp_path: Path, y_shift_mm: float, width_mm: float, hatch_count: int):
    half_width = width_mm / 2
    corners = [(-20, -half_width), (20, -half_width), (20, half_width), (-20, half_width)]
    points = [(70 + (u - v) / sqrt(2), 70 + y_shift_mm + (u + v) / sqrt(2)) for u, v in corners]
    pml_points = ", ".join(f"[{x:.6f}mm, {y:.6f}mm]" for x, y in points)
    source = tmp_path / "narrow.pml.yml"
    source.write_text(
        f"""
Sheet: {{width: 140mm, height: 140mm, thickness: 19mm}}
children:
- Polygon:
    points: [{pml_points}]
    feature: {{type: pocket, depth: 2mm}}
"""
    )
    out = tmp_path / "plot"
    _run_cli(["-m", "cli.mill", "--input", str(source), "--out", str(out), "--plot", "--plot-hatch"])
    review, _, (perimeter, *hatches), _ = _read_plot(out)
    assert perimeter[0] == perimeter[-1]
    assert len(hatches) == hatch_count
    pocket = Polygon(points)
    for (x0, y0), (x1, y1) in hatches:
        segment = LineString([(x0, y0), (x1, y1)])
        assert segment.length > 38
        assert y1 - y0 == pytest.approx(x1 - x0, abs=0.002)
        assert pocket.covers(segment)
        assert pocket.boundary.distance(segment) >= review["mark_width_mm"] / 2


def test_plot_engraving_keeps_open_crossing_and_disconnected_strokes(tmp_path: Path):
    (tmp_path / "art.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="100mm" height="80mm" viewBox="0 0 100 80">'
        '<path d="M0 0 L20 10 M30 0 L50 20 L30 20 L50 0 M70 50 L100 50 L100 80 Z"/></svg>'
    )
    source = tmp_path / "art.pml.yml"
    source.write_text(
        """
Sheet: {width: 160mm, height: 140mm, thickness: 6mm, safe_z: 7mm}
children:
- Rect:
    at: {x: 80mm, y: 70mm, width: 100mm, height: 80mm}
    children:
    - SvgStamp: {path: art.svg, feature: engrave, depth: 0.5mm, scale: fit}
"""
    )
    out = tmp_path / "plot"
    _run_cli(["-m", "cli.mill", "--plot", "--input", str(source), "--out", str(out)])
    review, _, strokes, motion = _read_plot(out)
    assert review["clearance_mm"] == 7
    assert strokes == [
        [(30, 110), (50, 100)],
        [(60, 110), (80, 90), (60, 90), (80, 110)],
        [(100, 60), (130, 60), (130, 30), (100, 60)],
    ]
    assert motion[1:4] == ["G0 Z7.000", "G0 X60.000 Y110.000", "G1 Z0.000 F100.0"]
    assert motion[7:10] == ["G0 Z7.000", "G0 X100.000 Y60.000", "G1 Z0.000 F100.0"]


def test_plot_pocket_traces_rectangular_and_curved_island_boundaries(tmp_path: Path):
    source = tmp_path / "islands.pml.yml"
    source.write_text(
        """
Sheet: {width: 120mm, height: 100mm, thickness: 19mm}
children:
- Rect:
    id: pocket
    feature: {type: pocket, depth: 4mm}
    children:
    - Island:
        children:
        - Rect: {at: {x: 30mm, y: 40mm, width: 20mm, height: 20mm}}
        - Circle: {diameter: 20mm, at: {x: 70mm, y: 40mm}}
"""
    )
    out = tmp_path / "plot"
    _run_cli(["-m", "cli.mill", "--plot", "--input", str(source), "--out", str(out)])
    _, _, (perimeter, *islands), _ = _read_plot(out)
    assert {(0, 0), (120, 0), (0, 100), (120, 100)} == set(perimeter)
    assert len(islands) == 2
    rectangle, circle = sorted(islands, key=len)
    assert set(rectangle) == {(20, 30), (40, 30), (40, 50), (20, 50)}
    assert all(abs(hypot(x - 70, y - 40) - 10) < 0.002 for x, y in circle)
    assert all(stroke[0] == stroke[-1] for stroke in islands)


@pytest.mark.parametrize(
    ("depth", "options", "rejected"),
    [
        (3, [], True),
        (3, ["--plot-feature", "erased-pocket"], True),
        (3, ["--plot-feature", "part"], False),
        (0, [], False),
        (0, ["--plot-guide", "erased-pocket"], True),
    ],
)
def test_plot_reports_fully_erased_pocket_only_when_selected(
    tmp_path: Path, depth: int, options: list[str], rejected: bool
):
    source = _write_simple_profile(tmp_path)
    source.write_text(
        SIMPLE_PROFILE_PML
        + f"""
- Rect:
    id: erased-pocket
    at: {{x: 100mm, y: 50mm, width: 20mm, height: 20mm}}
    feature: {{type: pocket, depth: {depth}mm}}
    children:
    - Island:
        children:
        - Circle: {{diameter: 50mm, at: {{x: 100mm, y: 50mm}}}}
"""
    )
    out = tmp_path / "plot"
    result = _run_cli(["-m", "cli.mill", "--input", str(source), "--out", str(out), "--plot", *options], check=False)
    if rejected:
        assert result.returncode == 3
        assert "'erased-pocket': island subtraction leaves no pocket region" in result.stderr
        assert not out.exists()
    else:
        assert result.returncode == 0, result.stderr
        assert len(_read_plot(out)[2]) == 1


@pytest.mark.parametrize(("x", "rejected"), [(40, True), (75, True), (50, False)])
def test_plot_checks_actual_marking_and_raised_segments_against_keepouts(tmp_path: Path, x: int, rejected: bool):
    source = tmp_path / "part.pml.yml"
    source.write_text(
        f"""
Sheet: {{width: 140mm, height: 100mm, thickness: 6mm}}
children:
- Rect: {{at: {{x: 50mm, y: 50mm, width: 20mm, height: 20mm}}}}
- Rect: {{at: {{x: 110mm, y: 50mm, width: 20mm, height: 20mm}}}}
- Keepout:
    id: clamp
    children:
    - Rect: {{at: {{x: {x}mm, y: {"50mm" if x != 75 else "40mm"}, width: 2mm, height: 2mm}}}}
"""
    )
    out = tmp_path / "plot"
    result = _run_cli(["-m", "cli.mill", "--plot", "--input", str(source), "--out", str(out)], check=False)
    if rejected:
        assert result.returncode == 3 and "intersects keepout 'clamp'" in result.stderr
        assert not out.exists()
    else:
        assert result.returncode == 0
        assert len(_read_plot(out)[2]) == 2


@pytest.mark.parametrize("clearance, error", [(0, "2 disconnected pieces"), (100, "remove the entire")])
def test_notch_topology_errors_reach_the_cli_and_remove_stale_programs(tmp_path: Path, clearance, error):
    fixture = Path(__file__).parents[2] / "fixtures/assemblies/notch_topology.pml.yml"
    text = fixture.read_text()
    source = tmp_path / "part.pml.yml"
    source.write_text(text.replace("width: 30mm", "width: 100mm"))
    out_dir = tmp_path / "out"
    args = ["-m", "cli.mill", "--input", str(source), "--out", str(out_dir)]
    _run_cli(args)
    assert list(out_dir.glob("*.nc"))
    source.write_text(text.replace("clearance: 0mm", f"clearance: {clearance}mm"))
    result = _run_cli(args, check=False)
    assert result.returncode == 1
    assert error in result.stderr and "front" in result.stderr
    assert not list(out_dir.glob("*.nc"))


def test_missing_roundover_tool_exits_3_and_replaces_old_gcode_with_diagnostics(tmp_path: Path):
    source = _write_simple_profile(tmp_path)
    out_dir = tmp_path / "out"
    args = ["-m", "cli.mill", "--input", str(source), "--out", str(out_dir)]
    _run_cli(args)
    assert list(out_dir.glob("*.nc"))
    source.write_text(SIMPLE_PROFILE_PML + "    children:\n    - Roundover: {radius: 10mm}\n")

    result = _run_cli(args, check=False)

    assert result.returncode == 3, result.stderr
    metrics = json.loads((out_dir / "metrics.json").read_text())
    error = next(error for error in metrics["errors"] if "no roundover bit" in error)
    assert "10.0mm radius" in error and "roundover" in error
    assert error in result.stderr
    assert metrics["output_size"]["files"] == {}
    assert not list(out_dir.glob("*.nc"))
    assert (out_dir / "part.pml.svg").exists()
    summary = json.loads((out_dir / "machining_summary.json").read_text())
    assert summary["files"] == []


@pytest.mark.parametrize("width,height", [(2, 2), (2, 40)])
def test_unmachinable_pocket_fails_and_removes_stale_programs(tmp_path: Path, width, height):
    source = _write_simple_profile(tmp_path)
    out_dir = tmp_path / "out"
    args = ["-m", "cli.mill", "--input", str(source), "--out", str(out_dir)]
    _run_cli(args)
    assert list(out_dir.glob("*.nc"))
    source.write_text(
        SIMPLE_PROFILE_PML.replace("type: profile", "type: pocket")
        .replace("      side: outside\n", "")
        .replace("depth: through", "depth: 3mm")
        .replace("width: 200mm", f"width: {width}mm")
        .replace("height: 150mm", f"height: {height}mm")
    )
    result = _run_cli(args, check=False)
    assert result.returncode != 0
    assert "Pocket 'part'" in result.stderr
    assert "infeasible" in result.stderr
    assert not list(out_dir.glob("*.nc"))


def test_cli_multi_file_run_keeps_every_file_and_writes_one_metrics_file(tmp_path: Path):
    input_dir = tmp_path / "project"
    input_dir.mkdir()
    (input_dir / "a.pml.yml").write_text(SIMPLE_PROFILE_PML)
    (input_dir / "b.pml.yml").write_text(SIMPLE_PROFILE_PML)
    out_dir = tmp_path / "out"

    _run_cli(["-m", "cli.mill", "--input", str(input_dir), "--out", str(out_dir), "--no-svg"])

    metrics = json.loads((out_dir / "metrics.json").read_text())
    assert metrics["total_sheets"] == 2
    assert [sheet["source"] for sheet in metrics["sheets"]] == ["a.pml.yml", "b.pml.yml"]
    assert metrics["build"]["sources"] == ["a.pml.yml", "b.pml.yml"]
    assert metrics["errors"] == []
    assert sorted(path.name for path in out_dir.glob("*.nc")) == [
        "a.pml.profile-9.53mm.nc",
        "b.pml.profile-9.53mm.nc",
    ]
    summary = json.loads((out_dir / "machining_summary.json").read_text())
    assert [sheet["files"][0]["filename"] for sheet in summary["sheets"]] == [
        "a.pml.profile-9.53mm.nc",
        "b.pml.profile-9.53mm.nc",
    ]
    manifest = json.loads((out_dir / "manifest.json").read_text())
    assert manifest["sources"] == ["a.pml.yml", "b.pml.yml"]


OVERSIZED_SHEET_PML = SIMPLE_PROFILE_PML.replace("width: 450mm", "width: 1400mm").replace(
    "height: 650mm", "height: 1400mm"
)


def test_cli_unknown_machine_exits_1_and_lists_machines(tmp_path: Path):
    result = _run_cli(
        [
            "-m",
            "cli.mill",
            "--input",
            str(_write_simple_profile(tmp_path)),
            "--out",
            str(tmp_path / "out"),
            "--machine",
            "no_such_mill",
        ],
        check=False,
    )

    assert result.returncode == 1, result.stderr
    assert "Unknown machine 'no_such_mill'" in result.stderr
    assert "test_router" in result.stderr


def test_cli_default_machine_rejects_sheet_beyond_envelope(tmp_path: Path):
    source = tmp_path / "big.pml.yml"
    source.write_text(OVERSIZED_SHEET_PML)
    out_dir = tmp_path / "out"

    result = _run_cli(["-m", "cli.mill", "--input", str(source), "--out", str(out_dir)], check=False)

    assert result.returncode == 3, result.stderr
    metrics = json.loads((out_dir / "metrics.json").read_text())
    assert any(error.startswith("Machine bounds:") for error in metrics["errors"]), metrics["errors"]
    assert list(out_dir.glob("*.nc")) == []
    assert list(out_dir.glob("*.svg")) == []


def test_cli_recipe_uses_configured_production_machine(tmp_path: Path):
    recipe_dir = tmp_path / "big_recipe"
    recipe_dir.mkdir()
    (recipe_dir / "example.pml.yml").write_text(OVERSIZED_SHEET_PML)

    result = _run_cli(["-m", "cli.mill", "--recipe", str(recipe_dir), "--no-svg"], check=False)
    assert result.returncode == 3

    metrics = json.loads((recipe_dir / "output" / "metrics.json").read_text())
    assert any("Machine bounds" in error for error in metrics["errors"])
    assert not list((recipe_dir / "output").glob("*.nc"))


def test_cli_recipe_run_omits_provenance(tmp_path: Path):
    recipe_dir = tmp_path / "recipe"
    recipe_dir.mkdir()
    (recipe_dir / "example.pml.yml").write_text(SIMPLE_PROFILE_PML)

    _run_cli(["-m", "cli.mill", "--recipe", str(recipe_dir), "--no-svg"])

    metrics = json.loads((recipe_dir / "output" / "metrics.json").read_text())
    assert "provenance" not in metrics


def test_cli_input_run_records_provenance(tmp_path: Path):
    out_dir = tmp_path / "out"

    _run_cli(["-m", "cli.mill", "--input", str(_write_simple_profile(tmp_path)), "--out", str(out_dir), "--no-svg"])

    metrics = json.loads((out_dir / "metrics.json").read_text())
    assert set(metrics["provenance"]) == {"mill_ui"}


def test_project_cutter_override_reaches_packing_and_physical_cut_bounds(tmp_path):
    source = tmp_path / "beam.pml.yml"
    source.write_text("""kerf: 12mm
Sheet: {physical_width: 600mm, physical_height: 600mm, thickness: 19mm, margin: 10mm}
children:
- Beam: {name: rail, length: 300mm, width: 40mm, thickness: 19mm, layers: 2}
""")
    out_dir = tmp_path / "out"
    _run_cli(["-m", "cli.mill", "--input", str(source), "--out", str(out_dir), "--kerf", "6.35"])
    metrics = json.loads((out_dir / "metrics.json").read_text())
    assert metrics["build"]["kerf_mm"] == 6.35
    assert metrics["build"]["selected_profile_diameter_mm"] == 6.35
    assert metrics["build"]["requested_kerf_mm"] == 6.35
    import re

    code = (out_dir / "profile-6.35mm.nc").read_text()
    positions = [(float(x), float(y)) for x, y in re.findall(r"^G1 X(-?[0-9.]+) Y(-?[0-9.]+)", code, re.MULTILINE)]
    assert positions
    assert min(x for x, _ in positions) - 6.35 / 2 == pytest.approx(10, abs=0.001)
    assert min(y for _, y in positions) - 6.35 / 2 == pytest.approx(10, abs=0.001)


PACKED_REVIEW_BEAM = """kerf: 0mm
Sheet: {physical_width: 600mm, physical_height: 600mm, thickness: 19mm, margin: 10mm}
children:
- Beam: {name: rail, length: 300mm, width: 40mm, thickness: 19mm, layers: 2}
"""


def test_mixed_sources_record_requested_and_actual_profile_diameters_consistently(tmp_path):
    inputs = tmp_path / "inputs"
    inputs.mkdir()
    (inputs / "beam.pml.yml").write_text(PACKED_REVIEW_BEAM)
    (inputs / "plain.pml.yml").write_text(SIMPLE_PROFILE_PML)
    out = tmp_path / "out"
    _run_cli(["-m", "cli.mill", "--input", str(inputs), "--out", str(out), "--kerf", "6.35"])
    build = json.loads((out / "metrics.json").read_text())["build"]
    assert build["kerf_mm"] == build["requested_kerf_mm"] == 6.35
    assert build["selected_profile_diameter_mm"] == 6.35
    assert "source_kerfs_mm" not in build
    assert {c["requested_kerf_mm"] for c in build["machining"].values()} == {6.35}
    assert {c["selected_profile_diameter_mm"] for c in build["machining"].values()} == {6.35}


def test_beam_fixed_gap_error_offers_a_supported_cutter_remedy(tmp_path):
    source = tmp_path / "beam.pml.yml"
    source.write_text(PACKED_REVIEW_BEAM)
    result = _run_cli(
        ["-m", "cli.mill", "--input", str(source), "--out", str(tmp_path / "out"), "--kerf", "12.7"], check=False
    )
    assert result.returncode != 0
    assert "Layout gap 10mm must be at least selected profile cutter diameter 12.7mm" in result.stderr
    assert "Select an available flat profile cutter no wider than 10mm" in result.stderr


def test_physical_clearance_failure_preserves_the_independent_back_setup(tmp_path):
    source = tmp_path / "two_faces.pml.yml"
    source.write_text("""Sheet: {physical_width: 200mm, physical_height: 200mm, thickness: 19mm, margin: 10mm}
children:
- Rect:
    at: {x: 1mm, y: 80mm, width: 2mm, height: 60mm}
    feature: {type: profile, side: outside, depth: through}
- Circle:
    diameter: 20mm
    at: {x: 80mm, y: 80mm}
    feature: {type: pocket, face: back, depth: 2mm}
""")
    out = tmp_path / "out"
    result = _run_cli(["-m", "cli.mill", "--input", str(source), "--out", str(out)], check=False)
    assert result.returncode == 3
    programs = list(out.glob("*.nc"))
    assert programs and all(path.name.startswith("back-") for path in programs)
    assert (out / "two_faces.pml.svg").exists()
    assert (out / "two_faces.pml.back.svg").exists()


def test_requested_kerf_cannot_understate_the_actual_cutter_in_bounds_checks(tmp_path):
    source = tmp_path / "part.pml.yml"
    source.write_text("""Sheet: {physical_width: 200mm, physical_height: 200mm, thickness: 19mm, margin: 10mm}
children:
- Rect:
    at: {x: 55.5mm, y: 90mm, width: 100mm, height: 60mm}
    feature: {type: profile, side: outside, depth: through}
""")
    out = tmp_path / "out"
    result = _run_cli(["-m", "cli.mill", "--input", str(source), "--out", str(out), "--kerf", "6.35"], check=False)
    assert result.returncode == 3
    assert "0.85mm into left margin zone" in result.stderr
    assert not list(out.glob("*.nc"))


def test_legacy_layout_json_is_rejected_with_a_source_rebuild_instruction(tmp_path):
    source = tmp_path / "old.json"
    source.write_text('{"sheet":{},"items":[],"compilation":{"tools":"obsolete"}}')
    output = tmp_path / "out"
    result = _run_cli(["-m", "cli.mill", "--input", str(source), "--out", str(output)], check=False)
    assert result.returncode != 0
    assert "original .pml.yml or .nest.yml source" in result.stderr
    assert not list(output.glob("*.nc"))


def test_operation_override_reaches_gcode_and_effective_setup_report(tmp_path):
    source = tmp_path / "pocket.pml.yml"
    source.write_text("""machining:
  tools: {pocket: 'test_pocket'}
  feeds: {feed_z: 500, feed_xy: 2000}
Sheet: {width: 200mm, height: 200mm, thickness: 19mm}
children:
- Rect:
    id: pocket
    at: {x: 100mm, y: 100mm, width: 100mm, height: 100mm}
    feature:
      type: pocket
      depth: 3mm
      tool: 'test_flat_6'
      feeds: {rpm: 14000, feed_xy: 900}
""")
    output = tmp_path / "out"
    _run_cli(["-m", "cli.mill", "--input", str(source), "--out", str(output), "--no-svg"])
    code = (output / "pocket-6.35mm.nc").read_text()
    assert "M3 S14000" in code
    assert "F900.0" in code
    summary = json.loads((output / "machining_summary.json").read_text())
    (entry,) = summary["files"]
    assert entry["tool_name"] == "test_flat_6"
    assert (entry["rpm"], entry["feed_xy_mm_min"], entry["feed_z_mm_min"], entry["stepdown_mm"]) == (14000, 900, 500, 3)
    assert summary["machining"]["preset"] == "test_cutting"
    assert "compilation_contexts" not in (output / "metrics.json").read_text()


@pytest.mark.parametrize("same_directory", [False, True])
def test_nest_build_machines_source_without_intermediate_exports(tmp_path, same_directory):
    source = tmp_path / "job.nest.yml"
    source.write_text("""Nest:
  algorithm: maxrects
  Sheet: {width: 400mm, height: 400mm, thickness: 12mm, material: mdf}
  machining:
    tools: {profile: 'test_flat_6'}
  parts:
  - {name: panel, width: 100mm, height: 100mm, quantity: 2}
""")
    unrelated = tmp_path / "unrelated.txt"
    unrelated.write_text("keep")
    original = source.read_text()
    output = tmp_path if same_directory else tmp_path / "out"
    _run_cli(["-m", "cli.nest", str(source), "-o", str(output)])
    assert source.read_text() == original
    assert unrelated.read_text() == "keep"
    assert list(output.glob("*.nc")) and list(output.glob("*.svg"))
    assert not list(output.glob("*.pml.yml"))
    assert {path.name for path in output.glob("*.json")} == {"metrics.json", "machining_summary.json"}
    build = json.loads((output / "metrics.json").read_text())["build"]
    assert build["machining"][source.name]["selected_profile_tool"] == "test_flat_6"


@pytest.mark.parametrize("module", ["cli.mill", "cli.nest", "cli.recipes", "cli.validate_cam"])
def test_cli_imports_and_help_do_not_require_default_configuration(tmp_path, monkeypatch, module):
    monkeypatch.setenv("MILL_UI_MACHINES_DIR", str(tmp_path / "no_configuration"))
    result = _run_cli(["-m", module, "--help"])
    assert result.returncode == 0
    assert "usage:" in result.stdout


def test_cli_uses_only_the_supplied_configuration_root(tmp_path, monkeypatch):
    monkeypatch.setenv("MILL_UI_MACHINES_DIR", str(tmp_path / "missing_configuration"))
    result = _run_cli(
        ["-m", "cli.mill", "--input", str(_write_simple_profile(tmp_path)), "--out", str(tmp_path / "out")], check=False
    )
    assert result.returncode != 0
    assert "missing_configuration/defaults.yml" in result.stderr
    assert not list((tmp_path / "out").glob("*.nc"))


@pytest.mark.parametrize("module", ["cli.mill", "cli.nest"])
def test_explicit_preset_is_used_and_identified_in_outputs(tmp_path, machining_config, module):
    from ruamel.yaml import YAML

    yaml = YAML(typ="safe")
    data = yaml.load((machining_config / "cutting_presets/test_cutting.yml").read_text())
    data["materials"]["mdf"]["parameters"]["profile"]["test_profile"]["feed_xy"] = 777
    preset = tmp_path / "custom_preset.yml"
    with preset.open("w") as handle:
        yaml.dump(data, handle)
    output = tmp_path / "out"
    if module == "cli.mill":
        source = _write_simple_profile(tmp_path)
        arguments = ["--input", str(source), "--out", str(output)]
    else:
        source = tmp_path / "job.nest.yml"
        source.write_text("""Nest:
  algorithm: maxrects
  Sheet: {width: 400mm, height: 400mm, thickness: 12mm, material: mdf}
  parts:
  - {name: panel, width: 100mm, height: 100mm, quantity: 1}
""")
        arguments = [str(source), "-o", str(output)]
    _run_cli(["-m", module, *arguments, "--preset", str(preset), "--no-svg"])
    summary = json.loads((output / "machining_summary.json").read_text())
    metrics = json.loads((output / "metrics.json").read_text())
    assert summary["machining"]["preset"] == str(preset)
    assert metrics["build"]["machining"][source.name]["preset"] == str(preset)
    assert "F777.0" in next(output.glob("*.nc")).read_text()


def test_plot_repeat_rosette_matches_six_explicit_curves(tmp_path: Path):
    base = """Sheet: {width: 320mm, height: 320mm, thickness: 19mm}
children:
- Circle:
    diameter: 280mm
    at: {x: 160mm, y: 160mm}
    children:
"""
    repeated = (
        base
        + """    - Repeat:
        count: 24
        rotate: 15
        child:
          Curve:
            type: spirograph
            size: 108mm
            depth: 0.3mm
            max_cut_length: 12000mm
            layers:
            - {points: 20, step: 7, pen: 0.7}
"""
    )
    explicit = base + "".join(
        f"""    - Curve:
        type: spirograph
        size: 108mm
        depth: 0.3mm
        rotation: {rotation}
        layers:
        - {{points: 20, step: 7, pen: 0.7}}
"""
        for rotation in range(0, 90, 15)
    )
    programs = []
    for name, content in (("repeat", repeated), ("explicit", explicit)):
        source = tmp_path / f"{name}.pml.yml"
        source.write_text(content)
        output = tmp_path / name
        _run_cli(["-m", "cli.mill", "--input", str(source), "--out", str(output), "--plot"])
        _, _, strokes, _ = _read_plot(output)
        assert len(strokes) == 6
        programs.append((strokes, next(output.glob("*.plot.nc")).read_text()))
    assert programs[0] == programs[1]


@pytest.mark.parametrize(("depth", "accepted"), [("18.9996mm", False), ("18.9994mm", True)])
def test_repeat_pocket_checks_posted_depth_against_stock(tmp_path: Path, depth: str, accepted: bool):
    source = tmp_path / "pockets.pml.yml"
    source.write_text(
        f"""
Sheet: {{width: 120mm, height: 120mm, thickness: 19mm}}
children:
- Rect:
    at: {{x: 50mm, y: 50mm, width: 80mm, height: 80mm}}
    children:
    - Repeat:
        count: 2
        offset: [5mm, 0mm]
        child:
          SvgStamp:
            path: "M 0 0 L 20 0 L 20 20 L 0 20 Z"
            scale: none
            feature: pocket
            depth: {depth}
"""
    )
    output = tmp_path / "out"
    result = _run_cli(["-m", "cli.mill", "--input", str(source), "--out", str(output)], check=accepted)
    if accepted:
        program = next(output.glob("pocket-*.nc")).read_text()
        assert "Z-18.999" in program
        assert "Z-19.000" not in program
    else:
        assert result.returncode != 0
        assert "less than the sheet thickness after G-code rounding" in result.stderr
        assert not list(output.glob("*.nc"))


@pytest.mark.parametrize(
    ("origin", "height", "margin", "offset", "starts"),
    [
        ("back", "120mm", "0.0003mm", "[0.0004mm, 0mm]", [(48.0, 52.0), (48.001, 52.0)]),
        ("front", "120.0007mm", "0mm", "[0mm, 0.0004mm]", [(48.0, 68.001), (48.0, 68.0)]),
    ],
)
def test_repeat_deduplicates_in_final_work_coordinates(
    tmp_path: Path, origin: str, height: str, margin: str, offset: str, starts: list[tuple[float, float]]
):
    source = tmp_path / "stamp.pml.yml"
    source.write_text(
        f"""
Sheet: {{width: 120mm, height: {height}, thickness: 19mm, margin: {margin}}}
children:
- Rect:
    at: {{x: 50mm, y: 50mm, width: 80mm, height: 80mm}}
    children:
    - Repeat:
        count: 2
        offset: {offset}
        child:
          SvgStamp: {{path: "M 0 0 L 4 4", scale: none, depth: 0.3mm}}
"""
    )
    plot_out, mill_out = tmp_path / "plot", tmp_path / "mill"
    args = ["-m", "cli.mill", "--input", str(source), "--y-origin", origin]
    _run_cli([*args, "--out", str(plot_out), "--plot"])
    _, _, strokes, _ = _read_plot(plot_out)
    assert [stroke[0] for stroke in strokes] == starts

    _run_cli([*args, "--out", str(mill_out)])
    program = next(mill_out.glob("engrave-*.nc")).read_text().splitlines()
    transfers = [line for line in program if line.startswith("G0 X")]
    assert len(transfers) == len(starts)
    for (x, y), line in zip(starts, transfers, strict=True):
        assert line.startswith(f"G0 X{x:.3f} Y{y:.3f}")


@pytest.mark.parametrize(
    "child",
    [
        'SvgStamp: {path: "M 0 0 L 4 4", scale: none, depth: 0.3mm}',
        "Curve: {type: rose, lobes: 5, size: 20mm, depth: 0.3mm}",
    ],
)
def test_plot_repeat_omits_collapsed_engraving_strokes(tmp_path: Path, child: str):
    base = """Sheet: {width: 120mm, height: 120mm, thickness: 19mm}
children:
- Rect:
    at: {x: 50mm, y: 50mm, width: 80mm, height: 80mm}
    children:
"""
    repeated = (
        base
        + f"""    - Repeat:
        count: 8
        scale: 0.1
        child:
          {child}
"""
    )
    plain = base + f"    - {child}\n"
    plots = []
    for name, pml in (("repeat", repeated), ("plain", plain)):
        source = tmp_path / f"{name}.pml.yml"
        source.write_text(pml)
        output = tmp_path / name
        _run_cli(["-m", "cli.mill", "--input", str(source), "--out", str(output), "--plot"])
        plots.append(_read_plot(output)[2])
    repeated_strokes, (bare_stroke,) = plots
    assert 1 < len(repeated_strokes) < 8
    assert repeated_strokes[0] == bare_stroke
    assert all(len(set(stroke)) >= 2 for stroke in repeated_strokes)


def test_sheet_music_pen_lines_and_fill_contours_share_the_same_coordinates(tmp_path: Path, sheet_music_recipe: Path):
    recipe = tmp_path / "prepared"
    _run_cli(["-m", SCORE_PREPARE, str(sheet_music_recipe / "score.svg"), str(recipe)])
    assert {file.name for file in recipe.iterdir()} == {
        "sheet_music_pen.pml",
        "sheet_music_fills.pml.yml",
        "sheet_music.pml.yml",
        "notation.svg",
        "notation-pen.svg",
        "fills.svg",
    }
    plots = []
    for name in ("sheet_music_pen.pml", "sheet_music_fills.pml.yml"):
        output = tmp_path / name
        _run_cli(["-m", "cli.mill", "--input", str(recipe / name), "--out", str(output), "--plot"])
        plots.append(_read_plot(output)[2])

    notation, fills = plots
    staff_y = sorted(
        stroke[0][1]
        for stroke in notation
        if len(stroke) == 2 and stroke[1][0] - stroke[0][0] == 210 and stroke[1][1] == stroke[0][1]
    )
    assert len(staff_y) == 5
    assert [upper - lower for lower, upper in pairwise(staff_y)] == pytest.approx([7.697] * 4, abs=0.001)
    assert len(fills) == 8
    assert len(notation) > 100
    assert all(stroke[0] == stroke[-1] and stroke in notation for stroke in fills)


@pytest.fixture
def sheet_music_recipe(tmp_path: Path) -> Path:
    lines = "".join(f'<path d="M0 {i * 7.697} h210"/>' for i in range(5))
    notes = "".join(f'<use xlink:href="#E0A4-note" x="{20 + i * 22}" y="11"/>' for i in range(8))
    (
        tmp_path / "score.svg"
    ).write_text(f"""<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink">
    <style></style>
    <defs><g id="E0A4-note"><path d="M0 0 H9 V7 H0 Z"/></g><g id="sharp"><path d="M0 0 L1 2"/></g></defs>
    <g class="system"><g class="measure"><g class="staff">{lines}
    <g class="accid"><use xlink:href="#sharp" x="4" y="8"/></g>
    <g class="notehead">{notes}</g></g></g></g></svg>""")
    return tmp_path


SCORE_SVG_NAMESPACE = "{http://www.w3.org/2000/svg}"
SCORE_PREPARE = "recipes.engraving.sheet_music.prepare_sheet_music"


@pytest.mark.parametrize(
    ("inline", "property_name", "value"),
    [
        (True, "translate", "1332px 1170px"),
        (True, "scale", "0.72"),
        (True, "clip-path", "inset(50%)"),
        (False, "transform", "scale(0.72)"),
    ],
)
def test_sheet_music_preparation_rejects_geometry_css(
    sheet_music_recipe: Path, tmp_path: Path, inline: bool, property_name: str, value: str
):
    svg = ET.parse(sheet_music_recipe / "score.svg")
    ns = SCORE_SVG_NAMESPACE
    declaration = f"{property_name}: {value}"
    if inline:
        sharp = svg.find(f'.//{ns}g[@class="accid"]/{ns}use')
        assert sharp is not None
        sharp.set("style", declaration)
    else:
        style = svg.find(f"{ns}style")
        assert style is not None
        style.text = f"{style.text} .accid use {{{declaration}}}"
    source, output = tmp_path / "styled.svg", tmp_path / "prepared"
    svg.write(source)
    result = _run_cli(["-m", SCORE_PREPARE, str(source), str(output)], check=False)

    assert result.returncode == 1
    assert f"CSS property {property_name!r}" in result.stderr
    assert "Flatten styles" in result.stderr
    assert not output.exists()


def test_sheet_music_preparation_rejects_visible_staff_label(sheet_music_recipe: Path, tmp_path: Path):
    svg = ET.parse(sheet_music_recipe / "score.svg")
    ns = SCORE_SVG_NAMESPACE
    system = svg.find(f'.//{ns}g[@class="system"]')
    assert system is not None
    label = ET.SubElement(system, f"{ns}g", {"class": "label"})
    ET.SubElement(label, f"{ns}text").text = "Violin"
    source, output = tmp_path / "labeled.svg", tmp_path / "prepared"
    svg.write(source)
    result = _run_cli(["-m", SCORE_PREPARE, str(source), str(output)], check=False)

    assert result.returncode == 1
    assert "Violin" in result.stderr and "outside a measure" in result.stderr
    assert not output.exists()


def test_sheet_music_preparation_names_supported_font_for_invalid_notehead(sheet_music_recipe: Path, tmp_path: Path):
    svg = ET.parse(sheet_music_recipe / "score.svg")
    ns = SCORE_SVG_NAMESPACE
    notehead = next(group for group in svg.findall(f".//{ns}defs/{ns}g") if group.attrib["id"].startswith("E0A4-"))
    notehead[0].set("d", "M 0 0 L 250 250 L 250 0 L 0 250 Z")
    source, output = tmp_path / "invalid-notehead.svg", tmp_path / "prepared"
    svg.write(source)
    result = _run_cli(["-m", SCORE_PREPARE, str(source), str(output)], check=False)

    assert result.returncode == 1
    assert "invalid outline" in result.stderr and "Bravura" in result.stderr
    assert not output.exists()
