from __future__ import annotations

from math import atan2, cos, hypot, sin

import pytest

from cam.config import Config
from cam.model.machine import Machine
from cam.model.stock import Stock
from cam.planner.passes import plan_passes
from cam.planner.passes.tools import ToolSelection
from cam.planner.planner_input import FeatureInput, GeometryInput, PlannerInput
from cam.post.gcode import write_gcode
from ir.removal_intent import ShapeGeometry
from validation.metrics.gcode_metrics import extract_gcode_metrics_from_content


def _make_test_fixtures():
    stock = Stock(width=300.0, height=200.0, thickness=19.0)
    machine = Machine(name="default_grbl")
    config = Config()
    return stock, machine, config


def _feature(shape, geometry, center, depth, side=None, id="test"):
    points_raw = geometry.get("points")
    points = tuple((float(p[0]), float(p[1])) for p in points_raw) if points_raw else None
    shape_geometry = ShapeGeometry(
        w_mm=float(geometry["w_mm"]) if "w_mm" in geometry else None,
        h_mm=float(geometry["h_mm"]) if "h_mm" in geometry else None,
        diameter_mm=float(geometry["diameter_mm"]) if "diameter_mm" in geometry else None,
        points=points,
        radius_mm=float(geometry["radius_mm"]) if "radius_mm" in geometry else None,
        radius_tl_mm=float(geometry["radius_tl_mm"]) if "radius_tl_mm" in geometry else None,
        radius_tr_mm=float(geometry["radius_tr_mm"]) if "radius_tr_mm" in geometry else None,
        radius_br_mm=float(geometry["radius_br_mm"]) if "radius_br_mm" in geometry else None,
        radius_bl_mm=float(geometry["radius_bl_mm"]) if "radius_bl_mm" in geometry else None,
    )
    return FeatureInput(
        id=id,
        shape=shape,
        geometry=GeometryInput(shape=shape, geometry=shape_geometry),
        center_xy_mm=center,
        depth_mm=depth,
        start_depth_mm=0.0,
        side=side,
    )


@pytest.mark.parametrize(
    "feature",
    [
        pytest.param(
            _feature(
                "Polygon", {"points": [(0, 0), (50, 0), (25, 43)]}, (100, 100), 19.0, side="outside", id="triangle"
            ),
            id="polygon_triangle_profile",
        ),
        pytest.param(
            _feature(
                "Polygon",
                {"points": [(0, 0), (60, 0), (60, 30), (30, 30), (30, 60), (0, 60)]},
                (150, 100),
                19.0,
                side="outside",
                id="l_shape",
            ),
            id="polygon_l_shape_profile",
        ),
        pytest.param(
            _feature(
                "RoundedRect",
                {"w_mm": 200.0, "h_mm": 100.0, "radius_mm": 15.0},
                (150, 100),
                19.0,
                side="outside",
                id="rounded_panel",
            ),
            id="roundedrect_uniform_radius_profile",
        ),
        pytest.param(
            _feature(
                "RoundedRect",
                {
                    "w_mm": 200.0,
                    "h_mm": 100.0,
                    "radius_tl_mm": 20.0,
                    "radius_tr_mm": 20.0,
                    "radius_br_mm": 0.0,
                    "radius_bl_mm": 0.0,
                },
                (150, 100),
                19.0,
                side="outside",
                id="table_top",
            ),
            id="roundedrect_selective_corners_profile",
        ),
        pytest.param(
            _feature(
                "Polygon",
                {"points": [(0, 0), (80, 0), (80, 60), (0, 60)]},
                (150, 100),
                19.0,
                side="inside",
                id="cutout",
            ),
            id="polygon_inside_cut",
        ),
        pytest.param(
            _feature(
                "RoundedRect",
                {"w_mm": 100.0, "h_mm": 60.0, "radius_mm": 10.0},
                (150, 100),
                19.0,
                side="inside",
                id="window_cutout",
            ),
            id="roundedrect_inside_cut",
        ),
    ],
)
def test_profile_centerline_bounds_and_depth(feature):
    stock, machine, config = _make_test_fixtures()
    passes, _, _, errors = plan_passes(
        PlannerInput(kerf_width_mm=3.175, profiles=(feature,)),
        config=config,
        tool_db=[ToolSelection("1_8_endmill", 3.175, "flat", 14000, 900, 300)],
        machine=machine,
        stock=stock,
    )
    assert not errors
    (record,) = passes
    program = write_gcode(record.moves, unit="mm", prec=3, safe_z=5)
    metrics = extract_gcode_metrics_from_content(program)
    assert metrics.z_profile.max_plunge_z_mm == -19
    assert metrics.motion.g1_count > 0
    bounds = metrics.xy_bounds
    radius = 3.175 / 2
    if feature.id == "triangle":
        # The acute base corners hit the two-radius miter limit. Intersect
        # the offset slope with a perpendicular to the angle bisector at 2r.
        half = atan2(43, 25) / 2
        run = radius * (2 * cos(2 * half) + sin(half)) / cos(half)
        rise = radius * hypot(25, 43) / 25
        expected = (100 - run, 100 - radius, 150 + run, 143 + rise)
    else:
        nominal = {
            "l_shape": (150, 100, 210, 160),
            "cutout": (150, 100, 230, 160),
            "window_cutout": (100, 70, 200, 130),
        }.get(feature.id, (50, 50, 250, 150))
        left, bottom, right, top = nominal
        offset = radius if feature.side == "outside" else -radius
        expected = (left - offset, bottom - offset, right + offset, top + offset)
    assert (bounds.x_min, bounds.y_min, bounds.x_max, bounds.y_max) == pytest.approx(expected, abs=0.001)
