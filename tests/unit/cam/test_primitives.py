from cam.primitives import circle, polygon, rectangle, rounded_rect
from cam.transforms import Transform2D, place
from cam.types import Vec2
from domains import Bounds2D


def test_translated_outline_and_vector_units():
    origin = Vec2(-3, 5)
    delta = Vec2(2, -4).scale(1.5)
    outline = rectangle(7, 8, origin)
    moved = place(outline, Transform2D(*delta.as_tuple()))
    assert moved.bounds() == Bounds2D(0, 7, -1, 7)
    assert moved.points[0] == moved.points[-1] == origin + delta
    assert moved.points[2] - delta == Vec2(4, 13)
    assert outline.bounds() == Bounds2D(-3, 4, 5, 13)


def test_polygon_closes_once_and_rejects_too_few_vertices():
    vertices = [(0, 0), (5, 0), (2, 1)]
    expected = (Vec2(-1, 4), Vec2(4, 4), Vec2(1, 5), Vec2(-1, 4))
    assert polygon(vertices, (-1, 4)).points == expected
    assert polygon([*vertices, vertices[0]], (-1, 4)).points == expected
    assert not polygon(vertices[:2]).points


def test_arcs_keep_extents_and_round_only_selected_corners():
    disk = circle(Vec2(8, 9), 3, segments=8)
    assert disk.bounds() == Bounds2D(5, 11, 6, 12)
    assert len(disk.points) == 9 and disk.points[0] == disk.points[-1]
    panel = rounded_rect(10, 6, {"tr": 2}, (5, 3))
    assert panel.bounds() == Bounds2D(0, 10, 0, 6)
    assert Vec2(10, 6) not in panel.points
    assert {Vec2(0, 6), Vec2(10, 4), Vec2(8, 6)} <= set(panel.points)
