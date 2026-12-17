"""Large patterns must cover the stock without losing or duplicating passes."""

from collections import Counter

import pytest

from domains import Domain
from generators import GridParams, WaveParams, grid_generator, wave_generator


def test_dense_grid_has_each_full_span_once():
    domain = Domain.from_rectangle(500, 500, center=(250, 250))
    params = GridParams(spacing_x_mm=5, spacing_y_mm=5, line_width_mm=2, depth_mm=2)
    spans: Counter[tuple[tuple[float, float], ...]] = Counter()
    for item in grid_generator(domain, params):
        assert item.placement and item.geometry
        cx, cy = item.placement.center_xy_mm
        points = [item.geometry.data[key] for key in ("start", "end")]
        spans[tuple(sorted((x + cx, y + cy) for x, y in points))] += 1
    expected = Counter(((x, 0), (x, 500)) for x in range(0, 501, 5))
    expected.update(((0, y), (500, y)) for y in range(0, 501, 5))
    assert spans == expected


def test_fine_waves_keep_interior_rows_and_clip_edges():
    domain = Domain.from_rectangle(500, 300, center=(250, 150))
    params = WaveParams(amplitude_mm=5, wavelength_mm=10, depth_mm=2, spacing_mm=2)
    rows = []
    for item in wave_generator(domain, params):
        assert item.placement and item.geometry
        cx, cy = item.placement.center_xy_mm
        points = item.geometry.data["points"]
        assert all(-1e-8 <= cx + x <= 500 + 1e-8 and -1e-8 <= cy + y <= 300 + 1e-8 for x, y in points)
        if points[-1][0] - points[0][0] > 499:
            rows.append(cy)
            assert max(y for _, y in points) == pytest.approx(5)
            assert min(y for _, y in points) == pytest.approx(-5)
    # The first center is 5 mm below the stock. Fully contained rows start at +5.
    assert sorted(rows) == pytest.approx(list(range(5, 296, 2)))
