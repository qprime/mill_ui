from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol

from core.work_coordinates import WorkCoordinates
from domains.transforms import local_to_sheet_batch
from generators.core import GeneratorResult, GeneratorSkipError, generate_shape_id
from generators.curves.sampler import PointBudgetError, sample_parametric
from generators.placement import EngravingCopies, Similarity, check_repeat_budget
from generators.utils import (
    clip_polylines_to_domain,
    get_local_bounds,
    join_pieces_at_point,
    polyline_engrave_item,
    rotate_points,
)

if TYPE_CHECKING:
    from domains import Domain
    from domains.domain import Point2D
    from layout_ast.layout import Item


class CurveStyle(Protocol):
    @property
    def depth_mm(self) -> float: ...

    @property
    def rotation_deg(self) -> float: ...

    @property
    def tolerance_mm(self) -> float: ...

    @property
    def min_length_mm(self) -> float: ...


@dataclass(frozen=True)
class LengthLever:
    amount: str
    name: str


def length_budget_error(generator_name: str, lever: LengthLever, tolerance_mm: float) -> ValueError:
    return ValueError(
        f"{generator_name}: {lever.amount} exceed the sampler's point budget at tolerance "
        f"{tolerance_mm}mm; lower {lever.name} or raise tolerance"
    )


class CurveGenerator(Protocol):
    def __call__(
        self,
        domain: Domain,
        params: Any,
        *,
        allow_empty: bool = ...,
        shape_id_prefix: str = ...,
        transforms: Sequence[Similarity] | None = ...,
        coordinates: WorkCoordinates | None = ...,
    ) -> GeneratorResult: ...


def curve_items(
    domain: Domain,
    fn: Callable[[float], Point2D],
    t_end: float,
    *,
    initial_segments: int,
    style: CurveStyle,
    generator_name: str,
    figure: str,
    shape_id_prefix: str,
    allow_empty: bool,
    length_lever: LengthLever | None = None,
    transforms: Sequence[Similarity] | None = None,
    coordinates: WorkCoordinates | None = None,
) -> list[Item]:
    try:
        local_points = sample_parametric(
            fn, 0.0, t_end, tolerance_mm=style.tolerance_mm, initial_segments=initial_segments
        )
    except PointBudgetError as error:
        if length_lever is None:
            raise
        raise length_budget_error(generator_name, length_lever, style.tolerance_mm) from error
    closed = math.dist(local_points[0], local_points[-1]) <= style.tolerance_mm
    if closed:
        local_points[-1] = local_points[0]

    if style.rotation_deg != 0.0:
        local_points = rotate_points(local_points, math.radians(style.rotation_deg))
    if transforms is not None:
        check_repeat_budget(len(local_points), len(transforms), generator_name)

    pieces: list[list[Point2D]] = []
    copies = EngravingCopies(coordinates) if transforms is not None else None
    for transform in transforms if transforms is not None else (None,):
        copy = local_points if transform is None else transform.apply(local_points)
        sheet_points = local_to_sheet_batch(copy, domain)
        clipped = clip_polylines_to_domain([sheet_points], domain, min_length_mm=style.min_length_mm)
        if closed:
            clipped = join_pieces_at_point(clipped, sheet_points[0])
        if copies is not None:
            clipped = [clipped[index] for index in copies.retain_indices(clipped)]
        pieces.extend(clipped)

    if not pieces and not allow_empty:
        bounds = get_local_bounds(domain)
        raise GeneratorSkipError(
            f"{generator_name}: {figure} lies entirely outside domain {bounds.width:.1f}mm x {bounds.height:.1f}mm"
        )

    return [
        polyline_engrave_item(piece, style.depth_mm, generate_shape_id(shape_id_prefix, index))
        for index, piece in enumerate(pieces)
    ]


__all__ = ["CurveGenerator", "CurveStyle", "LengthLever", "curve_items", "length_budget_error"]
