from __future__ import annotations

import math
from typing import TYPE_CHECKING

from core.work_coordinates import WorkCoordinates
from generators.core import (
    GeneratorResult,
    validate_domain_for_generation,
)
from generators.curves.emit import LengthLever, curve_items
from generators.params.area import RoseCurveParams
from generators.utils import get_local_bounds

if TYPE_CHECKING:
    from collections.abc import Sequence

    from domains import Domain
    from domains.domain import Point2D
    from generators.placement import Similarity


def rose_curve_generator(
    domain: Domain,
    params: RoseCurveParams,
    *,
    allow_empty: bool = False,
    shape_id_prefix: str = "rose",
    transforms: Sequence[Similarity] | None = None,
    coordinates: WorkCoordinates | None = None,
) -> GeneratorResult:
    if not validate_domain_for_generation(
        domain,
        min_area_mm2=1.0,
        allow_empty=allow_empty,
        generator_name="RoseCurveGenerator",
    ):
        return []

    local_bounds = get_local_bounds(domain)
    size = params.size_mm if params.size_mm is not None else 0.9 * min(local_bounds.width, local_bounds.height)
    radius = size / 2
    k = params.lobes
    period = math.pi if k % 2 else 2 * math.pi

    def rose(t: float) -> Point2D:
        r = radius * math.cos(k * t)
        return (r * math.cos(t), r * math.sin(t))

    return curve_items(
        domain,
        rose,
        period,
        initial_segments=32 * k,
        style=params,
        generator_name="RoseCurveGenerator",
        figure=f"curve of size {size:.1f}mm",
        shape_id_prefix=shape_id_prefix,
        allow_empty=allow_empty,
        length_lever=LengthLever(f"{k} lobes", "lobes"),
        transforms=transforms,
        coordinates=coordinates,
    )


__all__ = ["rose_curve_generator"]
