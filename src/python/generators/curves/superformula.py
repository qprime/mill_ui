from __future__ import annotations

import math
from typing import TYPE_CHECKING

from core.work_coordinates import WorkCoordinates
from generators.core import (
    GeneratorResult,
    validate_domain_for_generation,
)
from generators.curves.emit import LengthLever, curve_items
from generators.params.area import SuperformulaCurveParams
from generators.utils import get_local_bounds

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from domains import Domain
    from domains.domain import Point2D
    from generators.placement import Similarity

SCALE_GRID_PER_LOBE = 256
PEAK_REFINE_ITERATIONS = 50
_GOLDEN_RATIO_CONJUGATE = (math.sqrt(5) - 1) / 2


def _log_radius(phi: float, params: SuperformulaCurveParams) -> float:
    angle = params.m * phi / 4
    terms = [
        exponent * math.log(abs(base) / scale)
        for base, scale, exponent in (
            (math.cos(angle), params.a, params.n2),
            (math.sin(angle), params.b, params.n3),
        )
        if base != 0.0
    ]
    peak = max(terms)
    log_sum = peak + math.log(sum(math.exp(term - peak) for term in terms))
    return -log_sum / params.n1


def _golden_section_max(fn: Callable[[float], float], low: float, high: float) -> float:
    inner_low = high - _GOLDEN_RATIO_CONJUGATE * (high - low)
    inner_high = low + _GOLDEN_RATIO_CONJUGATE * (high - low)
    value_low = fn(inner_low)
    value_high = fn(inner_high)
    for _ in range(PEAK_REFINE_ITERATIONS):
        if value_low > value_high:
            high, inner_high, value_high = inner_high, inner_low, value_low
            inner_low = high - _GOLDEN_RATIO_CONJUGATE * (high - low)
            value_low = fn(inner_low)
        else:
            low, inner_low, value_low = inner_low, inner_high, value_high
            inner_high = low + _GOLDEN_RATIO_CONJUGATE * (high - low)
            value_high = fn(inner_high)
    return max(value_low, value_high)


def superformula_curve_generator(
    domain: Domain,
    params: SuperformulaCurveParams,
    *,
    allow_empty: bool = False,
    shape_id_prefix: str = "superformula",
    transforms: Sequence[Similarity] | None = None,
    coordinates: WorkCoordinates | None = None,
) -> GeneratorResult:
    if not validate_domain_for_generation(
        domain,
        min_area_mm2=1.0,
        allow_empty=allow_empty,
        generator_name="SuperformulaCurveGenerator",
    ):
        return []

    local_bounds = get_local_bounds(domain)
    size = params.size_mm if params.size_mm is not None else 0.9 * min(local_bounds.width, local_bounds.height)
    radius = size / 2
    turns = 2 if params.m % 2 and (params.a != params.b or params.n2 != params.n3) else 1
    grid_step = 2 * math.pi / (SCALE_GRID_PER_LOBE * params.m)

    def log_radius(phi: float) -> float:
        return _log_radius(phi, params)

    peak = max(range(SCALE_GRID_PER_LOBE * params.m * turns), key=lambda i: log_radius(i * grid_step))
    log_radius_max = max(
        log_radius(peak * grid_step),
        _golden_section_max(log_radius, (peak - 1) * grid_step, (peak + 1) * grid_step),
    )

    def superformula(t: float) -> Point2D:
        r = radius * math.exp(log_radius(t) - log_radius_max)
        return (r * math.cos(t), r * math.sin(t))

    return curve_items(
        domain,
        superformula,
        2 * math.pi * turns,
        initial_segments=32 * params.m * turns,
        style=params,
        generator_name="SuperformulaCurveGenerator",
        figure=f"curve of size {size:.1f}mm",
        shape_id_prefix=shape_id_prefix,
        allow_empty=allow_empty,
        length_lever=LengthLever(f"{params.m} lobes", "m"),
        transforms=transforms,
        coordinates=coordinates,
    )


__all__ = ["superformula_curve_generator"]
