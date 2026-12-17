from dataclasses import replace

import pytest

from nesting.api import nest_and_generate, nest_parts
from nesting.sheet_packer import PackingAlgorithm, pack_sheets
from nesting.types import PartSpec, SheetSpec
from pml.nest_parser import HoldingSpec


@pytest.mark.parametrize("algorithm", list(PackingAlgorithm))
def test_retry_preserves_profile_shape_and_retention(algorithm):
    part = {
        "name": "disk",
        "width_mm": 100,
        "height_mm": 100,
        "quantity": 2,
        "shape": "Circle",
        "holding": {"onion_skin_mm": 0.4},
    }
    first = nest_parts([part], 120, 120, 19, kerf_mm=0, max_sheets=1, algorithm=algorithm.value)
    assert first["total_parts"] == 1
    (remaining,) = first["unplaced"]
    assert remaining["quantity"] == 1
    retry = nest_and_generate([remaining], 120, 120, 19, kerf_mm=0, algorithm=algorithm.value)
    (sheet,) = retry["output"]
    (disk,) = sheet.items
    assert disk.type == "Circle"
    assert disk.feature.type == "profile"
    assert disk.feature.onion_skin_mm == 0.4
    assert disk.placement.center_xy_mm == (50, 50)


@pytest.mark.parametrize("algorithm", list(PackingAlgorithm))
def test_limited_stock_changes_only_the_outstanding_quantity(algorithm):
    points = ((0, 0), (100, 0), (0, 100))
    part = PartSpec(
        "gusset",
        100,
        100,
        quantity=3,
        allow_rotation=False,
        shape="Polygon",
        geometry_points=points,
        shape_params={"points": points},
        holding=HoldingSpec(tab_count=3, tab_height_mm=2, tab_width_mm=6),
    )
    too_large = replace(part, name="oversize", width_mm=101)
    result = pack_sheets([part, too_large], SheetSpec(120, 120, 19, kerf_mm=0), max_sheets=1, algorithm=algorithm)
    assert result.total_parts == 1
    assert {p.name: p for p in result.unplaced_parts} == {"oversize": too_large, "gusset": replace(part, quantity=2)}
    assert part.quantity == 3
