from itertools import combinations

import pytest
from shapely.geometry import box

from nesting.sheet_packer import PackingAlgorithm, pack_sheets
from nesting.types import PartSpec, SheetSpec


@pytest.mark.parametrize("algorithm", list(PackingAlgorithm))
def test_kerf_and_gap_margin_separate_nominal_parts(algorithm):
    parts = [PartSpec(name="panel", width_mm=100, height_mm=60, quantity=4, allow_rotation=False)]
    sheet = SheetSpec(width_mm=225, height_mm=145, thickness_mm=19, margin_mm=10, kerf_mm=3, gap_margin_mm=2)

    result = pack_sheets(parts, sheet, algorithm=algorithm)

    assert result.total_sheets == 1
    assert result.total_parts == 4
    regions = [box(p.x_mm - 50, p.y_mm - 30, p.x_mm + 50, p.y_mm + 30) for p in result.sheets[0].placements]
    assert all(a.distance(b) >= 5 - 1e-9 for a, b in combinations(regions, 2))
    assert all(box(10, 10, 215, 135).covers(region) for region in regions)


@pytest.mark.parametrize("algorithm", list(PackingAlgorithm))
def test_exact_sheet_fit_does_not_require_a_trailing_part_gap(algorithm):
    parts = [PartSpec(name="panel", width_mm=200, height_mm=100, allow_rotation=False)]
    sheet = SheetSpec(width_mm=220, height_mm=120, thickness_mm=19, margin_mm=10, kerf_mm=3)

    result = pack_sheets(parts, sheet, algorithm=algorithm)

    assert result.total_sheets == 1
    assert result.total_parts == 1
    assert not result.unplaced_parts


def test_parts_require_multiple_sheets():

    parts = [PartSpec(name="large", width_mm=400, height_mm=400, quantity=4)]
    sheet = SheetSpec(width_mm=500, height_mm=500, thickness_mm=19, margin_mm=10, kerf_mm=0)

    result = pack_sheets(parts, sheet)

    assert result.total_sheets == 4
    assert result.total_parts == 4
    assert len(result.unplaced_parts) == 0


def test_mixed_part_sizes():
    parts = [
        PartSpec(name="large", width_mm=400, height_mm=400, quantity=2),
        PartSpec(name="small", width_mm=100, height_mm=100, quantity=10),
    ]
    sheet = SheetSpec(width_mm=1000, height_mm=1000, thickness_mm=19, margin_mm=10, kerf_mm=6)

    result = pack_sheets(parts, sheet)

    assert result.total_parts == 12
    assert not result.unplaced_parts


def test_part_too_large():
    parts = [PartSpec(name="huge", width_mm=2000, height_mm=2000, quantity=1)]
    sheet = SheetSpec(width_mm=1000, height_mm=1000, thickness_mm=19)

    result = pack_sheets(parts, sheet)

    assert result.total_sheets == 0
    assert result.total_parts == 0
    assert len(result.unplaced_parts) == 1
    assert result.unplaced_parts[0].name == "huge"


def test_some_parts_too_large():
    parts = [
        PartSpec(name="fits", width_mm=200, height_mm=200, quantity=2),
        PartSpec(name="huge", width_mm=2000, height_mm=2000, quantity=1),
    ]
    sheet = SheetSpec(width_mm=500, height_mm=500, thickness_mm=19)

    result = pack_sheets(parts, sheet)

    assert result.total_parts == 2
    assert len(result.unplaced_parts) == 1
    assert result.unplaced_parts[0].name == "huge"


def test_zero_quantity_ignored():
    parts = [
        PartSpec(name="real", width_mm=200, height_mm=200, quantity=1),
        PartSpec(name="placeholder", width_mm=100, height_mm=100, quantity=0),
    ]
    sheet = SheetSpec(width_mm=500, height_mm=500, thickness_mm=19)

    result = pack_sheets(parts, sheet)

    assert result.total_parts == 1


def test_max_sheets_limit():

    parts = [PartSpec(name="part", width_mm=400, height_mm=400, quantity=10)]
    sheet = SheetSpec(width_mm=500, height_mm=500, thickness_mm=19, margin_mm=10, kerf_mm=0)

    result = pack_sheets(parts, sheet, max_sheets=2)

    assert result.total_sheets == result.total_parts == 2
    (remaining,) = result.unplaced_parts
    assert remaining.quantity == 8


def test_placements_have_correct_coords():
    parts = [PartSpec(name="panel", width_mm=100, height_mm=100, quantity=1)]
    sheet = SheetSpec(width_mm=500, height_mm=500, thickness_mm=19, margin_mm=20)

    result = pack_sheets(parts, sheet)

    assert result.total_sheets == 1
    p = result.sheets[0].placements[0]

    assert p.x_mm == 70, f"Expected x=70, got {p.x_mm}"
    assert p.y_mm == 70, f"Expected y=70, got {p.y_mm}"


def test_utilization_calculated():
    parts = [PartSpec(name="half", width_mm=480, height_mm=480, quantity=1)]
    sheet = SheetSpec(width_mm=1000, height_mm=1000, thickness_mm=19, margin_mm=10)

    result = pack_sheets(parts, sheet)

    assert result.total_sheets == 1
    util = result.sheets[0].utilization
    assert 0.23 < util < 0.25, f"Expected ~24% utilization, got {util * 100:.1f}%"


@pytest.mark.parametrize("algorithm", list(PackingAlgorithm))
@pytest.mark.parametrize("allow", [False, True])
def test_only_quarter_turn_fits(algorithm, allow):
    part = PartSpec(name="long", width_mm=800, height_mm=200, allow_rotation=allow)
    sheet = SheetSpec(width_mm=220, height_mm=820, thickness_mm=19, margin_mm=10)
    result = pack_sheets([part], sheet, algorithm=algorithm)
    if allow:
        (placement,) = result.sheets[0].placements
        assert placement.rotated
        assert placement.bounds == (10, 10, 210, 810)
        assert not result.unplaced_parts
    else:
        assert not result.sheets
        assert result.unplaced_parts == (part,)


def test_recipe16_scenario():
    parts = [
        PartSpec(name="door", width_mm=457, height_mm=597, quantity=4),
        PartSpec(name="drawer", width_mm=254, height_mm=152, quantity=7),
    ]

    sheet = SheetSpec(
        width_mm=1245,
        height_mm=1232,
        thickness_mm=19,
        margin_mm=10,
        kerf_mm=6,
    )

    result = pack_sheets(parts, sheet)

    assert result.total_sheets >= 1
    assert result.total_sheets <= 2

    placed_doors = 0
    placed_drawers = 0
    for sheet_layout in result.sheets:
        for p in sheet_layout.placements:
            if p.part_spec.name == "door":
                placed_doors += 1
            elif p.part_spec.name == "drawer":
                placed_drawers += 1

    assert placed_doors == 4, f"Expected 4 doors, got {placed_doors}"

    assert placed_drawers == 7, f"Expected 7 drawers, got {placed_drawers}"


def test_door_order_conservation_and_packing_quality():
    sizes = {"large_door": (457, 597, 20), "small_door": (305, 203, 15), "tall_door": (457, 914, 2)}
    parts = [PartSpec(name=name, width_mm=w, height_mm=h, quantity=q) for name, (w, h, q) in sizes.items()]
    sheet = SheetSpec(width_mm=1220, height_mm=2440, thickness_mm=19, margin_mm=10, kerf_mm=6)
    expected = sorted((name, i) for name, (_, _, q) in sizes.items() for i in range(q))
    results = {algorithm: pack_sheets(parts, sheet, algorithm=algorithm) for algorithm in PackingAlgorithm}
    for result in results.values():
        assert result.total_sheets >= 3
        assert result.total_parts == 37
        assert not result.unplaced_parts
        identities = []
        for layout in result.sheets:
            regions = []
            for placed in layout.placements:
                name = placed.part_spec.name
                identities.append((name, placed.instance_id))
                w, h, _ = sizes[name]
                if placed.rotated:
                    w, h = h, w
                x, y = placed.x_mm, placed.y_mm
                regions.append(box(x - w / 2, y - h / 2, x + w / 2, y + h / 2))
            assert all(box(10, 10, 1210, 2430).covers(region) for region in regions)
            assert all(a.distance(b) >= 6 - 1e-9 for a, b in combinations(regions, 2))
        assert sorted(identities) == expected
    rects, guillotine = results[PackingAlgorithm.MAXRECTS], results[PackingAlgorithm.GUILLOTINE]
    assert rects.total_sheets <= guillotine.total_sheets
    assert rects.overall_utilization_percent >= guillotine.overall_utilization_percent - 5


def test_sheet_index_increments():
    parts = [PartSpec(name="part", width_mm=900, height_mm=900, quantity=3)]
    sheet = SheetSpec(width_mm=1000, height_mm=1000, thickness_mm=19, margin_mm=10, kerf_mm=0)

    result = pack_sheets(parts, sheet)

    assert result.total_sheets == 3

    for i, sheet_layout in enumerate(result.sheets):
        assert sheet_layout.sheet_index == i, f"Sheet {i} has wrong index {sheet_layout.sheet_index}"


def test_instance_ids_preserved():
    parts = [PartSpec(name="item", width_mm=100, height_mm=100, quantity=3)]
    sheet = SheetSpec(width_mm=500, height_mm=500, thickness_mm=19, margin_mm=10, kerf_mm=0)

    result = pack_sheets(parts, sheet)

    instance_ids = []
    for sheet_layout in result.sheets:
        for p in sheet_layout.placements:
            instance_ids.append(p.instance_id)

    assert sorted(instance_ids) == [0, 1, 2]


@pytest.mark.parametrize("algorithm", list(PackingAlgorithm))
@pytest.mark.parametrize("part_width, expected_sheets", [(200, 1), (200.1, 0)])
def test_edge_clearance_reserves_stock_without_shrinking_parts(algorithm, part_width, expected_sheets):
    part = PartSpec(name="panel", width_mm=part_width, height_mm=100, allow_rotation=False)
    sheet = SheetSpec(width_mm=232, height_mm=132, thickness_mm=19, margin_mm=10, kerf_mm=6)

    result = pack_sheets([part], sheet, algorithm=algorithm, edge_clearance_mm=6)

    assert result.total_sheets == expected_sheets
    if expected_sheets:
        (placement,) = result.sheets[0].placements
        assert placement.bounds == (16, 16, 216, 116)
        assert placement.effective_width_mm == part_width
        assert placement.effective_height_mm == 100
    else:
        assert result.unplaced_parts == (part,)
