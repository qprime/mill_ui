from copy import deepcopy

import pytest

from domains import Domain
from generators import (
    BeadParams,
    FlatPocketParams,
    FlutingParams,
    GridParams,
    HoleGridParams,
    WaveParams,
    bead_generator,
    flat_pocket_generator,
    fluting_generator,
    grid_generator,
    hole_grid_generator,
    svg_stamp_generator,
    wave_generator,
)
from generators.svg.params import SVGPathParams


@pytest.mark.parametrize(
    ("generate", "params", "width", "height"),
    [
        pytest.param(flat_pocket_generator, FlatPocketParams(depth_mm=6), 100, 100, id="pocket"),
        pytest.param(
            hole_grid_generator, HoleGridParams(spacing_mm=30, diameter_mm=8, depth_mm=10), 150, 150, id="holes"
        ),
        pytest.param(wave_generator, WaveParams(amplitude_mm=10, wavelength_mm=30, depth_mm=3), 200, 100, id="wave"),
        pytest.param(
            grid_generator,
            GridParams(spacing_x_mm=25, spacing_y_mm=25, line_width_mm=3, depth_mm=2),
            100,
            100,
            id="grid",
        ),
        pytest.param(bead_generator, BeadParams(width_mm=6, depth_mm=3, offset_mm=10), 100, 100, id="bead"),
        pytest.param(fluting_generator, FlutingParams(spacing_mm=20, depth_mm=3, ramp_mm=10), 200, 100, id="fluting"),
        pytest.param(
            svg_stamp_generator,
            SVGPathParams(svg_path="M0,0 C50,50 50,50 100,0 L100,100 L0,100 Z", depth_mm=2.5, tolerance=0.5),
            100,
            100,
            id="svg",
        ),
    ],
)
def test_repeatable_items_and_unchanged_inputs(generate, params, width, height):
    domain = Domain.from_rectangle(width, height, center=(width / 2, height / 2))
    original = deepcopy(domain.to_dict())
    original_params = deepcopy(params)
    first = deepcopy(generate(domain, params))
    assert first
    assert all(item.geometry and item.placement and item.feature for item in first)
    assert domain.to_dict() == original
    assert params == original_params
    assert generate(domain, params) == first
    assert domain.to_dict() == original
    assert params == original_params
