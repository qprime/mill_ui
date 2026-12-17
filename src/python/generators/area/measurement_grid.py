from __future__ import annotations

from typing import TYPE_CHECKING

from generators.core import GeneratorResult
from generators.measurement_helpers import measurement_items
from generators.params.area import MeasurementGridParams

if TYPE_CHECKING:
    from domains import Domain


def measurement_grid_generator(
    domain: Domain,
    params: MeasurementGridParams,
    *,
    allow_empty: bool = False,
    shape_id_prefix: str = "measurement_grid",
) -> GeneratorResult:
    return measurement_items(
        domain,
        params,
        edges=("bottom", "top", "left", "right"),
        allow_empty=allow_empty,
        shape_id_prefix=shape_id_prefix,
        generator_name="MeasurementGridGenerator",
    )


__all__ = ["measurement_grid_generator"]
