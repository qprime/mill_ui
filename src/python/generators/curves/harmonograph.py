from __future__ import annotations

import math
from typing import TYPE_CHECKING

from core.work_coordinates import WorkCoordinates
from generators.core import (
    GeneratorResult,
    validate_domain_for_generation,
)
from generators.curves.emit import LengthLever, curve_items, length_budget_error
from generators.curves.sampler import POINT_BUDGET
from generators.params.area import HarmonographCurveParams, HarmonographPendulumParams

if TYPE_CHECKING:
    from collections.abc import Sequence

    from domains import Domain
    from domains.domain import Point2D
    from generators.placement import Similarity

PRESAMPLE_PER_OSCILLATION = 64
SEGMENTS_PER_OSCILLATION = 8

_Swing = tuple[float, float, float, float]


def _swings(pendulums: tuple[HarmonographPendulumParams, ...], axis: str) -> list[_Swing]:
    return [
        (p.amplitude_mm, 2 * math.pi * p.frequency, math.radians(p.phase_deg), p.damping)
        for p in pendulums
        if p.axis == axis
    ]


def _displacement(swings: list[_Swing], t: float) -> float:
    return sum(
        amplitude * math.sin(omega * t + phase) * math.exp(-damping * t) for amplitude, omega, phase, damping in swings
    )


def harmonograph_curve_generator(
    domain: Domain,
    params: HarmonographCurveParams,
    *,
    allow_empty: bool = False,
    shape_id_prefix: str = "harmonograph",
    transforms: Sequence[Similarity] | None = None,
    coordinates: WorkCoordinates | None = None,
) -> GeneratorResult:
    if not validate_domain_for_generation(
        domain,
        min_area_mm2=1.0,
        allow_empty=allow_empty,
        generator_name="HarmonographCurveGenerator",
    ):
        return []

    swings_x = _swings(params.pendulums, "x")
    swings_y = _swings(params.pendulums, "y")
    frequency_max = max(p.frequency for p in params.pendulums)
    oscillations = math.ceil(frequency_max * params.cycles)
    initial_segments = SEGMENTS_PER_OSCILLATION * oscillations
    lever = LengthLever(f"{params.cycles} cycles at frequency {frequency_max}", "cycles")
    if initial_segments >= POINT_BUDGET:
        raise length_budget_error("HarmonographCurveGenerator", lever, params.tolerance_mm)

    scale = 1.0
    if params.size_mm is not None:
        count = PRESAMPLE_PER_OSCILLATION * oscillations
        times = [params.cycles * i / (count - 1) for i in range(count)]
        xs = [_displacement(swings_x, t) for t in times]
        ys = [_displacement(swings_y, t) for t in times]
        scale = params.size_mm / max(max(xs) - min(xs), max(ys) - min(ys))

    def harmonograph(t: float) -> Point2D:
        return (scale * _displacement(swings_x, t), scale * _displacement(swings_y, t))

    return curve_items(
        domain,
        harmonograph,
        params.cycles,
        initial_segments=initial_segments,
        style=params,
        generator_name="HarmonographCurveGenerator",
        figure="figure",
        shape_id_prefix=shape_id_prefix,
        allow_empty=allow_empty,
        length_lever=lever,
        transforms=transforms,
        coordinates=coordinates,
    )


__all__ = ["harmonograph_curve_generator"]
