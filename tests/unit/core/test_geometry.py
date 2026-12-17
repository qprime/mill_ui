import math

import pytest
from shapely.geometry import Polygon

from core.geometry import (
    bounds_overlap,
    calculate_angled_depth,
    chamfer_included_angle,
    clip_line_to_domain,
    compute_shape_bounds,
    ellipse_points,
    engraving_paths,
    extract_circle_diameter,
    extract_polygon_points,
    extract_shape_geometry,
    pocket_region,
)
from core.work_coordinates import WorkCoordinates, round_position
from domains import Bounds2D, Domain
from ir.removal_intent import ShapeGeometry


def test_margin_applies_once_before_front_origin_reflection():
    assert WorkCoordinates.for_sheet(3, 50, "front").xy((7, 8)) == (10, 39)
    assert WorkCoordinates.for_sheet(3, 50, "back").xy((7, 8)) == (10, 11)
    assert round_position(12.3456) == 12.346
    assert math.copysign(1, round_position(-0.0001)) == 1


def test_overlap_excludes_contact_and_tolerance_band():
    base = Bounds2D(0, 5, 0, 4)
    for other, expected in [
        (Bounds2D(5, 7, 1, 2), False),
        (Bounds2D(4.5, 7, 1, 2), False),
        (Bounds2D(4, 7, 1, 2), True),
        (Bounds2D(1, 3, 4, 7), False),
    ]:
        assert bounds_overlap(base, other, 0.5) is expected
        assert bounds_overlap(other, base, 0.5) is expected


def test_angles_and_ellipse_limits():
    assert chamfer_included_angle(30) == 120
    assert calculate_angled_depth(3, 45) == pytest.approx(3)
    assert calculate_angled_depth(3, 0, 7) == 7
    assert calculate_angled_depth(3, 90) == 3
    for rx, ry, n in ((0, 2, 4), (1, -2, 4), (1, 2, 0)):
        with pytest.raises(ValueError):
            ellipse_points(1, 2, rx, ry, n)
    assert ellipse_points(1, 2, 3, 4, 1) == [(4, 2)]


def test_line_clipping_and_pocket_keep_the_hole():
    ring = [(-4, -3), (4, -3), (4, 3), (-4, 3)]
    hole = [(-1, -1), (-1, 1), (1, 1), (1, -1)]
    region = Domain.from_polygon(ring, [hole])
    assert clip_line_to_domain((-5, 0), (5, 0), region) == [((-4, 0), (-1, 0)), ((1, 0), (4, 0))]
    pocket = pocket_region("Polygon", ShapeGeometry(points=tuple(ring), holes=(tuple(hole),)), (17, 23))
    assert isinstance(pocket, Polygon)
    assert pocket.bounds == (13, 20, 21, 26)
    assert pocket.area == 44
    assert pocket.interiors[0].bounds == (16, 22, 18, 24)


def test_shape_specific_fields_are_not_interchangeable():
    shape = {"diameter_mm": 6, "points": [[1, 2], [3, 4]]}
    assert extract_circle_diameter("Circle", shape) == 6
    assert extract_circle_diameter("Polygon", shape) is None
    assert extract_polygon_points("Polyline", shape) == [[1, 2], [3, 4]]
    assert extract_polygon_points("Circle", shape) is None


def test_missing_path_geometry_follows_the_boundary_contract():
    assert compute_shape_bounds("Polyline", {}, (3, 7)) == Bounds2D(2.5, 3.5, 6.5, 7.5)
    frame = Bounds2D(3, 7, 1, 4)
    assert extract_shape_geometry("Polyline", frame, ShapeGeometry()) == ShapeGeometry(w_mm=4, h_mm=3)
    assert engraving_paths("Rect", ShapeGeometry(w_mm=0, h_mm=2), (3, 7)) == []
    path = ShapeGeometry(points=((-2, 1), (2, -1)))
    assert engraving_paths("Polyline", path, (3, 7)) == [[(1, 8), (5, 6)]]
