from __future__ import annotations

import math
from dataclasses import replace
from itertools import pairwise
from unittest.mock import patch

import pytest
from shapely.geometry import LineString
from shapely.geometry import Point as ShapelyPoint

from domains import Domain
from generators.core import GeneratorSkipError
from generators.curves import (
    PointBudgetError,
    harmonograph_curve_generator,
    lissajous_curve_generator,
    rose_curve_generator,
    sample_parametric,
    spirograph_curve_generator,
    superformula_curve_generator,
)
from generators.params.area import (
    HarmonographCurveParams,
    HarmonographPendulumParams,
    LissajousCurveParams,
    RoseCurveParams,
    SpirographCurveParams,
    SpirographLayerParams,
    SuperformulaCurveParams,
)
from generators.placement import Similarity, repeat_transforms
from layout_ast.layout import Item


def _absolute_points(item: Item) -> list[tuple[float, float]]:
    assert item.placement is not None
    assert item.geometry is not None
    cx, cy = item.placement.center_xy_mm
    return [(cx + x, cy + y) for x, y in item.geometry.data["points"]]


def _piece_length(points: list[tuple[float, float]]) -> float:
    return sum(math.dist(points[i], points[i + 1]) for i in range(len(points) - 1))


def _cyclic_radius_maxima_indices(points: list[tuple[float, float]], center: tuple[float, float]) -> list[int]:
    ring = points[:-1] if math.dist(points[0], points[-1]) < 1e-9 else points
    radii = [math.dist(p, center) for p in ring]
    n = len(radii)
    return [i for i in range(n) if radii[i] > radii[i - 1] and radii[i] >= radii[(i + 1) % n]]


def _cyclic_radius_maxima(points: list[tuple[float, float]], center: tuple[float, float]) -> int:
    return len(_cyclic_radius_maxima_indices(points, center))


def _axis_maxima(points: list[tuple[float, float]], axis: int) -> int:
    ring = points[:-1] if math.dist(points[0], points[-1]) < 1e-9 else points
    values = [p[axis] for p in ring]
    n = len(values)
    return sum(1 for i in range(n) if values[i] > values[i - 1] and values[i] >= values[(i + 1) % n])


def _cyclic_radius_minima(points: list[tuple[float, float]], center: tuple[float, float]) -> int:
    ring = points[:-1] if math.dist(points[0], points[-1]) < 1e-9 else points
    radii = [math.dist(p, center) for p in ring]
    n = len(radii)
    return sum(1 for i in range(n) if radii[i] < radii[i - 1] and radii[i] <= radii[(i + 1) % n])


class TestSampleParametric:
    def test_straight_line_uses_only_seed_points(self):
        points = sample_parametric(lambda t: (t, 0.0), 0.0, 10.0, tolerance_mm=0.01, initial_segments=5)
        assert len(points) == 6
        assert points[0] == (0.0, 0.0)
        assert points[-1] == (10.0, 0.0)

    def test_circle_refines_to_tolerance(self):
        points = sample_parametric(
            lambda t: (math.cos(t), math.sin(t)),
            0.0,
            2 * math.pi,
            tolerance_mm=0.01,
            initial_segments=8,
        )
        assert len(points) > 9
        for a, b in pairwise(points):
            mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
            assert 1.0 - math.hypot(*mid) <= 0.01 + 1e-9

    def test_coarse_seed_still_refines_lobes(self):
        def bump(t: float) -> tuple[float, float]:
            return (t, math.exp(-((t - 0.5) ** 2) / 0.002))

        points = sample_parametric(bump, 0.0, 1.0, tolerance_mm=0.01, initial_segments=1)
        assert any(abs(x - 0.5) < 0.02 and y > 0.98 for x, y in points)

    def test_point_budget_raises(self):
        with pytest.raises(PointBudgetError, match="point budget"):
            sample_parametric(
                lambda t: (math.cos(t), math.sin(t)),
                0.0,
                2 * math.pi,
                tolerance_mm=1e-9,
                initial_segments=8,
                max_points=100,
            )

    @pytest.mark.parametrize(
        "kwargs",
        [
            pytest.param({"tolerance_mm": 0.0, "initial_segments": 4}, id="zero_tolerance"),
            pytest.param({"tolerance_mm": 0.1, "initial_segments": 0}, id="zero_segments"),
        ],
    )
    def test_invalid_arguments_raise(self, kwargs):
        with pytest.raises(ValueError):
            sample_parametric(lambda t: (t, 0.0), 0.0, 1.0, **kwargs)

    def test_reversed_range_raises(self):
        with pytest.raises(ValueError, match="t_end"):
            sample_parametric(lambda t: (t, 0.0), 1.0, 1.0, tolerance_mm=0.1, initial_segments=4)


class TestRoseCurveParams:
    def test_rejects_lobes_below_one(self):
        with pytest.raises(ValueError, match="lobes"):
            RoseCurveParams(lobes=0, depth_mm=0.3)

    def test_rejects_nonpositive_tolerance(self):
        with pytest.raises(ValueError, match="tolerance_mm"):
            RoseCurveParams(lobes=3, depth_mm=0.3, tolerance_mm=0.0)


class TestRoseCurveGenerator:
    def _square(self) -> Domain:
        return Domain.from_rectangle(200, 200, center=(100, 100))

    def test_closes_on_itself(self):
        items = rose_curve_generator(self._square(), RoseCurveParams(lobes=5, depth_mm=0.3))
        assert len(items) == 1
        points = _absolute_points(items[0])
        assert points[0] == points[-1]
        assert items[0].geometry is not None
        assert items[0].geometry.data["is_open"] is False
        assert all(math.dist(a, b) > 0 for a, b in pairwise(points))

    def test_odd_lobes_petal_count(self):
        items = rose_curve_generator(self._square(), RoseCurveParams(lobes=5, depth_mm=0.3))
        assert _cyclic_radius_maxima(_absolute_points(items[0]), (100, 100)) == 5

    def test_even_lobes_petal_count(self):
        items = rose_curve_generator(self._square(), RoseCurveParams(lobes=4, depth_mm=0.3))
        assert _cyclic_radius_maxima(_absolute_points(items[0]), (100, 100)) == 8

    def test_default_size_is_90_percent(self):
        domain = Domain.from_rectangle(200, 100, center=(100, 50))
        items = rose_curve_generator(domain, RoseCurveParams(lobes=3, depth_mm=0.3))
        max_radius = max(math.dist(p, (100, 50)) for p in _absolute_points(items[0]))
        assert max_radius == pytest.approx(45.0, abs=0.05)

    def test_rotation_moves_first_petal(self):
        base = rose_curve_generator(self._square(), RoseCurveParams(lobes=3, depth_mm=0.3))
        rotated = rose_curve_generator(self._square(), RoseCurveParams(lobes=3, depth_mm=0.3, rotation_deg=30.0))

        def first_petal_angle(items: list[Item]) -> float:
            start = _absolute_points(items[0])[0]
            assert math.dist(start, (100, 100)) == pytest.approx(90.0)
            return math.degrees(math.atan2(start[1] - 100, start[0] - 100))

        assert first_petal_angle(rotated) - first_petal_angle(base) == pytest.approx(30.0, abs=0.5)

    def test_clips_to_circle_domain(self):
        domain = Domain.from_circle(200, center=(100, 100))
        items = rose_curve_generator(domain, RoseCurveParams(lobes=3, depth_mm=0.3, size_mm=240.0))
        assert len(items) > 1
        inflated = domain.polygon.buffer(1e-6)
        for item in items:
            assert item.geometry is not None
            assert item.geometry.data["is_open"] is True
            for x, y in _absolute_points(item):
                assert inflated.contains(ShapelyPoint(x, y))

    def test_clipped_closed_curve_joins_at_start_point(self):
        domain = Domain.from_rectangle(300, 120, center=(150, 60))
        items = rose_curve_generator(domain, RoseCurveParams(lobes=3, depth_mm=0.3, size_mm=240.0))
        assert len(items) > 1
        start = (150 + 120, 60)
        for item in items:
            points = _absolute_points(item)
            assert math.dist(points[-1], start) > 1e-6

    def test_min_length_drops_short_pieces(self):
        domain = Domain.from_circle(200, center=(100, 100))
        items = rose_curve_generator(domain, RoseCurveParams(lobes=3, depth_mm=0.3, size_mm=240.0, min_length_mm=50.0))
        assert items
        for item in items:
            assert _piece_length(_absolute_points(item)) >= 50.0

    def test_deterministic(self):
        params = RoseCurveParams(lobes=7, depth_mm=0.3, rotation_deg=10.0)
        first = rose_curve_generator(self._square(), params)
        second = rose_curve_generator(self._square(), params)
        assert [i.geometry.data for i in first if i.geometry] == [i.geometry.data for i in second if i.geometry]

    def test_point_budget_names_lobes(self):
        with pytest.raises(ValueError, match=r"625 lobes .*lower lobes or raise tolerance"):
            rose_curve_generator(self._square(), RoseCurveParams(lobes=625, depth_mm=0.3))


def _layer(points: int, step: int, *pens: float, **overrides) -> SpirographLayerParams:
    return SpirographLayerParams(points=points, step=step, pens=pens, **overrides)


class TestCurveRepeat:
    def test_rotation_matches_child_rotation_in_parent_frame(self):
        domain = Domain.from_rectangle(200, 100, center=(110, 55))
        params = RoseCurveParams(lobes=5, depth_mm=0.3, rotation_deg=7)
        copies = rose_curve_generator(domain, params, transforms=repeat_transforms(2, Similarity(45)))
        (rotated,) = rose_curve_generator(domain, replace(params, rotation_deg=52))
        assert len(copies) == 2
        for actual, expected in zip(_absolute_points(copies[1]), _absolute_points(rotated), strict=True):
            assert actual == pytest.approx(expected)
        for copy in copies:
            assert max(math.dist(point, (110, 55)) for point in _absolute_points(copy)) <= 45.001

    def test_clips_after_rotation(self):
        domain = Domain.from_rectangle(200, 100, center=(100, 50))
        params = LissajousCurveParams(frequency_x=3, frequency_y=2, depth_mm=0.3, width_mm=160, height_mm=50)
        first = lissajous_curve_generator(domain, params)
        rotated = lissajous_curve_generator(domain, replace(params, rotation_deg=90))
        repeated = lissajous_curve_generator(domain, params, transforms=repeat_transforms(2, Similarity(90)))
        assert len(repeated) == len(first) + len(rotated)
        for actual, expected in zip(repeated, [*first, *rotated], strict=True):
            for point, target in zip(_absolute_points(actual), _absolute_points(expected), strict=True):
                assert point == pytest.approx(target)
        y_values = [y for item in repeated[len(first) :] for _, y in _absolute_points(item)]
        assert min(y_values) == pytest.approx(0)
        assert max(y_values) == pytest.approx(100)
        assert len({item.shape_id for item in repeated}) == len(repeated)

    def test_point_budget_names_generator(self):
        domain = Domain.from_rectangle(200, 100)
        params = RoseCurveParams(lobes=5, depth_mm=0.3)
        transforms = repeat_transforms(3000, Similarity(offset=(1, 0)))
        with pytest.raises(ValueError, match=r"RoseCurveGenerator: 3000 copies.*lower count or raise tolerance"):
            rose_curve_generator(domain, params, shape_id_prefix="rose_3", transforms=transforms)

    def test_spirograph_numbers_strands_and_enforces_retained_length(self):
        domain = Domain.from_circle(180, center=(100, 100))
        params = SpirographCurveParams(layers=(_layer(5, 2, 0.8, 0.9),), depth_mm=0.3, size_mm=70)
        transforms = repeat_transforms(3, Similarity(10))
        copies = spirograph_curve_generator(domain, params, transforms=transforms)
        assert len(copies) == len({item.shape_id for item in copies}) == 6
        first = spirograph_curve_generator(domain, params)
        limit = replace(params, max_cut_length_mm=1.5 * sum(_piece_length(_absolute_points(item)) for item in first))
        assert spirograph_curve_generator(domain, limit) == first
        with pytest.raises(ValueError, match="lower the copy or strand count"):
            spirograph_curve_generator(domain, limit, transforms=transforms)

    def test_spirograph_keeps_equal_paths_at_different_depths(self):
        domain = Domain.from_circle(280, center=(160, 160))
        params = SpirographCurveParams(
            layers=(_layer(20, 7, 0.7), _layer(20, 7, 0.7, depth_mm=0.4)),
            depth_mm=0.3,
            size_mm=108,
            max_cut_length_mm=25_000,
        )
        copies = spirograph_curve_generator(domain, params, transforms=repeat_transforms(24, Similarity(15)))
        assert len(copies) == 12
        assert [item.feature.depth_mm for item in copies if item.feature is not None] == [0.3] * 6 + [0.4] * 6


@pytest.mark.parametrize(
    ("generator", "params", "name"),
    [
        (rose_curve_generator, RoseCurveParams(lobes=3, depth_mm=0.3, size_mm=40), "Rose"),
        (
            lissajous_curve_generator,
            LissajousCurveParams(frequency_x=3, frequency_y=2, depth_mm=0.3, size_mm=40),
            "Lissajous",
        ),
        (
            spirograph_curve_generator,
            SpirographCurveParams(layers=(_layer(5, 2, 0.7),), depth_mm=0.3, size_mm=40),
            "Spirograph",
        ),
        (
            superformula_curve_generator,
            SuperformulaCurveParams(m=5, n1=1, n2=1, n3=1, depth_mm=0.3, size_mm=40),
            "Superformula",
        ),
        (
            harmonograph_curve_generator,
            HarmonographCurveParams(
                cycles=10,
                depth_mm=0.3,
                size_mm=40,
                pendulums=(
                    HarmonographPendulumParams(axis="x", amplitude_mm=20, frequency=2),
                    HarmonographPendulumParams(axis="y", amplitude_mm=20, frequency=3),
                ),
            ),
            "Harmonograph",
        ),
    ],
)
def test_curve_outside_domain_skips_or_empty(generator, params, name):
    domain = Domain(
        outer_boundary=((0.0, 0.0), (50.0, 0.0), (50.0, 50.0), (0.0, 50.0)),
        local_origin=(500.0, 500.0),
    )
    with pytest.raises(GeneratorSkipError, match=f"{name}CurveGenerator"):
        generator(domain, params)
    assert generator(domain, params, allow_empty=True) == []


class TestSpirographLayerParams:
    def test_inside_requires_step_below_points(self):
        with pytest.raises(ValueError, match=r"step \(7\) must be less than points \(5\)"):
            _layer(5, 7, 0.8)

    def test_outside_allows_step_above_points(self):
        _layer(3, 5, 0.8, mode="outside")

    def test_rejects_shared_factor(self):
        with pytest.raises(ValueError, match="points 3, step 2"):
            _layer(6, 4, 0.8)

    def test_rejects_negative_pen(self):
        with pytest.raises(ValueError, match="non-negative"):
            _layer(5, 2, 0.8, -0.1)

    def test_rejects_empty_pens(self):
        with pytest.raises(ValueError, match="pens must not be empty"):
            _layer(5, 2)

    def test_rotation_step_needs_two_pens(self):
        with pytest.raises(ValueError, match="rotation_step_deg"):
            _layer(5, 2, 0.8, rotation_step_deg=4.0)

    def test_rejects_duplicate_pens_without_rotation_step(self):
        with pytest.raises(ValueError, match="coincide"):
            _layer(5, 2, 0.8, 0.8)

    def test_allows_duplicate_pens_with_rotation_step(self):
        _layer(5, 2, 0.8, 0.8, rotation_step_deg=10.0)

    def test_rejects_bad_mode(self):
        with pytest.raises(ValueError, match="mode"):
            _layer(5, 2, 0.8, mode="around")

    def test_rejects_nonpositive_layer_depth(self):
        with pytest.raises(ValueError, match="depth_mm"):
            _layer(5, 2, 0.8, depth_mm=0.0)


class TestSpirographCurveParams:
    def test_rejects_empty_layers(self):
        with pytest.raises(ValueError, match="layers"):
            SpirographCurveParams(layers=(), depth_mm=0.3)

    def test_rejects_nonpositive_max_cut_length(self):
        with pytest.raises(ValueError, match="max_cut_length_mm"):
            SpirographCurveParams(layers=(_layer(5, 2, 0.8),), depth_mm=0.3, max_cut_length_mm=0.0)


class TestSpirographCurveGenerator:
    def _square(self) -> Domain:
        return Domain.from_rectangle(300, 300, center=(150, 150))

    def _small_circle(self) -> Domain:
        return Domain.from_circle(120, center=(150, 150))

    def _params(self, *layers: SpirographLayerParams, **overrides) -> SpirographCurveParams:
        return SpirographCurveParams(layers=layers, **{"depth_mm": 0.3, **overrides})

    def test_lobe_count_equals_points(self):
        items = spirograph_curve_generator(self._square(), self._params(_layer(20, 7, 0.7)))
        assert len(items) == 1
        assert items[0].geometry is not None
        assert items[0].geometry.data["is_open"] is False
        assert _cyclic_radius_maxima(_absolute_points(items[0]), (150, 150)) == 20

    def test_lobes_visited_every_step(self):
        items = spirograph_curve_generator(self._square(), self._params(_layer(7, 3, 0.8)))
        points = _absolute_points(items[0])
        first, second = _cyclic_radius_maxima_indices(points, (150, 150))[:2]

        def angle(index: int) -> float:
            x, y = points[index]
            return math.degrees(math.atan2(y - 150, x - 150))

        assert (angle(second) - angle(first)) % 360 == pytest.approx(3 * 360 / 7, abs=0.5)

    def test_closes_exactly(self):
        items = spirograph_curve_generator(self._square(), self._params(_layer(20, 7, 0.7), tolerance_mm=0.01))
        assert len(items) == 1
        points = _absolute_points(items[0])
        assert points[0] == points[-1]
        assert items[0].geometry is not None
        assert items[0].geometry.data["is_open"] is False

    def test_hypocycloid_cusps(self):
        items = spirograph_curve_generator(self._square(), self._params(_layer(3, 1, 1.0)))
        points = _absolute_points(items[0])
        assert _cyclic_radius_minima(points, (150, 150)) == 3
        assert min(math.dist(p, (150, 150)) for p in points) == pytest.approx(45.0, abs=0.1)

    def test_pen_zero_is_circle_cut_once(self):
        items = spirograph_curve_generator(self._square(), self._params(_layer(3, 2, 0.0), size_mm=100.0))
        assert len(items) == 1
        assert items[0].geometry is not None
        assert items[0].geometry.data["is_open"] is False
        points = _absolute_points(items[0])
        for p in points:
            assert math.dist(p, (150, 150)) == pytest.approx(50.0, abs=0.1)
        assert _piece_length(points) == pytest.approx(2 * math.pi * 50, abs=0.5)

    def test_default_size_uses_smaller_dimension(self):
        domain = Domain.from_rectangle(300, 200, center=(150, 100))
        items = spirograph_curve_generator(domain, self._params(_layer(5, 2, 0.8)))
        max_radius = max(math.dist(p, (150, 100)) for p in _absolute_points(items[0]))
        assert max_radius == pytest.approx(90.0, abs=0.1)

    def test_size_is_stack_outer_diameter(self):
        params = self._params(_layer(5, 2, 0.6), _layer(6, 1, 0.6, mode="outside"), size_mm=200.0)
        items = spirograph_curve_generator(self._square(), params)

        def max_radius(selected: list[Item]) -> float:
            return max(math.dist(p, (150, 150)) for item in selected for p in _absolute_points(item))

        assert len(items) == 2
        assert max_radius(items) == pytest.approx(100.0, abs=0.1)
        assert max_radius(items[:1]) == pytest.approx(100.0 * 0.84 / (7 / 6 + 0.1), abs=0.1)

    def test_rotation_step_rotates_each_strand(self):
        items = spirograph_curve_generator(self._square(), self._params(_layer(5, 2, 0.8, 0.8, rotation_step_deg=10.0)))
        assert len(items) == 2
        base = _absolute_points(items[0])
        turned = _absolute_points(items[1])
        assert len(base) == len(turned)
        for expected, actual in zip(base, turned, strict=True):
            rotated = _rotate_about(expected, (150, 150), math.radians(10.0))
            assert actual == pytest.approx(rotated, abs=1e-6)

    def test_rotation_sums_node_layer_and_step(self):
        base = _absolute_points(spirograph_curve_generator(self._square(), self._params(_layer(5, 2, 0.8)))[0])
        layer = _layer(5, 2, 0.8, 0.8, rotation_deg=5.0, rotation_step_deg=4.0)
        items = spirograph_curve_generator(self._square(), self._params(layer, rotation_deg=10.0))
        assert len(items) == 2
        for item, angle_deg in zip(items, (15.0, 19.0), strict=True):
            turned = _absolute_points(item)
            assert len(turned) == len(base)
            for expected, actual in zip(base, turned, strict=True):
                assert actual == pytest.approx(_rotate_about(expected, (150, 150), math.radians(angle_deg)), abs=1e-6)

    def test_layer_depth_overrides_node_depth(self):
        params = self._params(_layer(5, 2, 0.8), _layer(7, 3, 0.8, depth_mm=0.5))
        items = spirograph_curve_generator(self._square(), params)
        assert [item.feature.depth_mm for item in items if item.feature] == [0.3, 0.5]

    def test_shape_ids_run_across_strands(self):
        items = spirograph_curve_generator(
            self._small_circle(), self._params(_layer(5, 2, 1.0, 0.8, 0.6), size_mm=270.0)
        )
        assert len(items) > 3
        assert [item.shape_id for item in items] == [f"generated_spirograph_{i:03d}" for i in range(len(items))]

    def test_cut_length_cap_raises(self):
        with pytest.raises(ValueError, match="max_cut_length"):
            spirograph_curve_generator(self._square(), self._params(_layer(5, 2, 0.8), max_cut_length_mm=100.0))

    def test_cut_length_counts_clipped_length(self):
        layer = _layer(5, 2, 0.8)
        items = spirograph_curve_generator(self._small_circle(), self._params(layer, size_mm=270.0))
        clipped = sum(_piece_length(_absolute_points(item)) for item in items)

        spirograph_curve_generator(
            self._small_circle(), self._params(layer, size_mm=270.0, max_cut_length_mm=clipped + 1)
        )
        with pytest.raises(ValueError, match="max_cut_length"):
            spirograph_curve_generator(
                self._small_circle(), self._params(layer, size_mm=270.0, max_cut_length_mm=clipped - 1)
            )

    def test_clips_to_circle_domain(self):
        domain = self._small_circle()
        items = spirograph_curve_generator(domain, self._params(_layer(5, 2, 0.8), size_mm=270.0))
        assert len(items) > 1
        inflated = domain.polygon.buffer(1e-6)
        for item in items:
            for x, y in _absolute_points(item):
                assert inflated.contains(ShapelyPoint(x, y))

    def test_some_strands_outside_keep_landed(self):
        params = self._params(_layer(7, 1, 0.0), _layer(3, 1, 1.0), size_mm=270.0)
        items = spirograph_curve_generator(self._small_circle(), params)
        assert len(items) == 3
        landed_alone = spirograph_curve_generator(self._small_circle(), self._params(_layer(3, 1, 1.0), size_mm=270.0))
        assert items == landed_alone

    def test_every_strand_outside_raises_skip(self):
        params = self._params(_layer(7, 1, 0.0), size_mm=270.0)
        with pytest.raises(GeneratorSkipError, match=r"stack of outer diameter 270\.0mm"):
            spirograph_curve_generator(self._small_circle(), params)
        assert spirograph_curve_generator(self._small_circle(), params, allow_empty=True) == []

    def test_deterministic(self):
        params = self._params(_layer(5, 2, 1.2, 0.8, rotation_step_deg=4.0), _layer(6, 1, 0.6, mode="outside"))
        first = spirograph_curve_generator(self._square(), params)
        second = spirograph_curve_generator(self._square(), params)
        assert [i.geometry.data for i in first if i.geometry] == [i.geometry.data for i in second if i.geometry]

    def test_point_budget_names_layer(self):
        with pytest.raises(ValueError, match="points 401 and step 200 in layer 0") as excinfo:
            spirograph_curve_generator(self._square(), self._params(_layer(401, 200, 0.8)))
        assert "tolerance" in str(excinfo.value)

    def test_starting_segments_over_budget(self):
        with pytest.raises(ValueError, match="points 625 and step 1 in layer 0") as excinfo:
            spirograph_curve_generator(self._square(), self._params(_layer(625, 1, 0.3)))
        assert "starting segments" in str(excinfo.value)
        assert "tolerance" not in str(excinfo.value)


class TestLissajousCurveParams:
    def test_rejects_zero_frequency(self):
        with pytest.raises(ValueError, match="frequency_x"):
            LissajousCurveParams(frequency_x=0, frequency_y=2, depth_mm=0.3)

    def test_rejects_nonpositive_width(self):
        with pytest.raises(ValueError, match="width_mm"):
            LissajousCurveParams(frequency_x=3, frequency_y=2, depth_mm=0.3, width_mm=0.0)


class TestLissajousCurveGenerator:
    def _square(self) -> Domain:
        return Domain.from_rectangle(200, 200, center=(100, 100))

    def _params(self, **overrides) -> LissajousCurveParams:
        base = {"frequency_x": 3, "frequency_y": 2, "depth_mm": 0.3}
        return LissajousCurveParams(**{**base, **overrides})

    def _extents(self, items: list[Item], center: tuple[float, float]) -> tuple[float, float]:
        points = _absolute_points(items[0])
        return (
            max(abs(x - center[0]) for x, _ in points),
            max(abs(y - center[1]) for _, y in points),
        )

    def test_closes_on_itself(self):
        items = lissajous_curve_generator(self._square(), self._params())
        assert len(items) == 1
        points = _absolute_points(items[0])
        assert points[0] == points[-1]
        assert items[0].geometry is not None
        assert items[0].geometry.data["is_open"] is False

    def test_axis_maxima_match_frequencies(self):
        items = lissajous_curve_generator(self._square(), self._params())
        points = _absolute_points(items[0])
        assert _axis_maxima(points, 0) == 3
        assert _axis_maxima(points, 1) == 2

    def test_common_factor_is_reduced(self):
        reduced = lissajous_curve_generator(self._square(), self._params(frequency_x=3, frequency_y=2))
        unreduced = lissajous_curve_generator(self._square(), self._params(frequency_x=6, frequency_y=4))
        assert [i.geometry.data for i in reduced if i.geometry] == [i.geometry.data for i in unreduced if i.geometry]

    def test_equal_frequencies_quarter_phase_is_ellipse(self):
        items = lissajous_curve_generator(
            self._square(), self._params(frequency_x=1, frequency_y=1, width_mm=160.0, height_mm=100.0)
        )
        assert self._extents(items, (100, 100)) == pytest.approx((80.0, 50.0), abs=0.1)

    def test_equal_frequencies_zero_phase_is_line(self):
        items = lissajous_curve_generator(
            self._square(),
            self._params(frequency_x=1, frequency_y=1, phase_deg=0.0, width_mm=160.0, height_mm=100.0),
        )
        for x, y in _absolute_points(items[0]):
            assert abs((y - 100) / 50 - (x - 100) / 80) < 1e-3

    def test_box_defaults_to_90_percent(self):
        domain = Domain.from_rectangle(200, 100, center=(100, 50))
        items = lissajous_curve_generator(domain, self._params())
        assert self._extents(items, (100, 50)) == pytest.approx((90.0, 45.0), abs=0.1)

    def test_size_fills_missing_dimensions(self):
        items = lissajous_curve_generator(self._square(), self._params(size_mm=120.0, width_mm=160.0))
        assert self._extents(items, (100, 100)) == pytest.approx((80.0, 60.0), abs=0.1)

    def test_rotation_rotates_box(self):
        items = lissajous_curve_generator(
            self._square(),
            self._params(frequency_x=1, frequency_y=1, width_mm=160.0, height_mm=100.0, rotation_deg=90.0),
        )
        assert self._extents(items, (100, 100)) == pytest.approx((50.0, 80.0), abs=0.1)

    def test_clips_to_circle_domain(self):
        domain = Domain.from_circle(100, center=(100, 100))
        items = lissajous_curve_generator(domain, self._params(size_mm=140.0))
        assert len(items) > 1
        inflated = domain.polygon.buffer(1e-6)
        for item in items:
            for x, y in _absolute_points(item):
                assert inflated.contains(ShapelyPoint(x, y))

    def test_deterministic(self):
        params = self._params(frequency_x=5, frequency_y=4, phase_deg=45.0)
        first = lissajous_curve_generator(self._square(), params)
        second = lissajous_curve_generator(self._square(), params)
        assert [i.geometry.data for i in first if i.geometry] == [i.geometry.data for i in second if i.geometry]


def _polar_angle_sum(points: list[tuple[float, float]], center: tuple[float, float]) -> float:
    angles = [math.atan2(y - center[1], x - center[0]) for x, y in points]
    return sum(math.remainder(b - a, 2 * math.pi) for a, b in pairwise(angles))


def _rotate_about(point: tuple[float, float], center: tuple[float, float], angle: float) -> tuple[float, float]:
    dx = point[0] - center[0]
    dy = point[1] - center[1]
    return (
        center[0] + dx * math.cos(angle) - dy * math.sin(angle),
        center[1] + dx * math.sin(angle) + dy * math.cos(angle),
    )


class TestSuperformulaCurveParams:
    def test_rejects_m_below_one(self):
        with pytest.raises(ValueError, match="m must be"):
            SuperformulaCurveParams(m=0, n1=1, n2=1, n3=1, depth_mm=0.3)

    @pytest.mark.parametrize("name", ["n1", "n2", "n3"])
    def test_rejects_nonpositive_exponents(self, name):
        values = {"n1": 1.0, "n2": 1.0, "n3": 1.0, name: 0.0}
        with pytest.raises(ValueError, match=name):
            SuperformulaCurveParams(m=4, depth_mm=0.3, **values)

    @pytest.mark.parametrize("name", ["a", "b"])
    def test_rejects_nonpositive_a_b(self, name):
        with pytest.raises(ValueError, match=f"{name} must be positive"):
            SuperformulaCurveParams(m=4, n1=1, n2=1, n3=1, depth_mm=0.3, **{name: -1.0})


class TestSuperformulaCurveGenerator:
    CENTER = (150.0, 150.0)

    def _square(self) -> Domain:
        return Domain.from_rectangle(300, 300, center=self.CENTER)

    def _points(self, **params) -> list[tuple[float, float]]:
        items = superformula_curve_generator(self._square(), SuperformulaCurveParams(depth_mm=0.3, **params))
        assert len(items) == 1
        return _absolute_points(items[0])

    def test_n_equal_two_is_circle(self):
        for p in self._points(m=5, n1=2, n2=2, n3=2, size_mm=150.0):
            assert math.dist(p, self.CENTER) == pytest.approx(75.0, abs=0.05)

    def test_m4_unit_exponents_is_diamond(self):
        for x, y in self._points(m=4, n1=1, n2=1, n3=1, size_mm=150.0):
            assert abs(x - self.CENTER[0]) + abs(y - self.CENTER[1]) == pytest.approx(75.0, abs=0.05)

    def test_symmetric_closes_after_one_turn(self):
        items = superformula_curve_generator(
            self._square(), SuperformulaCurveParams(m=5, n1=2, n2=7, n3=7, depth_mm=0.3, size_mm=150.0)
        )
        assert len(items) == 1
        assert items[0].geometry is not None
        assert items[0].geometry.data["is_open"] is False
        points = _absolute_points(items[0])
        assert points[0] == points[-1]
        assert _polar_angle_sum(points, self.CENTER) == pytest.approx(2 * math.pi)

    def test_odd_m_asymmetric_traces_two_turns(self):
        items = superformula_curve_generator(
            self._square(), SuperformulaCurveParams(m=3, n1=1, n2=2, n3=5, b=1.5, depth_mm=0.3, size_mm=150.0)
        )
        assert len(items) == 1
        assert items[0].geometry is not None
        assert items[0].geometry.data["is_open"] is False
        points = _absolute_points(items[0])
        assert points[0] == points[-1]
        assert _polar_angle_sum(points, self.CENTER) == pytest.approx(4 * math.pi)

    def test_odd_m_asymmetric_default_ab_has_m_fold_symmetry(self):
        points = self._points(m=3, n1=1, n2=2, n3=5, size_mm=150.0)
        line = LineString(points)
        for p in points:
            rotated = _rotate_about(p, self.CENTER, 2 * math.pi / 3)
            assert line.distance(ShapelyPoint(rotated)) <= 0.05

    def test_extreme_exponents_stay_finite(self):
        points = self._points(m=4, n1=0.01, n2=100, n3=100, size_mm=150.0)
        max_radius = max(math.dist(p, self.CENTER) for p in points)
        assert max_radius == pytest.approx(75.0, rel=0.005)

    def test_size_sets_max_radius(self):
        points = self._points(m=6, n1=0.3, n2=0.3, n3=0.3, size_mm=200.0)
        max_radius = max(math.dist(p, self.CENTER) for p in points)
        assert max_radius == pytest.approx(100.0, rel=0.005)

    def test_size_holds_for_off_grid_peak(self):
        points = self._points(m=4, n1=0.02, n2=2, n3=100, size_mm=150.0)
        max_radius = max(math.dist(p, self.CENTER) for p in points)
        assert max_radius == pytest.approx(75.0, abs=0.05)

    def test_point_budget_names_m(self):
        params = SuperformulaCurveParams(m=313, n1=1, n2=2, n3=5, b=1.5, depth_mm=0.3, size_mm=150.0)
        with pytest.raises(ValueError, match=r"313 lobes .* lower m or raise tolerance"):
            superformula_curve_generator(self._square(), params)

    def test_default_size_is_90_percent(self):
        domain = Domain.from_rectangle(200, 100, center=(100, 50))
        items = superformula_curve_generator(domain, SuperformulaCurveParams(m=5, n1=2, n2=7, n3=7, depth_mm=0.3))
        max_radius = max(math.dist(p, (100, 50)) for p in _absolute_points(items[0]))
        assert max_radius == pytest.approx(45.0, rel=0.005)

    def test_clips_to_circle_domain(self):
        domain = Domain.from_circle(200, center=(100, 100))
        items = superformula_curve_generator(
            domain, SuperformulaCurveParams(m=4, n1=1, n2=1, n3=1, depth_mm=0.3, size_mm=260.0)
        )
        assert len(items) > 1
        inflated = domain.polygon.buffer(1e-6)
        for item in items:
            for x, y in _absolute_points(item):
                assert inflated.contains(ShapelyPoint(x, y))

    def test_deterministic(self):
        params = SuperformulaCurveParams(m=7, n1=0.5, n2=1.5, n3=3.0, a=1.2, depth_mm=0.3, rotation_deg=10.0)
        first = superformula_curve_generator(self._square(), params)
        second = superformula_curve_generator(self._square(), params)
        assert [i.geometry.data for i in first if i.geometry] == [i.geometry.data for i in second if i.geometry]


def _pendulum(axis: str, amplitude_mm: float, frequency: float, **overrides) -> HarmonographPendulumParams:
    return HarmonographPendulumParams(axis=axis, amplitude_mm=amplitude_mm, frequency=frequency, **overrides)  # type: ignore[arg-type]


class TestHarmonographCurveParams:
    def test_requires_pendulum_on_each_axis(self):
        with pytest.raises(ValueError, match="axis 'y'"):
            HarmonographCurveParams(cycles=10, pendulums=(_pendulum("x", 50, 2), _pendulum("x", 30, 3)), depth_mm=0.3)

    def test_rejects_nonpositive_cycles(self):
        with pytest.raises(ValueError, match="cycles"):
            HarmonographCurveParams(cycles=0, pendulums=(_pendulum("x", 50, 2), _pendulum("y", 50, 3)), depth_mm=0.3)

    def test_rejects_negative_damping(self):
        with pytest.raises(ValueError, match="damping"):
            _pendulum("x", 50, 2, damping=-0.01)

    def test_rejects_bad_axis(self):
        with pytest.raises(ValueError, match="axis"):
            _pendulum("z", 50, 2)


class TestHarmonographCurveGenerator:
    CENTER = (150.0, 150.0)

    def _square(self) -> Domain:
        return Domain.from_rectangle(300, 300, center=self.CENTER)

    def _params(self, cycles: float, *pendulums: HarmonographPendulumParams, **overrides) -> HarmonographCurveParams:
        return HarmonographCurveParams(cycles=cycles, pendulums=pendulums, depth_mm=0.3, **overrides)

    def test_undamped_integer_frequencies_close(self):
        items = harmonograph_curve_generator(
            self._square(), self._params(1, _pendulum("x", 60, 3, phase_deg=90), _pendulum("y", 40, 2))
        )
        assert len(items) == 1
        assert items[0].geometry is not None
        assert items[0].geometry.data["is_open"] is False
        points = _absolute_points(items[0])
        assert points[0] == points[-1]
        xs = [x - self.CENTER[0] for x, _ in points]
        ys = [y - self.CENTER[1] for _, y in points]
        assert (max(xs), min(xs), max(ys), min(ys)) == pytest.approx((60.0, -60.0, 40.0, -40.0), abs=0.05)

    def test_damping_shrinks_envelope(self):
        items = harmonograph_curve_generator(
            self._square(),
            self._params(20, _pendulum("x", 60, 1, damping=0.05), _pendulum("y", 60, 1.5, damping=0.05)),
        )
        xs = [x - self.CENTER[0] for x, _ in _absolute_points(items[0])]
        crossings = 0
        previous = 0.0
        last_cycle: list[float] = []
        for x in xs:
            if previous and x and (x > 0) != (previous > 0):
                crossings += 1
            if x:
                previous = x
            if crossings >= 38:
                last_cycle.append(abs(x))
        assert max(last_cycle) == pytest.approx(60 * math.exp(-0.05 * 19), rel=0.05)

    def test_damped_is_open(self):
        items = harmonograph_curve_generator(
            self._square(),
            self._params(10, _pendulum("x", 60, 2, phase_deg=90, damping=0.02), _pendulum("y", 60, 3, damping=0.02)),
        )
        assert len(items) == 1
        assert items[0].geometry is not None
        assert items[0].geometry.data["is_open"] is True
        points = _absolute_points(items[0])
        assert math.dist(points[0], points[-1]) > 1.0

    def test_size_scales_bounding_box(self):
        items = harmonograph_curve_generator(
            self._square(),
            self._params(
                40,
                _pendulum("x", 60, 2, phase_deg=90, damping=0.02),
                _pendulum("y", 40, 3, damping=0.02),
                size_mm=100.0,
            ),
        )
        points = _absolute_points(items[0])
        width = max(x for x, _ in points) - min(x for x, _ in points)
        height = max(y for _, y in points) - min(y for _, y in points)
        assert max(width, height) == pytest.approx(100.0, abs=0.05)

    def test_point_budget_names_cycles(self):
        params = self._params(200, _pendulum("x", 60, 2, phase_deg=90), _pendulum("y", 60, 3))
        with pytest.raises(ValueError, match="cycles") as excinfo:
            harmonograph_curve_generator(self._square(), params)
        assert "tolerance" in str(excinfo.value)

    def test_unreachable_budget_fails_before_size_presample(self):
        params = self._params(1_000_000, _pendulum("x", 60, 2, phase_deg=90), _pendulum("y", 60, 3), size_mm=160.0)
        with (
            patch("generators.curves.harmonograph._displacement", side_effect=AssertionError("pre-sample ran")),
            pytest.raises(ValueError, match=r"1000000 cycles .* lower cycles or raise tolerance"),
        ):
            harmonograph_curve_generator(self._square(), params)

    def test_deterministic(self):
        params = self._params(
            30,
            _pendulum("x", 60, 2, phase_deg=90, damping=0.02),
            _pendulum("x", 25, 3.01, damping=0.01),
            _pendulum("y", 60, 3, phase_deg=45, damping=0.02),
            rotation_deg=20.0,
        )
        first = harmonograph_curve_generator(self._square(), params)
        second = harmonograph_curve_generator(self._square(), params)
        assert [i.geometry.data for i in first if i.geometry] == [i.geometry.data for i in second if i.geometry]
