from __future__ import annotations

import math
from dataclasses import dataclass, replace
from itertools import pairwise
from typing import TYPE_CHECKING

from shapely.geometry import LineString, Point, Polygon
from shapely.geometry.base import BaseGeometry

from core.work_coordinates import POSITION_PRECISION, WorkCoordinates, round_position
from generators.utils import rotate_points
from layout_ast.layout import Geometry, Item, Placement

if TYPE_CHECKING:
    from collections.abc import Sequence

    from domains import Domain
    from domains.domain import Point2D

REPEAT_POINT_BUDGET = 200_000
_CONTAINMENT_TOLERANCE_MM = 1e-6
_OUTPUT_GRID = 10**POSITION_PRECISION
_GridPoint = tuple[int, int]
_StrokeKey = tuple[tuple[_GridPoint, _GridPoint], ...]


@dataclass(frozen=True)
class Similarity:
    rotation_deg: float = 0.0
    scale: float = 1.0
    offset: Point2D = (0.0, 0.0)

    def apply(self, points: Sequence[Point2D]) -> list[Point2D]:
        angle = math.radians(self.rotation_deg)
        cos_a, sin_a = math.cos(angle) * self.scale, math.sin(angle) * self.scale
        ox, oy = self.offset
        transformed = [(cos_a * x - sin_a * y + ox, sin_a * x + cos_a * y + oy) for x, y in points]
        if not all(math.isfinite(axis) for point in transformed for axis in point):
            raise ValueError("Repeat: a transformed point is not finite; lower count, scale or offset")
        return transformed

    def then(self, step: Similarity) -> Similarity:
        return Similarity(
            math.remainder(self.rotation_deg + step.rotation_deg, 360),
            self.scale * step.scale,
            step.apply((self.offset,))[0],
        )

    def is_identity(self) -> bool:
        return (
            abs(math.remainder(self.rotation_deg, 360)) <= 1e-9
            and abs(self.scale - 1.0) < 1e-12
            and math.hypot(*self.offset) < 1e-9
        )


def check_repeat_budget(
    points_per_copy: int, copies: int, generator_name: str, *, remedy: str = "lower count or raise tolerance"
) -> None:
    if points_per_copy * copies > REPEAT_POINT_BUDGET:
        raise ValueError(
            f"{generator_name}: {copies} copies of {points_per_copy} points exceed the "
            f"{REPEAT_POINT_BUDGET}-point repeat budget; {remedy}"
        )


def repeat_transforms(count: int, step: Similarity) -> tuple[Similarity, ...]:
    check_repeat_budget(2, count, "Repeat", remedy="lower count")
    step = replace(step, rotation_deg=math.remainder(step.rotation_deg, 360))
    transforms = [Similarity()]
    for index in range(1, count):
        current = transforms[-1].then(step)
        if not math.isfinite(current.scale):
            raise ValueError(f"Repeat: scale overflows at copy {index}; lower count or scale")
        if current.is_identity():
            raise ValueError(
                f"Repeat: copy {index} coincides with copy 0; lower count or change rotate, scale or offset"
            )
        transforms.append(current)
    return tuple(transforms)


def _continues_straight(a: _GridPoint, b: _GridPoint, c: _GridPoint) -> bool:
    dx0, dy0 = b[0] - a[0], b[1] - a[1]
    dx1, dy1 = c[0] - b[0], c[1] - b[1]
    return dx0 * dy1 == dy0 * dx1 and dx0 * dx1 + dy0 * dy1 > 0


def _stroke_key(stroke: Sequence[Point2D], coordinates: WorkCoordinates) -> _StrokeKey:
    vertices: list[_GridPoint] = []
    for local in stroke:
        x, y = coordinates.xy(local)
        point = (round(round_position(x) * _OUTPUT_GRID), round(round_position(y) * _OUTPUT_GRID))
        if vertices and point == vertices[-1]:
            continue
        if len(vertices) >= 2 and _continues_straight(vertices[-2], vertices[-1], point):
            vertices[-1] = point
        else:
            vertices.append(point)

    if (
        len(vertices) > 3
        and vertices[0] == vertices[-1]
        and _continues_straight(vertices[-2], vertices[0], vertices[1])
    ):
        vertices = [*vertices[1:-1], vertices[1]]
    return tuple(sorted((min(a, b), max(a, b)) for a, b in pairwise(vertices)))


class EngravingCopies:
    def __init__(self, coordinates: WorkCoordinates | None = None) -> None:
        self._coordinates = coordinates or WorkCoordinates()
        self._seen: set[tuple[_StrokeKey, ...]] = set()

    def retain_indices(self, strokes: Sequence[Sequence[Point2D]]) -> list[int]:
        retained: list[tuple[int, _StrokeKey]] = []
        for index, stroke in enumerate(strokes):
            key = _stroke_key(stroke, self._coordinates)
            if key:
                retained.append((index, key))

        signature = tuple(sorted(key for _, key in retained))
        if signature in self._seen:
            return []
        self._seen.add(signature)
        return [index for index, _ in retained]


def place_item(
    item: Item,
    *,
    angle_rad: float,
    offset: Point2D,
    shape_id: str,
    scale: float = 1.0,
) -> Item:
    assert item.geometry is not None
    assert item.placement is not None
    data = dict(item.geometry.data)

    if "points" in data:
        scaled = [(p[0] * scale, p[1] * scale) for p in data["points"]]
        data["points"] = [list(p) for p in rotate_points(scaled, angle_rad)]
    elif "start" in data and "end" in data:
        start, end = rotate_points(
            [(data["start"][0] * scale, data["start"][1] * scale), (data["end"][0] * scale, data["end"][1] * scale)],
            angle_rad,
        )
        data["start"] = list(start)
        data["end"] = list(end)
    if "diameter_mm" in data:
        data["diameter_mm"] = data["diameter_mm"] * scale

    cx, cy = item.placement.center_xy_mm
    cx *= scale
    cy *= scale
    cos_a = math.cos(angle_rad)
    sin_a = math.sin(angle_rad)
    new_cx = cx * cos_a - cy * sin_a + offset[0]
    new_cy = cx * sin_a + cy * cos_a + offset[1]

    return replace(
        item,
        geometry=Geometry(data=data),
        placement=Placement(center_xy_mm=(new_cx, new_cy)),
        shape_id=shape_id,
    )


def _item_shape(item: Item) -> BaseGeometry:
    assert item.geometry is not None
    assert item.placement is not None
    cx, cy = item.placement.center_xy_mm
    data = item.geometry.data
    if item.type == "Circle":
        return Point(cx, cy).buffer(data["diameter_mm"] / 2, resolution=16)
    if "points" in data:
        points = [(cx + p[0], cy + p[1]) for p in data["points"]]
        return Polygon(points) if item.type == "Polygon" else LineString(points)
    if "start" in data and "end" in data:
        return LineString([(cx + data["start"][0], cy + data["start"][1]), (cx + data["end"][0], cy + data["end"][1])])
    raise ValueError(f"item_inside_domain: unsupported item type '{item.type}' with keys {sorted(data)}")


def item_inside_domain(item: Item, domain: Domain) -> bool:
    region = domain.polygon if item.type == "Circle" else domain.polygon.buffer(_CONTAINMENT_TOLERANCE_MM)
    return bool(region.contains(_item_shape(item)))


__all__ = [
    "REPEAT_POINT_BUDGET",
    "EngravingCopies",
    "Similarity",
    "check_repeat_budget",
    "item_inside_domain",
    "place_item",
    "repeat_transforms",
]
