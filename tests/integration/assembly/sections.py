from __future__ import annotations

from dataclasses import dataclass

from shapely.affinity import translate
from shapely.geometry import LineString, Polygon, box
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from assembly.notches import build_notched_polygon
from assembly.panel import PanelSpec


@dataclass(frozen=True)
class _Placement:
    kind: str
    origin: tuple[float, float, float]
    reverse: bool = False
    normal: int = 1


def _line_intervals(geometry):
    parts = list(geometry.geoms) if hasattr(geometry, "geoms") else [geometry]
    return [p for p in parts if p.geom_type == "LineString" and p.length > 0]


@dataclass(frozen=True)
class _SectionPanel:
    panel: PanelSpec
    placement: _Placement
    region: BaseGeometry
    cuts: tuple[tuple[BaseGeometry, float], ...]

    @classmethod
    def from_spec(cls, panel: PanelSpec, placement: _Placement) -> _SectionPanel:
        points = build_notched_polygon(panel.width_mm, panel.height_mm, (0, 0), panel.notches)
        region = translate(Polygon(points), xoff=panel.width_mm / 2, yoff=panel.height_mm / 2)
        assert region.is_valid
        cuts = []
        for dado in panel.dados:
            start, end = dado.span_for_panel(panel.width_mm, panel.height_mm)
            if dado.orientation == "vertical":
                u = (
                    panel.width_mm - dado.position_from_edge_mm - dado.width_mm
                    if dado.edge == "right"
                    else dado.position_from_edge_mm
                )
                rect = box(u, start, u + dado.width_mm, end)
            else:
                v = (
                    panel.height_mm - dado.position_from_edge_mm - dado.width_mm
                    if dado.edge == "top"
                    else dado.position_from_edge_mm
                )
                rect = box(start, v, end, v + dado.width_mm)
            cuts.append((rect, dado.depth_mm))
        return cls(panel, placement, region, tuple(cuts))

    def depth_breaks(self) -> set[float]:
        if self.placement.kind == "back":
            y = self.placement.origin[1]
            return {y, y + self.panel.thickness_mm, *[y + depth for _, depth in self.cuts]}
        axis = 1 if self.placement.kind == "horizontal" else 0
        result = set()
        for g in [self.region, *[rect for rect, _ in self.cuts]]:
            if not isinstance(g, Polygon):
                continue
            for p in g.exterior.coords:
                coordinate = self.placement.origin[1] + (-p[axis] if self.placement.reverse else p[axis])
                result.add(round(coordinate, 9))
        return result

    def _project(self, segment, normal_lo, normal_hi):
        x, _, z = self.placement.origin
        b = segment.bounds
        return (
            box(x + b[0], normal_lo, x + b[2], normal_hi)
            if self.placement.kind == "horizontal"
            else box(normal_lo, z + b[1], normal_hi, z + b[3])
        )

    def section(self, depth: float) -> BaseGeometry:
        x, y, z = self.placement.origin
        if self.placement.kind == "back":
            if not y < depth < y + self.panel.thickness_mm:
                return Polygon()
            result = self.region
            for rectangle, cut_depth in self.cuts:
                if depth < y + cut_depth:
                    result = result.difference(rectangle)
            return translate(result, xoff=x, yoff=z)
        local = y - depth if self.placement.reverse else depth - y
        horizontal = self.placement.kind == "horizontal"
        query = (
            LineString([(-1, local), (self.panel.width_mm + 1, local)])
            if horizontal
            else LineString([(local, -1), (local, self.panel.height_mm + 1)])
        )
        normal_start = z if horizontal else x
        result = unary_union(
            [
                self._project(s, normal_start, normal_start + self.panel.thickness_mm)
                for s in _line_intervals(self.region.intersection(query))
            ]
        )
        for rectangle, cut_depth in self.cuts:
            lo = normal_start + self.panel.thickness_mm - cut_depth if self.placement.normal > 0 else normal_start
            hi = normal_start + self.panel.thickness_mm if self.placement.normal > 0 else normal_start + cut_depth
            for segment in _line_intervals(rectangle.intersection(query)):
                result = result.difference(self._project(segment, lo, hi))
        return result
