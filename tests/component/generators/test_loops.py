from dataclasses import replace

import pytest

from domains import Domain
from generators import (
    BeadParams,
    ChamferParams,
    GeneratorSkipError,
    ProfileParams,
    bead_generator,
    chamfer_generator,
    profile_generator,
)


@pytest.fixture(params=["profile", "chamfer", "bead"])
def loop_generator(request):
    if request.param == "profile":
        return profile_generator, ProfileParams(side="on", depth="through")
    if request.param == "chamfer":
        return chamfer_generator, ChamferParams(width_mm=3, depth_mm=2)
    return bead_generator, BeadParams(width_mm=6, depth_mm=3, offset_mm=5)


@pytest.mark.parametrize(
    ("selection", "indices"),
    [
        ("outer_only", [0]),
        ("inner_only", [1, 2]),
        ("all_loops", [0, 1, 2]),
        ([0, 2], [0, 2]),
    ],
    ids=["outer", "inner", "all", "second-hole"],
)
def test_selected_loops_have_correct_identity_position_and_side(loop_generator, selection, indices):
    generate, params = loop_generator
    outer = [(0, 0), (200, 0), (200, 100), (0, 100)]
    first = [(20, 20), (80, 20), (80, 80), (20, 80)]
    second = [(120, 20), (180, 20), (180, 80), (120, 80)]
    domain = Domain.from_polygon(outer, holes=[first, second])
    items = generate(domain, replace(params, loop_selection=selection))
    centers = [(100, 50), (50, 50), (150, 50)]
    for item, index in zip(items, indices, strict=True):
        suffix = "_outer" if index == 0 else f"_inner_{index}"
        assert item.shape_id.endswith(suffix)
        assert item.placement.center_xy_mm == pytest.approx(centers[index])
        if isinstance(params, ChamferParams):
            assert item.feature.side == ("inside" if index else "outside")
        elif isinstance(params, ProfileParams):
            assert item.feature.side == "on"


@pytest.mark.parametrize(
    ("selection", "message"), [([0, 1], "index"), ("inner_only", "No loops")], ids=["bad-index", "no-holes"]
)
def test_unavailable_loops_are_skipped_only_when_allowed(loop_generator, selection, message):
    generate, params = loop_generator
    domain = Domain.from_rectangle(100, 100)
    selected = replace(params, loop_selection=selection)
    with pytest.raises(GeneratorSkipError, match=message):
        generate(domain, selected)
    assert generate(domain, selected, allow_empty=True) == []
