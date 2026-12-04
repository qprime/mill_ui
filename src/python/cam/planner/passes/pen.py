from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise
from math import ceil, dist, floor, isfinite

from shapely import get_parts, make_valid, node
from shapely.affinity import rotate
from shapely.geometry import LineString, MultiPolygon, Polygon, box
from shapely.geometry.base import BaseGeometry
from shapely.ops import polygonize, unary_union

from cam.model.machine import Machine
from cam.model.setup import Setup
from cam.model.stock import Stock
from cam.moves import Move
from cam.ops.engrave import engrave_lines
from cam.planner.passes.tools import ToolSelection
from cam.primitives import circle, rectangle, rounded_rect
from cam.types import Vec2
from config.machine_loader import MachineConfig
from core.constants import FeatureType, ShapeType
from core.geometry import engraving_paths, extract_shape_geometry, pocket_region
from core.work_coordinates import POSITION_PRECISION as POSITION_PRECISION
from core.work_coordinates import WorkCoordinates, round_position
from domains.domain import Bounds2D
from ir.removal_intent import RemovalIntent
from layout_ast.layout import Sheet

_POSITION_INCREMENT_MM = 10.0**-POSITION_PRECISION
_HATCH_ANGLE_DEG = 45.0
_HATCH_BANDS_MM = ((2.0, 6.0), (4.0, 4.0), (6.0, 3.0))
_DEEP_HATCH_SPACING_MM = 2.0
_HATCH_MIN_MARK_WIDTHS = 3.0
_BOUNDS_TOLERANCE_MM = 1e-9
# Sender ignores initial XY changes of 0.001 mm or less. Its live preflight
# additionally checks measurability against the installed machine's resolution.
_MIN_FIRST_MOVE_MM = 0.001
# Leave one output increment above Sender's 0.040 mm tolerance for offset arithmetic.
MIN_PEN_CLEARANCE_MM = 0.041

Point = tuple[float, float]
Stroke = tuple[Point, ...]


class PlotError(ValueError):
    pass


@dataclass(frozen=True)
class PenFeature:
    intent: RemovalIntent
    strokes: tuple[Stroke, ...]


@dataclass(frozen=True)
class PenPlan:
    tool: ToolSelection
    clearance_mm: float
    features: tuple[PenFeature, ...]
    moves: tuple[Move, ...]

    @property
    def strokes(self) -> tuple[Stroke, ...]:
        return tuple(stroke for feature in self.features for stroke in feature.strokes)

    @property
    def entry_xy(self) -> Point:
        return self.features[0].strokes[0][0]


def _rectangle(bounds: Bounds2D) -> Stroke:
    return tuple((p.x, p.y) for p in rectangle(bounds.width, bounds.height, Vec2(bounds.x_min, bounds.y_min)).points)


def _outline_strokes(intent: RemovalIntent) -> tuple[Stroke, ...]:
    cx, cy = intent.bounds.center
    shape = intent.shape
    geometry = extract_shape_geometry(shape, intent.bounds, intent.shape_geometry)
    islands = tuple(island.bounds for island in intent.constraints.islands)
    outlines: tuple[Stroke, ...]

    if islands and (ShapeType.is_rect(shape) or ShapeType.is_polygon(shape)):
        region = pocket_region(shape, geometry, (cx, cy), islands)
        if region is None or region.is_empty:
            return ()
        polygons = (
            (region,) if isinstance(region, Polygon) else region.geoms if isinstance(region, MultiPolygon) else ()
        )
        return tuple(tuple(ring.coords) for polygon in polygons for ring in (polygon.exterior, *polygon.interiors))

    if ShapeType.is_rect(shape):
        outlines = (_rectangle(intent.bounds),)
    elif ShapeType.is_circle(shape):
        radius = (geometry.diameter_mm or 0) / 2
        # Include the four extrema and begin at the leftmost point.
        outlines = (tuple((cx - p.x, cy - p.y) for p in circle(Vec2(0, 0), radius, segments=256).points),)
    elif shape == ShapeType.ROUNDED_RECT:
        radius = geometry.radius_mm or 0.0
        radii = {
            key: radius if value is None else value
            for key, value in (
                ("tl", geometry.radius_tl_mm),
                ("tr", geometry.radius_tr_mm),
                ("br", geometry.radius_br_mm),
                ("bl", geometry.radius_bl_mm),
            )
        }
        outline = rounded_rect(intent.bounds.width, intent.bounds.height, radii, (cx, cy))
        outlines = (tuple((p.x, p.y) for p in outline.points),)
    elif ShapeType.is_polygon(shape) and geometry.points:
        rings = (geometry.points, *(geometry.holes or ()))
        outlines = tuple(tuple((x + cx, y + cy) for x, y in (*ring, ring[0])) for ring in rings if ring)
    else:
        return ()

    return (*outlines, *(_rectangle(bounds) for bounds in islands))


def _feature_strokes(intent: RemovalIntent) -> tuple[Stroke, ...]:
    kind = intent.hint_type
    if intent.face == "front":
        if kind == FeatureType.ENGRAVE:
            geometry = extract_shape_geometry(intent.shape, intent.bounds, intent.shape_geometry)
            return tuple(tuple(line) for line in engraving_paths(intent.shape, geometry, intent.bounds.center))
        if kind in (FeatureType.PROFILE, FeatureType.POCKET, FeatureType.OUTLINE):
            return _outline_strokes(intent)
    return ()


def _hatch_strokes(intent: RemovalIntent, outlines: tuple[Stroke, ...], mark_width_mm: float) -> tuple[Stroke, ...]:
    geometry = extract_shape_geometry(intent.shape, intent.bounds, intent.shape_geometry)
    islands = tuple(island.bounds for island in intent.constraints.islands)
    region = pocket_region(intent.shape, geometry, intent.bounds.center, islands)
    if region is None:
        region = Polygon(outlines[0]).difference(unary_union([Polygon(ring) for ring in outlines[1:]]))
    if not region.is_valid:
        region = make_valid(region)

    inset_mm = mark_width_mm / 2 + _POSITION_INCREMENT_MM
    area = rotate(region.buffer(-inset_mm, join_style="mitre"), -_HATCH_ANGLE_DEG, origin=(0, 0))
    if area.is_empty:
        return ()

    band_spacing_mm = next(
        (spacing for max_depth, spacing in _HATCH_BANDS_MM if intent.depth_mm() <= max_depth),
        _DEEP_HATCH_SPACING_MM,
    )
    min_spacing_mm = _HATCH_MIN_MARK_WIDTHS * mark_width_mm
    spacing_increase_mm = max(0.0, min_spacing_mm - _DEEP_HATCH_SPACING_MM)
    spacing_mm = band_spacing_mm + spacing_increase_mm
    return _hatch_grid_strokes(area, spacing_mm, phase_mm=0.0) or _hatch_grid_strokes(
        area, spacing_mm, phase_mm=area.representative_point().y
    )


def _hatch_grid_strokes(area: BaseGeometry, spacing_mm: float, *, phase_mm: float) -> tuple[Stroke, ...]:
    x_min, y_min, x_max, y_max = area.bounds
    strokes: list[Stroke] = []
    first_row = ceil((y_min - phase_mm) / spacing_mm)
    last_row = floor((y_max - phase_mm) / spacing_mm)
    for row in range(first_row, last_row + 1):
        y = phase_mm + row * spacing_mm
        line = LineString([(x_min, y), (x_max, y)])
        segments: list[Stroke] = []
        for part in get_parts(line.intersection(area)):
            if isinstance(part, LineString) and part.length > 2 * _POSITION_INCREMENT_MM:
                endpoints = [(x, y) for x, y in (part.coords[0], part.coords[-1])]
                segments.append(tuple(sorted(endpoints)))
        reverse = bool(row % 2)
        for segment_points in sorted(segments, reverse=reverse):
            segment = LineString(segment_points[::-1] if reverse else segment_points)
            stroke = rotate(segment, _HATCH_ANGLE_DEG, origin=(0, 0))
            strokes.append(tuple((x, y) for x, y in stroke.coords))
    return tuple(strokes)


def _rounded_stroke(stroke: Stroke, coordinates: WorkCoordinates, feature_id: str, *, boundary: bool) -> Stroke:
    rounded: list[Point] = []
    for point in stroke:
        x, y = coordinates.xy(point)
        if not isfinite(x) or not isfinite(y):
            raise PlotError(f"Feature {feature_id!r} has nonfinite plot coordinates")
        xy = (round_position(x), round_position(y))
        if not rounded or xy != rounded[-1]:
            rounded.append(xy)
    if len(rounded) < 2:
        raise PlotError(f"Feature {feature_id!r} has a stroke with no XY motion at 0.001 mm output precision")
    if boundary and next(iter(polygonize(node(LineString(rounded)))), None) is None:
        raise PlotError(f"Feature {feature_id!r}: closed boundary encloses no area at 0.001 mm output precision")
    return tuple(rounded)


def _validate_travel(
    strokes: tuple[Stroke, ...],
    intents: Sequence[RemovalIntent],
    sheet: Sheet,
    coordinates: WorkCoordinates,
    machine: MachineConfig,
    clearance_mm: float,
) -> None:
    extents = Bounds2D.from_points(point for stroke in strokes for point in stroke)
    lower = sheet.margin_mm - _BOUNDS_TOLERANCE_MM
    upper_x = sheet.width_mm - sheet.margin_mm + _BOUNDS_TOLERANCE_MM
    upper_y = sheet.height_mm - sheet.margin_mm + _BOUNDS_TOLERANCE_MM
    if not (lower <= extents.x_min <= extents.x_max <= upper_x and lower <= extents.y_min <= extents.y_max <= upper_y):
        raise PlotError("Plot moves must fit the sheet working area at 0.001 mm output precision")

    envelope = machine.machine
    z_min, z_max = envelope.envelope_z_min, envelope.envelope_z_max
    if extents.width > envelope.envelope_width + _BOUNDS_TOLERANCE_MM:
        raise PlotError("Plot X span exceeds the selected machine's X travel")
    if extents.height > envelope.envelope_height + _BOUNDS_TOLERANCE_MM:
        raise PlotError("Plot Y span exceeds the selected machine's Y travel")
    if z_min is not None and z_max is not None and clearance_mm > z_max - z_min + _BOUNDS_TOLERANCE_MM:
        raise PlotError("Plot clearance exceeds the selected machine's Z travel")

    keepouts = dict.fromkeys(keepout for intent in intents for keepout in intent.constraints.keepouts)
    if keepouts:
        transfers = [(a[-1], b[0]) for a, b in pairwise(strokes) if a[-1] != b[0]]
        travel = [LineString(points) for points in (*strokes, *transfers)]
        for keepout in keepouts:
            b = keepout.bounds
            x0, y0 = coordinates.xy((b.x_min, b.y_min))
            x1, y1 = coordinates.xy((b.x_max, b.y_max))
            if not all(isfinite(v) for v in (x0, y0, x1, y1)):
                raise PlotError(f"Keepout {keepout.reason!r} has nonfinite coordinates")
            region = box(x0, min(y0, y1), x1, max(y0, y1))
            if any(path.intersects(region) for path in travel):
                raise PlotError(f"Plot motion intersects keepout {keepout.reason!r}")


def plan_pen(
    intents: Sequence[RemovalIntent],
    *,
    tool: ToolSelection,
    sheet: Sheet,
    machine: MachineConfig,
    y_origin: str,
    clearance_mm: float,
    guide_ids: frozenset[str] = frozenset(),
    hatch: bool = False,
) -> PenPlan:
    if tool.kind != "pen":
        raise PlotError("Plotting requires a pen tool")
    if y_origin not in ("front", "back"):
        raise PlotError("Plot Y origin must be front or back")
    if not all(isfinite(v) for v in (sheet.width_mm, sheet.height_mm, sheet.margin_mm)) or sheet.margin_mm < 0:
        raise PlotError("Plotting requires finite sheet dimensions and a nonnegative margin")
    clearance_mm = round(clearance_mm, POSITION_PRECISION)
    if not isfinite(clearance_mm) or clearance_mm < MIN_PEN_CLEARANCE_MM:
        raise PlotError(f"Plot clearance must be finite and round to at least {MIN_PEN_CLEARANCE_MM:.3f} mm for Sender")

    coordinates = WorkCoordinates.for_sheet(sheet.margin_mm, sheet.height_mm, y_origin)
    features: list[PenFeature] = []
    for intent in intents:
        feature_id = intent.original_id or intent.shape_id or intent.region_id
        if intent.hint_type == FeatureType.POCKET and intent.depth_mm() == 0 and feature_id not in guide_ids:
            continue
        strokes = _feature_strokes(intent)
        if not strokes:
            raise PlotError(
                f"Selected feature {feature_id!r} has no supported pen layout "
                f"({intent.face} {intent.hint_type}, {intent.shape})"
            )
        boundary = intent.hint_type != FeatureType.ENGRAVE
        rounded = tuple(_rounded_stroke(s, coordinates, feature_id, boundary=boundary) for s in strokes)
        if (
            hatch
            and intent.hint_type == FeatureType.POCKET
            and intent.depth_profile.mode == "constant"
            and 0 < intent.depth_mm() < sheet.thickness_mm
        ):
            rounded += tuple(
                _rounded_stroke(s, coordinates, feature_id, boundary=False)
                for s in _hatch_strokes(intent, strokes, tool.diameter)
            )
        features.append(PenFeature(intent, rounded))
    ordered = tuple(stroke for feature in features for stroke in feature.strokes)
    if not ordered:
        raise PlotError("No strokes selected for plotting")
    if dist(*ordered[0][:2]) <= _MIN_FIRST_MOVE_MM + _BOUNDS_TOLERANCE_MM:
        raise PlotError("First pen stroke must start with an XY move longer than 0.001 mm")
    _validate_travel(ordered, intents, sheet, coordinates, machine, clearance_mm)

    setup = Setup(Stock(sheet.width_mm, sheet.height_mm, sheet.thickness_mm), tool.as_model(), Machine(), clearance_mm)
    moves = engrave_lines([list(stroke) for stroke in ordered], setup, z=0.0, start_on_first_stroke=True)
    return PenPlan(tool, clearance_mm, tuple(features), tuple(moves))
