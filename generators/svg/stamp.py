from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from core.work_coordinates import WorkCoordinates
from domains.transforms import local_to_sheet_batch
from generators.core import (
    GeneratorResult,
    GeneratorSkipError,
    generate_shape_id,
    validate_domain_for_generation,
)
from generators.placement import EngravingCopies, Similarity, check_repeat_budget, item_inside_domain
from generators.svg.params import SVGPathParams
from generators.svg.parser import (
    Polyline,
    parse_svg_path,
    polylines_bounds,
)
from layout_ast.layout import Feature, Geometry, Item, Placement

if TYPE_CHECKING:
    from collections.abc import Sequence

    from domains import Domain


def svg_stamp_generator(
    domain: Domain,
    params: SVGPathParams,
    *,
    allow_empty: bool = False,
    shape_id_prefix: str = "svg",
    transforms: Sequence[Similarity] | None = None,
    coordinates: WorkCoordinates | None = None,
) -> GeneratorResult:
    if transforms is not None and (params.is_through or params.feature_type not in ("engrave", "pocket")):
        raise ValueError("Repeat SvgStamp child requires engrave or pocket at a finite depth")
    if not validate_domain_for_generation(domain, allow_empty=allow_empty, generator_name="svg_stamp_generator"):
        return []

    polylines = parse_svg_path(params.svg_path, tolerance=params.tolerance)

    if not polylines:
        if allow_empty:
            return []
        raise GeneratorSkipError("svg_stamp_generator: SVG path produced no geometry")

    polylines = [p for p in polylines if len(p) >= 2]

    if not polylines:
        if allow_empty:
            return []
        raise GeneratorSkipError("svg_stamp_generator: SVG path produced no valid polylines")

    x_min, y_min, x_max, y_max = polylines_bounds(polylines)
    svg_width = x_max - x_min
    svg_height = y_max - y_min

    if svg_width < 1e-10 or svg_height < 1e-10:
        if allow_empty:
            return []
        raise GeneratorSkipError("svg_stamp_generator: SVG has degenerate dimensions")

    domain_bounds = domain.bounds

    transform = _calculate_transform(
        svg_bounds=(x_min, y_min, x_max, y_max),
        domain_bounds=domain_bounds,
        scale_mode=params.scale_mode,
        svg_unit_mm=params.svg_unit_mm,
        center=params.center,
        invert_y=params.invert_y,
    )

    local_polylines = _transform_polylines(polylines, transform)
    if transforms is not None:
        check_repeat_budget(
            sum(map(len, local_polylines)),
            len(transforms),
            "svg_stamp_generator",
            remedy="lower count or simplify the path",
        )
    base_polylines = _to_sheet_coordinates(local_polylines, domain)
    closure = [_is_closed_polyline(polyline) for polyline in base_polylines]
    feature = Feature(
        type=params.feature_type,
        depth_mm=params.depth_mm,
        side="on" if params.feature_type == "profile" else None,
        is_through=params.is_through,
    )
    items: GeneratorResult = []
    engravings = EngravingCopies(coordinates) if transforms is not None and feature.type == "engrave" else None
    for step in transforms if transforms is not None else (None,):
        sheet_polylines = (
            base_polylines
            if step is None or step == Similarity()
            else _to_sheet_coordinates([step.apply(polyline) for polyline in local_polylines], domain)
        )
        candidates = [
            _stamp_item(polyline, closed, feature) for polyline, closed in zip(sheet_polylines, closure, strict=True)
        ]
        if step is not None and not all(item_inside_domain(item, domain) for item in candidates):
            continue
        if engravings is not None:
            candidates = [candidates[index] for index in engravings.retain_indices(sheet_polylines)]
        items.extend(
            replace(item, shape_id=generate_shape_id(shape_id_prefix, index))
            for index, item in enumerate(candidates, start=len(items))
        )

    if not items and not allow_empty:
        raise GeneratorSkipError("svg_stamp_generator: No valid Items produced from SVG")

    return items


def _stamp_item(polyline: Polyline, is_closed: bool, feature: Feature) -> Item:
    x_min, y_min, x_max, y_max = polylines_bounds([polyline])
    cx, cy = (x_min + x_max) / 2, (y_min + y_max) / 2
    return Item(
        kind="shape",
        type="Polygon" if is_closed and feature.type in ("pocket", "profile") else "Polyline",
        geometry=Geometry(data={"points": [[x - cx, y - cy] for x, y in polyline]}),
        placement=Placement(center_xy_mm=(cx, cy)),
        feature=feature,
    )


def _calculate_transform(
    svg_bounds: tuple[float, float, float, float],
    domain_bounds,
    scale_mode: str,
    svg_unit_mm: float,
    center: bool,
    invert_y: bool,
) -> dict:
    x_min, y_min, x_max, y_max = svg_bounds
    svg_width = x_max - x_min
    svg_height = y_max - y_min

    domain_width = domain_bounds.width
    domain_height = domain_bounds.height

    if scale_mode == "fit":
        scale = min(domain_width / svg_width, domain_height / svg_height)
        scale_x = scale
        scale_y = scale
    elif scale_mode == "fill":
        scale = max(domain_width / svg_width, domain_height / svg_height)
        scale_x = scale
        scale_y = scale
    else:
        scale_x = svg_unit_mm
        scale_y = svg_unit_mm

    if invert_y:
        scale_y = -scale_y

    if center:
        svg_cx = (x_min + x_max) / 2
        svg_cy = (y_min + y_max) / 2

        offset_x = -svg_cx * scale_x
        offset_y = -svg_cy * scale_y
    else:
        offset_x = -x_min * scale_x
        offset_y = -y_min * scale_y

    return {
        "scale_x": scale_x,
        "scale_y": scale_y,
        "offset_x": offset_x,
        "offset_y": offset_y,
    }


def _transform_polylines(
    polylines: list[Polyline],
    transform: dict,
) -> list[Polyline]:
    scale_x = transform["scale_x"]
    scale_y = transform["scale_y"]
    offset_x = transform["offset_x"]
    offset_y = transform["offset_y"]

    return [[(x * scale_x + offset_x, y * scale_y + offset_y) for x, y in polyline] for polyline in polylines]


def _to_sheet_coordinates(
    local_polylines: list[Polyline],
    domain: Domain,
) -> list[Polyline]:
    return [local_to_sheet_batch(polyline, domain) for polyline in local_polylines]


def _is_closed_polyline(polyline: Polyline, tolerance: float = 0.01) -> bool:
    if len(polyline) < 3:
        return False

    first = polyline[0]
    last = polyline[-1]

    dx = abs(first[0] - last[0])
    dy = abs(first[1] - last[1])

    return dx <= tolerance and dy <= tolerance


__all__ = [
    "svg_stamp_generator",
]
