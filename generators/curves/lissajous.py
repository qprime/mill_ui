from __future__ import annotations

import math
from typing import TYPE_CHECKING

from core.work_coordinates import WorkCoordinates
from generators.core import (
    GeneratorResult,
    validate_domain_for_generation,
)
from generators.curves.emit import curve_items
from generators.params.area import LissajousCurveParams
from generators.utils import get_local_bounds

if TYPE_CHECKING:
    from collections.abc import Sequence

    from domains import Domain
    from domains.domain import Point2D
    from generators.placement import Similarity


def _first_set(*values: float | None, default: float) -> float:
    for value in values:
        if value is not None:
            return value
    return default


def lissajous_curve_generator(
    domain: Domain,
    params: LissajousCurveParams,
    *,
    allow_empty: bool = False,
    shape_id_prefix: str = "lissajous",
    transforms: Sequence[Similarity] | None = None,
    coordinates: WorkCoordinates | None = None,
) -> GeneratorResult:
    if not validate_domain_for_generation(
        domain,
        min_area_mm2=1.0,
        allow_empty=allow_empty,
        generator_name="LissajousCurveGenerator",
    ):
        return []

    local_bounds = get_local_bounds(domain)
    width = _first_set(params.width_mm, params.size_mm, default=0.9 * local_bounds.width)
    height = _first_set(params.height_mm, params.size_mm, default=0.9 * local_bounds.height)
    common = math.gcd(params.frequency_x, params.frequency_y)
    fx = params.frequency_x // common
    fy = params.frequency_y // common
    phase = math.radians(params.phase_deg)
    half_width = width / 2
    half_height = height / 2

    def lissajous(t: float) -> Point2D:
        return (half_width * math.sin(fx * t + phase), half_height * math.sin(fy * t))

    return curve_items(
        domain,
        lissajous,
        2 * math.pi,
        initial_segments=32 * max(fx, fy),
        style=params,
        generator_name="LissajousCurveGenerator",
        figure=f"{width:.1f}mm x {height:.1f}mm figure",
        shape_id_prefix=shape_id_prefix,
        allow_empty=allow_empty,
        transforms=transforms,
        coordinates=coordinates,
    )


__all__ = ["lissajous_curve_generator"]
