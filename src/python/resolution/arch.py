"""Resolve a centered Arch once, before domain dispatch and part placement."""

import math

from domains import Domain, Point2D
from layout_ast.compositional import Arch, ArchShape, ResolvedRegion

_CHORD_TOLERANCE_MM = 0.01
# Frame subtraction and percentage scaling can round equal dimensions apart.
_FIT_REL_TOL = 1e-12


def _cathedral(a: float, h: float, segments: int) -> list[Point2D]:
    return [(a * i / segments, h * (1 + math.cos(math.pi * i / segments)) / 2) for i in range(1, segments)]


def _eyebrow(a: float, h: float, segments: int) -> list[Point2D]:
    if h > a and not math.isclose(h, a, rel_tol=_FIT_REL_TOL):
        raise ValueError(f"Arch: eyebrow rise must not exceed half-span {a}mm, got {h}mm")
    if segments == 1:
        return []
    # Equal angle steps also work at the semicircle limit. Measure the drop
    # from the peak with a half-angle to avoid subtracting two large radii.
    angle = 2 * math.atan2(h, a)
    radius = a / math.sin(angle)
    points = []
    for i in range(1, segments):
        theta = angle * i / segments
        points.append((radius * math.sin(theta), h - 2 * radius * math.sin(theta / 2) ** 2))
    return points


_CURVES = {ArchShape.CATHEDRAL: _cathedral, ArchShape.EYEBROW: _eyebrow}


def resolve_arch_domain(node: Arch, region: ResolvedRegion) -> Domain:
    width = region.width if node.width_mm is None else node.width_mm
    height = region.height if node.height_mm is None else node.height_mm
    curve = node.curve
    if curve is None:
        assert node.radius_mm is not None
        return Domain.from_arch(width, height, node.radius_mm, center=region.center)

    if not (math.isfinite(width) and width > 0 and math.isfinite(height) and height > 0):
        raise ValueError(f"Arch: expected a finite positive opening, got {width} x {height}mm")
    rise = curve.rise_mm
    if rise >= height or math.isclose(rise, height, rel_tol=_FIT_REL_TOL):
        raise ValueError(f"Arch: rise must be less than opening height {height}mm, got {rise}mm")
    half_width = width / 2
    half_span = half_width * (curve.span_percent / 100)
    # Over one half of either curve, parameterized on [0, 1], the second
    # derivative has norm <= rise * pi² / 2. Linear interpolation error is
    # bounded by that norm divided by 8 * segments².
    segments = math.ceil(math.pi / 4 * math.sqrt(rise / _CHORD_TOLERANCE_MM))
    right = _CURVES[curve.shape](half_span, rise, segments)
    right.append((half_span, 0.0))
    if half_span < half_width:
        right.append((half_width, 0.0))

    cx, cy = region.center
    bottom, top = cy - height / 2, cy + height / 2
    shoulder = top - rise
    points = [(cx - half_width, bottom), (cx + half_width, bottom)]
    points.extend((cx + x, shoulder + y) for x, y in reversed(right))
    points.append((cx, top))
    points.extend((cx - x, shoulder + y) for x, y in right)
    return Domain.from_polygon(points, local_origin=region.center)
