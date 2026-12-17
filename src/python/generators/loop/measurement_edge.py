from __future__ import annotations

from typing import TYPE_CHECKING

from generators.core import GeneratorResult
from generators.measurement_helpers import measurement_items
from generators.params.loop import MeasurementEdgeParams

if TYPE_CHECKING:
    from domains import Domain


def measurement_edge_generator(
    domain: Domain,
    params: MeasurementEdgeParams,
    *,
    allow_empty: bool = False,
    shape_id_prefix: str = "measurement_edge",
) -> GeneratorResult:
    return measurement_items(
        domain,
        params,
        edges=params.edges,
        allow_empty=allow_empty,
        shape_id_prefix=shape_id_prefix,
        generator_name="MeasurementEdgeGenerator",
    )


__all__ = ["measurement_edge_generator"]
