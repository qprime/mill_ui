from __future__ import annotations

import math
import os
from collections.abc import Callable, Sequence
from contextlib import suppress
from dataclasses import replace
from typing import TYPE_CHECKING, Any, Literal

from assembly.joinery import Butt, Captured, Finger, HalfLap
from assembly.panel import PanelSpec
from assembly.primitives import box, carcass, cubby
from core.geometry import compute_shape_bounds_dict
from core.work_coordinates import WorkCoordinates, round_position
from domains import Domain
from generators import (
    ConcentricBorderParams,
    FlutingParams,
    GeneratorSkipError,
    GridLinesParams,
    HoleGridParams,
    LinePatternParams,
    MeasurementEdgeParams,
    MeasurementGridParams,
    RaisedPanelParams,
    WaveParams,
    XPanelParams,
)
from generators.area.concentric_border import concentric_border_generator
from generators.area.engrave_text import engrave_text_at_position
from generators.area.fluting import fluting_generator
from generators.area.grid_lines import grid_lines_generator
from generators.area.heightfield import heightfield_generator
from generators.area.hole_grid import hole_grid_generator
from generators.area.line_pattern import line_pattern_generator
from generators.area.measurement_grid import measurement_grid_generator
from generators.area.phyllotaxis import (
    phyllotaxis_hole_generator,
    phyllotaxis_pocket_generator,
    phyllotaxis_svg_generator,
)
from generators.area.radial_label import radial_label_generator
from generators.area.radial_pocket import radial_pocket_generator
from generators.area.radial_svg import radial_svg_generator
from generators.area.radial_tick import radial_tick_generator
from generators.area.raised_panel import raised_panel_generator
from generators.area.string_art import string_art_generator
from generators.area.voronoi import voronoi_generator
from generators.area.wave import wave_generator
from generators.area.x_panel import x_panel_generator
from generators.core import BaseParams
from generators.curves import (
    harmonograph_curve_generator,
    lissajous_curve_generator,
    rose_curve_generator,
    spirograph_curve_generator,
    superformula_curve_generator,
)
from generators.curves.emit import CurveGenerator
from generators.loop.measurement_edge import measurement_edge_generator
from generators.panels import NotchedPanelParams, notched_panel_generator
from generators.params.area import (
    HarmonographCurveParams,
    HarmonographPendulumParams,
    HeightfieldParams,
    HeightfieldToolEntryParams,
    LissajousCurveParams,
    PhyllotaxisHoleParams,
    PhyllotaxisPocketParams,
    PhyllotaxisSvgParams,
    RadialLabelParams,
    RadialPocketParams,
    RadialSvgParams,
    RadialTickParams,
    RoseCurveParams,
    SpirographCurveParams,
    SpirographLayerParams,
    StringArtParams,
    SuperformulaCurveParams,
    VoronoiParams,
)
from generators.placement import Similarity, repeat_transforms
from generators.svg.params import SVGPathParams
from generators.svg.parser import extract_path_data
from generators.svg.stamp import svg_stamp_generator
from layout_ast.compositional import (
    Arch,
    AssemblyDecl,
    AtPosition,
    BeamDecl,
    Cell,
    ChamferGen,
    Circle,
    ComponentInstance,
    CompositionalLayoutAST,
    ConcentricBorderGen,
    Edge,
    Ellipse,
    EngraveTextGen,
    FlutingGen,
    Frame,
    Grid,
    GridLinesGen,
    HarmonographCurveGen,
    HeightfieldGen,
    HoleGridGen,
    Inset,
    Island,
    Keepout,
    Line,
    LinesGen,
    LissajousCurveGen,
    MeasurementEdgeGen,
    MeasurementGridGen,
    Panel,
    PhyllotaxisHoleGen,
    PhyllotaxisPocketGen,
    PhyllotaxisSvgGen,
    Place,
    PocketGen,
    Polygon,
    Polyline,
    ProfileGen,
    RadialLabelGen,
    RadialPocketGen,
    RadialSvgGen,
    RadialTickGen,
    RaisedPanelGen,
    Rect,
    Repeat,
    ResolvedRegion,
    RoseCurveGen,
    RoundedRect,
    RoundoverGen,
    ShellGen,
    SpirographCurveGen,
    SpirographLayer,
    SplinePath,
    Split,
    SplitGrid,
    SplitHorizontal,
    SplitHorizontalGaps,
    SplitVertical,
    StringArtGen,
    Subtract,
    SuperformulaCurveGen,
    SurfaceDecl,
    SvgStampGen,
    Triangle,
    UseComponent,
    VoronoiGen,
    WasteCuts,
    WaveGen,
    XPanelGen,
)
from layout_ast.layout import (
    Feature,
    Geometry,
    Item,
    LayoutAST,
    MachiningClearance,
    Placement,
    UnresolvedFeature,
)

if TYPE_CHECKING:
    from assembly.beam import BeamSpec, Cutout, EdgeFeature, FaceFeature

NodeHandler = Callable[["LayoutResolver", Any, ResolvedRegion, list[Item], dict[str, Any]], None]
_STOCK_THICKNESS_TOLERANCE_MM = 1e-6


def _feature_from_profile_gen(node: ProfileGen) -> Feature:
    depth_value = node.depth
    is_through = depth_value == "through"
    depth_mm = 0.0 if is_through else float(depth_value)
    return Feature(
        type="profile",
        depth_mm=depth_mm,
        side=node.side,
        is_through=is_through,
        tab_count=node.tab_count,
        tab_height_mm=node.tab_height_mm,
        tab_width_mm=node.tab_width_mm,
        onion_skin_mm=node.onion_skin_mm,
        feeds_override=node.feeds_override,
        tool_name=node.tool_name,
    )


def sample_catmull_rom_spline(
    control_points: list[tuple[float, float]], tolerance_mm: float
) -> list[tuple[float, float]]:
    if len(control_points) < 2:
        return list(control_points)

    if len(control_points) == 2:
        return list(control_points)

    segments_per_span = max(10, int(5.0 / max(tolerance_mm, 0.01)))

    sampled_points = []

    extended = [control_points[0], *control_points, control_points[-1]]

    for i in range(1, len(extended) - 2):
        p0, p1, p2, p3 = extended[i - 1], extended[i], extended[i + 1], extended[i + 2]

        for t_step in range(segments_per_span):
            t = t_step / float(segments_per_span)

            t2 = t * t
            t3 = t2 * t

            q0 = -0.5 * t3 + t2 - 0.5 * t
            q1 = 1.5 * t3 - 2.5 * t2 + 1.0
            q2 = -1.5 * t3 + 2.0 * t2 + 0.5 * t
            q3 = 0.5 * t3 - 0.5 * t2

            x = q0 * p0[0] + q1 * p1[0] + q2 * p2[0] + q3 * p3[0]
            y = q0 * p0[1] + q1 * p1[1] + q2 * p2[1] + q3 * p3[1]

            sampled_points.append((x, y))

    sampled_points.append(control_points[-1])

    return sampled_points


def _concentric_insets(node: ConcentricBorderGen) -> tuple[float, ...]:
    if node.insets_mm is not None:
        return node.insets_mm
    if node.count is None or node.step_mm is None:
        raise ValueError("ConcentricBorderGen requires either insets_mm or count and step_mm")
    if node.count < 1:
        raise ValueError(f"ConcentricBorderGen: count must be at least 1, got {node.count}")
    if node.step_mm <= 0:
        raise ValueError(f"ConcentricBorderGen: step_mm must be positive, got {node.step_mm}")
    start_mm = node.step_mm if node.start_mm is None else node.start_mm
    if start_mm <= 0:
        raise ValueError(f"ConcentricBorderGen: start_mm must be positive, got {start_mm}")
    return tuple(start_mm + i * node.step_mm for i in range(node.count))


def _spirograph_pens(layer: SpirographLayer) -> tuple[float, ...]:
    if layer.pens is not None:
        return layer.pens
    if layer.pen_from is None or layer.pen_to is None or layer.pen_count is None:
        raise ValueError("SpirographLayer requires either pens or pen_from, pen_to and pen_count")
    if layer.pen_count < 2:
        raise ValueError(f"SpirographLayer: pen sweep count must be at least 2, got {layer.pen_count}")
    if layer.pen_from == layer.pen_to:
        raise ValueError(f"SpirographLayer: pen sweep from and to must differ, both are {layer.pen_from}")
    span = layer.pen_to - layer.pen_from
    return tuple(layer.pen_from + span * i / (layer.pen_count - 1) for i in range(layer.pen_count))


def _convert_beam_layer(layer_decl):
    from assembly.beam import Cutout, LayerSpec

    cutouts = tuple(
        Cutout(
            start_mm=c["start_mm"],
            length_mm=c["length_mm"],
            width_mm=c.get("width_mm"),
            offset_from_edge_mm=c.get("offset_from_edge_mm", 0.0),
        )
        for c in layer_decl.cutouts
    )
    return LayerSpec(
        length_mm=layer_decl.length_mm,
        offset_mm=layer_decl.offset_mm,
        cutouts=cutouts,
    )


def _convert_beam_face_feature(feat):
    from assembly.beam import CarvedDesign, DrillHole, GeometricPattern, SquareMortise

    p = feat.params
    if feat.feature_type == "DrillHole":
        return DrillHole(
            x_mm=p["x_mm"],
            y_mm=p["y_mm"],
            diameter_mm=p["diameter_mm"],
            depth_mm=p.get("depth_mm"),
            face=p.get("face", "front"),
            stage=p.get("stage", "strip"),
        )
    elif feat.feature_type == "SquareMortise":
        return SquareMortise(
            x_mm=p["x_mm"],
            y_mm=p["y_mm"],
            width_mm=p["width_mm"],
            height_mm=p["height_mm"],
            depth_mm=p["depth_mm"],
            face=p.get("face", "front"),
            stage=p.get("stage", "strip"),
        )
    elif feat.feature_type == "CarvedDesign":
        return CarvedDesign(
            x_mm=p["x_mm"],
            y_mm=p["y_mm"],
            design=p["design"],
            depth_mm=p["depth_mm"],
            face=p.get("face", "front"),
            stage=p.get("stage", "strip"),
        )
    elif feat.feature_type == "GeometricPattern":
        return GeometricPattern(
            x_mm=p["x_mm"],
            y_mm=p["y_mm"],
            pattern_type=p["pattern_type"],
            params=p.get("params", {}),
            depth_mm=p.get("depth_mm", 1.0),
            face=p.get("face", "front"),
            stage=p.get("stage", "strip"),
        )
    raise ResolutionAssertionError(f"Unknown face feature type: {feat.feature_type}")


def _convert_beam_end_feature(feat):
    from assembly.beam import EndCap, EndProfile, Tenon

    p = feat.params
    if feat.feature_type == "Tenon":
        return Tenon(
            end=p["end"],
            extension_mm=p["extension_mm"],
            width_mm=p["width_mm"],
            height_mm=p["height_mm"],
            center_offset_mm=p.get("center_offset_mm", 0.0),
            layers=p.get("layers", "center"),
        )
    elif feat.feature_type == "EndCap":
        return EndCap(
            end=p["end"],
            profile=p["profile"],
            params=p.get("params", {}),
        )
    elif feat.feature_type == "EndProfile":
        return EndProfile(
            end=p["end"],
            contour=tuple(tuple(pt) for pt in p["contour"]),
        )
    raise ResolutionAssertionError(f"Unknown end feature type: {feat.feature_type}")


def _convert_beam_edge_feature(feat):
    from assembly.beam import Chamfer, EdgeContour, EdgeDado, EdgeNotch, Fillet, Rabbet

    p = feat.params
    if feat.feature_type == "Fillet":
        return Fillet(
            edge=p["edge"],
            radius_mm=p["radius_mm"],
            start_mm=p.get("start_mm", 0.0),
            end_mm=p.get("end_mm"),
            layers=p.get("layers", "outer"),
            stage=p.get("stage", "strip"),
        )
    elif feat.feature_type == "Chamfer":
        return Chamfer(
            edge=p["edge"],
            width_mm=p["width_mm"],
            angle_deg=p.get("angle_deg", 45.0),
            start_mm=p.get("start_mm", 0.0),
            end_mm=p.get("end_mm"),
            layers=p.get("layers", "outer"),
            stage=p.get("stage", "strip"),
        )
    elif feat.feature_type == "Rabbet":
        return Rabbet(
            edge=p["edge"],
            width_mm=p["width_mm"],
            depth_mm=p["depth_mm"],
            start_mm=p.get("start_mm", 0.0),
            end_mm=p.get("end_mm"),
            layers=p.get("layers", "outer"),
            stage=p.get("stage", "strip"),
        )
    elif feat.feature_type == "EdgeDado":
        return EdgeDado(
            edge=p["edge"],
            position_mm=p["position_mm"],
            width_mm=p["width_mm"],
            depth_mm=p["depth_mm"],
            layers=p.get("layers", "all"),
            stage=p.get("stage", "strip"),
        )
    elif feat.feature_type == "EdgeNotch":
        return EdgeNotch(
            edge=p["edge"],
            position_mm=p["position_mm"],
            width_mm=p["width_mm"],
            depth_mm=p["depth_mm"],
            layers=p.get("layers", "all"),
            stage=p.get("stage", "strip"),
        )
    elif feat.feature_type == "EdgeContour":
        return EdgeContour(
            edge=p["edge"],
            contour=tuple(tuple(pt) for pt in p["contour"]),
            layers=p.get("layers", "outer"),
            stage=p.get("stage", "strip"),
        )
    raise ResolutionAssertionError(f"Unknown edge feature type: {feat.feature_type}")


def _build_beam_structure(beam_spec, max_layer_length, segments, left_exts, right_exts, max_left):
    beam_structure: dict[str, Any] = {
        "name": beam_spec.name,
        "length_mm": max_layer_length,
        "width_mm": beam_spec.width_mm,
        "thickness_mm": beam_spec.thickness_mm,
        "layer_count": beam_spec.layer_count,
        "total_thickness_mm": beam_spec.total_thickness,
        "role": beam_spec.role.name if beam_spec.role else None,
        "layers": [],
    }
    if segments:
        for layer_idx, layer_segs in enumerate(segments):
            left_ext = left_exts[layer_idx]
            right_ext = right_exts[layer_idx]
            adjusted_segs = []
            seg_count = len(layer_segs)
            for si, s in enumerate(layer_segs):
                s_start = s.start_mm + max_left
                s_end = s.end_mm + max_left
                s_len = s.length
                if si == 0:
                    s_start -= left_ext
                    s_len += left_ext
                if si == seg_count - 1:
                    s_end += right_ext
                    s_len += right_ext
                adjusted_segs.append(
                    {
                        "index": s.index,
                        "start_mm": s_start,
                        "end_mm": s_end,
                        "length_mm": s_len,
                    }
                )
            layer_data = {
                "layer_index": layer_idx,
                "segments": adjusted_segs,
            }
            beam_structure["layers"].append(layer_data)
    elif isinstance(beam_spec.layers, tuple):
        for layer_idx, layer_spec in enumerate(beam_spec.layers):
            beam_structure["layers"].append(
                {
                    "layer_index": layer_idx,
                    "segments": [
                        {
                            "index": 0,
                            "start_mm": layer_spec.offset_mm,
                            "end_mm": layer_spec.offset_mm + layer_spec.length_mm,
                            "length_mm": layer_spec.length_mm,
                        }
                    ],
                }
            )
    return beam_structure


class ResolutionAssertionError(Exception):
    pass


class LayoutResolver:
    def __init__(
        self,
        ast: CompositionalLayoutAST,
        validate: bool = False,
        *,
        machining_clearance: MachiningClearance | None = None,
        y_origin: str = "back",
    ):
        self.ast = ast
        self._machining_clearance = machining_clearance
        self._work_coordinates = WorkCoordinates.for_sheet(ast.sheet.margin_mm, ast.sheet.height_mm, y_origin)
        self.components = ast.components
        self._shape_counter = 0
        self._validate = validate
        self._beam_structures: list[dict] = []
        self._layout_gaps: list[dict[str, Any]] = []
        self._unresolved_features: list[UnresolvedFeature] = []

    @property
    def _profile_diameter_mm(self) -> float:
        if self._machining_clearance is not None:
            return self._machining_clearance.profile_diameter_mm
        kerf = self.ast.kerf_width_mm
        return 6.35 if kerf is None or kerf == 0.0 else kerf

    def _layout_gap(self, gap: float | Literal["auto"]) -> float:
        if gap == "auto":
            if self._machining_clearance is None:
                raise ResolutionAssertionError("layout_gap: auto requires an actual selected profile cutter context")
            from nesting.types import SheetSpec

            sheet = SheetSpec(
                self.ast.sheet.width_mm,
                self.ast.sheet.height_mm,
                self.ast.sheet.thickness_mm,
                margin_mm=self.ast.sheet.margin_mm,
                kerf_mm=self._profile_diameter_mm,
                gap_margin_mm=self._machining_clearance.gap_margin_mm,
            )
            resolved = sheet.gap_mm
            self._layout_gaps.append({"policy": "auto", "gap_mm": resolved})
            return resolved
        self._check_layout_gap(gap)
        return gap

    def _layout_edge_clearance(self, gap: float | Literal["auto"]) -> float:
        extra = self._machining_clearance.gap_margin_mm if gap == "auto" and self._machining_clearance else 0.0
        return self._profile_diameter_mm + extra

    def _check_layout_gap(self, gap_mm: float) -> None:
        if self._machining_clearance is not None and gap_mm < self._profile_diameter_mm:
            raise ResolutionAssertionError(
                f"Layout gap {gap_mm:g}mm must be at least selected profile cutter diameter {self._profile_diameter_mm:g}mm. "
                f"Select an available flat profile cutter no wider than {gap_mm:g}mm, increase layout_gap, or use auto."
            )

    def _next_shape_id(self, prefix: str) -> str:
        shape_id = f"{prefix}_{self._shape_counter}"
        self._shape_counter += 1
        return shape_id

    @staticmethod
    def _domain_for_region(params: dict[str, Any], region: ResolvedRegion) -> Domain:
        domain = params.get("domain")
        if isinstance(domain, Domain):
            return domain
        return Domain.from_rectangle(region.width, region.height, center=region.center)

    def _collect_island_bounds(
        self,
        children: tuple[Any, ...],
        region: ResolvedRegion,
        params: dict[str, Any],
    ) -> list[dict[str, float]]:
        return [
            compute_shape_bounds_dict(item.type, item.geometry.data, item.placement.center_xy_mm)
            for item in self._collect_island_items(children, region, params)
            if item.geometry is not None and item.placement is not None
        ]

    def _collect_island_items(
        self, children: tuple[Any, ...], region: ResolvedRegion, params: dict[str, Any]
    ) -> list[Item]:
        islands = []
        for child in children:
            if isinstance(child, Island):
                islands.extend(self._resolve_zone_geometry(child, region, params))
        return islands

    @staticmethod
    def _island_domain(item: Item) -> Domain:
        if item.geometry is None or item.placement is None:
            raise ValueError(f"Island '{item.shape_id}': geometry and placement are required")
        data = item.geometry.data
        cx, cy = item.placement.center_xy_mm

        def circle() -> Domain:
            radius = float(data["diameter_mm"]) / 2 if "diameter_mm" in data else float(data["radius_mm"])
            return Domain.from_polygon(LayoutResolver._island_arc(cx, cy, radius, 0, 2 * math.pi))

        def rounded_rectangle() -> Domain:
            hw, hh = float(data["w_mm"]) / 2, float(data["h_mm"]) / 2
            corners = [
                ("bl", -1, -1, math.pi),
                ("br", 1, -1, 1.5 * math.pi),
                ("tr", 1, 1, 0),
                ("tl", -1, 1, 0.5 * math.pi),
            ]
            vertices = []
            for corner, sx, sy, angle in corners:
                radius = float(data.get(f"radius_{corner}_mm", data.get("radius_mm", 0)))
                vertices.extend(
                    LayoutResolver._island_arc(
                        cx + sx * (hw - radius), cy + sy * (hh - radius), radius, angle, angle + math.pi / 2
                    )
                )
            return Domain.from_polygon(vertices)

        factories: dict[str, Callable[[], Domain]] = {
            "Rect": lambda: Domain.from_rectangle(float(data["w_mm"]), float(data["h_mm"]), center=(cx, cy)),
            "Circle": circle,
            "RoundedRect": rounded_rectangle,
            "Polygon": lambda: Domain.from_polygon(
                [(cx + x, cy + y) for x, y in data["points"]],
                holes=[[(cx + x, cy + y) for x, y in ring] for ring in data.get("holes", [])],
            ),
        }
        factory = factories.get(item.type)
        if factory is None:
            raise ValueError(
                f"Island '{item.shape_id}': unsupported geometry '{item.type}'; expected {', '.join(factories)}"
            )
        return factory()

    @staticmethod
    def _island_arc(cx: float, cy: float, radius: float, start: float, end: float) -> list[tuple[float, float]]:
        if radius == 0:
            return [(cx, cy)]
        curve_tolerance_mm = 0.001
        full_segments = max(8, 4 * math.ceil(math.pi / math.acos(radius / (radius + curve_tolerance_mm)) / 4))
        segments = max(1, round(full_segments * (end - start) / (2 * math.pi)))
        step = (end - start) / segments
        vertex_radius = radius / math.cos(step / 2)
        return [
            (cx + radius * math.cos(start), cy + radius * math.sin(start)),
            *(
                (
                    cx + vertex_radius * math.cos(start + (i + 0.5) * step),
                    cy + vertex_radius * math.sin(start + (i + 0.5) * step),
                )
                for i in range(segments)
            ),
            (cx + radius * math.cos(end), cy + radius * math.sin(end)),
        ]

    def _resolve_zone_geometry(
        self, node: Island | Keepout, region: ResolvedRegion, params: dict[str, Any]
    ) -> list[Item]:
        items: list[Item] = []
        for child in node.children:
            self._resolve_node(child, region, items, {**params, "zone_geometry": True})
        if not items:
            raise ResolutionAssertionError(f"{type(node).__name__} '{node.id}': children produced no zone geometry")
        for item in items:
            if item.feature is not None or item.kind != "shape":
                feature_type = item.feature.type if item.feature is not None else item.kind
                raise ValueError(
                    f"{type(node).__name__} '{node.id}': children define zone geometry and cannot carry features, "
                    f"got {feature_type} on '{item.shape_id}'"
                )
        return items

    def _extract_edge_treatment(
        self,
        children: tuple[Any, ...],
    ) -> dict[str, Any] | None:
        for child in children:
            if isinstance(child, Edge):
                return {
                    "type": child.treatment_type,
                    "rough_allowance_mm": child.rough_allowance_mm,
                    "finish_allowance_mm": child.finish_allowance_mm,
                    "radius_mm": child.radius_mm,
                    "distance_mm": child.distance_mm,
                }
        return None

    def _handle_panel(
        self,
        node: Panel,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        for child in node.children:
            self._resolve_node(child, region, items, params)

    def _handle_inset(
        self,
        node: Inset,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        inset_region = region.inset(node.amount_mm)
        child_params = {k: v for k, v in params.items() if k not in ("domain", "domain_center")}
        for child in node.children:
            self._resolve_node(child, inset_region, items, child_params)

    def _handle_frame(
        self,
        node: Frame,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        side = node.width_mm
        rail = side if node.rail_height_mm is None else node.rail_height_mm
        if not (0 <= side < region.width / 2 and 0 <= rail < region.height / 2):
            raise ValueError(
                f"Frame: nonnegative insets must leave a positive field, got {region.width} x {region.height}mm "
                f"with width (stile_w) {side}mm and rail_height (rail_h) {rail}mm"
            )
        inner_region = ResolvedRegion(
            region.x_min + side, region.y_min + rail, region.x_max - side, region.y_max - rail
        )
        child_params = {k: v for k, v in params.items() if k not in ("domain", "domain_center")}
        for child in node.children:
            self._resolve_node(child, inner_region, items, child_params)

    def _handle_grid(
        self,
        node: Grid,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        cells = region.subdivide_grid(node.rows, node.cols, node.gap_mm)

        cell_content = [child for child in node.children if isinstance(child, Cell)]

        if not cell_content:
            cell_content = [Cell(children=node.children)]

        child_params = {k: v for k, v in params.items() if k not in ("domain", "domain_center")}
        for cell_region in cells:
            for cell_node in cell_content:
                content_region = cell_region.inset(cell_node.inset_mm) if cell_node.inset_mm > 0 else cell_region

                for child in cell_node.children:
                    self._resolve_node(child, content_region, items, child_params)

    def _handle_split(
        self,
        node: Split,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        panes = region.subdivide_split(node.rows, node.cols, node.rail_mm, node.mullion_mm)

        cell_content = [child for child in node.children if isinstance(child, Cell)]

        if not cell_content:
            cell_content = [Cell(children=node.children)]

        child_params = {k: v for k, v in params.items() if k not in ("domain", "domain_center")}
        for pane_region in panes:
            for cell_node in cell_content:
                content_region = pane_region.inset(cell_node.inset_mm) if cell_node.inset_mm > 0 else pane_region

                for child in cell_node.children:
                    self._resolve_node(child, content_region, items, child_params)

    def _handle_cell(
        self,
        node: Cell,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        for child in node.children:
            self._resolve_node(child, region, items, params)

    def _handle_use_component(
        self,
        node: UseComponent,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        if node.component_name not in self.components:
            raise ResolutionAssertionError(f"Unknown component: {node.component_name}")

        comp_def = self.components[node.component_name]

        resolved_params = {**comp_def.params, **node.args}

        self._resolve_node(comp_def.body, region, items, resolved_params)

    def _handle_component_instance(
        self,
        node: ComponentInstance,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        self._resolve_node(node.body, region, items, params)

    def _handle_place(
        self,
        node: Place,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        child_params = {k: v for k, v in params.items() if k not in ("domain", "domain_center")}
        if isinstance(node.layout, Grid):
            cells = region.subdivide_grid(node.layout.rows, node.layout.cols, node.layout.gap_mm)

            for idx, child in enumerate(node.children):
                if idx < len(cells):
                    self._resolve_node(child, cells[idx], items, child_params)
        else:
            for child in node.children:
                self._resolve_node(child, region, items, child_params)

    def _handle_rect(
        self,
        node: Rect,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        island_items = self._collect_island_items(node.children, region, params)
        islands = [
            compute_shape_bounds_dict(item.type, item.geometry.data, item.placement.center_xy_mm)
            for item in island_items
            if item.geometry is not None and item.placement is not None
        ]

        edge_treatment = self._extract_edge_treatment(node.children)

        geometry_data: dict[str, Any] = {
            "w_mm": region.width,
            "h_mm": region.height,
        }

        if islands:
            geometry_data["islands"] = islands

        if edge_treatment:
            geometry_data["edge_treatment"] = edge_treatment

        rect_item = Item(
            kind="shape",
            type="Rect",
            geometry=Geometry(data=geometry_data),
            placement=Placement(center_xy_mm=region.center),
            feature=node.feature,
            shape_id=node.id,
            label=node.label if node.label else node.id,
        )
        domain = Domain.from_rectangle(region.width, region.height, center=region.center)
        if any(item.type != "Rect" for item in island_items):
            from domains import MultiDomain

            domains = MultiDomain(domains=(domain,))
            for island_item in island_items:
                island_domain = self._island_domain(island_item)
                pieces: list[Domain] = []
                for cut_domain in domains:
                    pieces.extend(cut_domain.subtract(island_domain).domains)
                domains = MultiDomain(domains=tuple(pieces))
            if domains.is_empty and node.feature is not None:
                unresolved_id = node.id or f"unresolved_pocket_{len(self._unresolved_features)}"
                self._unresolved_features.append(
                    UnresolvedFeature(unresolved_id, node.feature, "island subtraction leaves no pocket region")
                )
            for index, cut_domain in enumerate(domains.domains):
                geometry = {
                    "points": [[x - region.center[0], y - region.center[1]] for x, y in cut_domain.outer_boundary],
                    "holes": [
                        [[x - region.center[0], y - region.center[1]] for x, y in ring]
                        for ring in cut_domain.inner_boundaries
                    ],
                }
                if edge_treatment:
                    geometry["edge_treatment"] = edge_treatment
                shape_id = node.id
                if len(domains.domains) > 1:
                    shape_id = f"{node.id}_{index}" if node.id else self._next_shape_id("pocket")
                items.append(
                    replace(
                        rect_item,
                        type="Polygon",
                        geometry=Geometry(data=geometry),
                        shape_id=shape_id,
                    )
                )
        else:
            items.append(rect_item)

        child_params = {**params, "domain": domain, "domain_center": region.center}
        if edge_treatment:
            child_params["edge_treatment"] = edge_treatment

        for child in node.children:
            if not isinstance(child, (Island, Edge)):
                self._resolve_node(child, region, items, child_params)

    def _handle_circle(
        self,
        node: Circle,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        geometry_data: dict[str, Any]
        if node.diameter_mm is not None:
            geometry_data = {"diameter_mm": node.diameter_mm}
        elif node.radius_mm is not None:
            geometry_data = {"radius_mm": node.radius_mm}
        else:
            diameter = min(region.width, region.height)
            geometry_data = {"diameter_mm": diameter}

        islands = self._collect_island_bounds(node.children, region, params)

        edge_treatment = self._extract_edge_treatment(node.children)

        if islands:
            geometry_data["islands"] = islands
        if edge_treatment:
            geometry_data["edge_treatment"] = edge_treatment

        circle_item = Item(
            kind="shape",
            type="Circle",
            geometry=Geometry(data=geometry_data),
            placement=Placement(center_xy_mm=region.center),
            feature=node.feature,
            shape_id=node.id,
            label=node.label if node.label else node.id,
        )
        items.append(circle_item)

        if node.diameter_mm is not None:
            circle_diameter = node.diameter_mm
        elif node.radius_mm is not None:
            circle_diameter = node.radius_mm * 2
        else:
            circle_diameter = min(region.width, region.height)
        domain = Domain.from_circle(circle_diameter, center=region.center)
        child_params = {**params, "domain": domain, "domain_center": region.center}

        for child in node.children:
            if not isinstance(child, (Island, Edge)):
                self._resolve_node(child, region, items, child_params)

    def _handle_rounded_rect(
        self,
        node: RoundedRect,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        islands = self._collect_island_bounds(node.children, region, params)

        edge_treatment = self._extract_edge_treatment(node.children)

        if node.corners is not None:
            radius_tl = node.radius_mm if "tl" in node.corners else 0.0
            radius_tr = node.radius_mm if "tr" in node.corners else 0.0
            radius_bl = node.radius_mm if "bl" in node.corners else 0.0
            radius_br = node.radius_mm if "br" in node.corners else 0.0
        else:
            radius_tl = radius_tr = radius_bl = radius_br = node.radius_mm

        geometry_data: dict[str, Any] = {
            "w_mm": region.width,
            "h_mm": region.height,
            "radius_tl_mm": radius_tl,
            "radius_tr_mm": radius_tr,
            "radius_bl_mm": radius_bl,
            "radius_br_mm": radius_br,
        }
        if radius_tl == radius_tr == radius_bl == radius_br:
            geometry_data["radius_mm"] = radius_tl
            geometry_data["corner_radius_mm"] = radius_tl
        if islands:
            geometry_data["islands"] = islands
        if edge_treatment:
            geometry_data["edge_treatment"] = edge_treatment

        rounded_rect_item = Item(
            kind="shape",
            type="RoundedRect",
            geometry=Geometry(data=geometry_data),
            placement=Placement(center_xy_mm=region.center),
            feature=node.feature,
            shape_id=node.id,
            label=node.label if node.label else node.id,
        )
        items.append(rounded_rect_item)

        domain = Domain.from_rounded_rect(
            region.width,
            region.height,
            node.radius_mm,
            center=region.center,
            corners=tuple(node.corners) if node.corners else None,
        )
        child_params = {**params, "domain": domain, "domain_center": region.center}
        for child in node.children:
            if not isinstance(child, (Island, Edge)):
                self._resolve_node(child, region, items, child_params)

    def _handle_line(
        self,
        node: Line,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        if node.orientation == "horizontal":
            start_xy = (region.x_min, region.center[1])
            end_xy = (region.x_max, region.center[1])
        elif node.orientation == "vertical":
            start_xy = (region.center[0], region.y_min)
            end_xy = (region.center[0], region.y_max)
        else:
            raise ResolutionAssertionError(f"Unknown line orientation: {node.orientation}")

        cx = (start_xy[0] + end_xy[0]) / 2
        cy = (start_xy[1] + end_xy[1]) / 2

        line_item = Item(
            kind="shape",
            type="Line",
            geometry=Geometry(
                data={
                    "start": [start_xy[0] - cx, start_xy[1] - cy],
                    "end": [end_xy[0] - cx, end_xy[1] - cy],
                }
            ),
            placement=Placement(center_xy_mm=(cx, cy)),
            feature=node.feature,
            shape_id=node.id,
            label=node.label if node.label else node.id,
        )
        items.append(line_item)

    def _handle_polyline(
        self,
        node: Polyline,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        absolute_points = []
        for norm_x, norm_y in node.points:
            abs_x = region.x_min + norm_x * region.width
            abs_y = region.y_min + norm_y * region.height
            absolute_points.append((abs_x, abs_y))

        xs = [p[0] for p in absolute_points]
        ys = [p[1] for p in absolute_points]
        cx = (min(xs) + max(xs)) / 2
        cy = (min(ys) + max(ys)) / 2

        relative_points = [[p[0] - cx, p[1] - cy] for p in absolute_points]

        polyline_item = Item(
            kind="shape",
            type="Polyline",
            geometry=Geometry(
                data={
                    "points": relative_points,
                }
            ),
            placement=Placement(center_xy_mm=(cx, cy)),
            feature=node.feature,
            shape_id=node.id,
            label=node.label if node.label else node.id,
        )
        items.append(polyline_item)

    def _handle_spline_path(
        self,
        node: SplinePath,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        normalized_samples = sample_catmull_rom_spline(list(node.points), node.tolerance_mm)

        absolute_points = []
        for norm_x, norm_y in normalized_samples:
            abs_x = region.x_min + norm_x * region.width
            abs_y = region.y_min + norm_y * region.height
            absolute_points.append((abs_x, abs_y))

        xs = [p[0] for p in absolute_points]
        ys = [p[1] for p in absolute_points]
        cx = (min(xs) + max(xs)) / 2
        cy = (min(ys) + max(ys)) / 2

        relative_points = [[p[0] - cx, p[1] - cy] for p in absolute_points]

        spline_item = Item(
            kind="shape",
            type="Polyline",
            geometry=Geometry(
                data={
                    "points": relative_points,
                    "spline_source": True,
                    "spline_tolerance_mm": node.tolerance_mm,
                }
            ),
            placement=Placement(center_xy_mm=(cx, cy)),
            feature=node.feature,
            shape_id=node.id,
            label=node.label if node.label else node.id,
        )
        items.append(spline_item)

    def _handle_keepout(
        self,
        node: Keepout,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:

        for item in self._resolve_zone_geometry(node, region, params):
            items.append(replace(item, kind="keepout", shape_id=node.id or "keepout", label=node.id or "keepout"))

    def _handle_item(
        self,
        node: Item,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        items.append(node)

    def _handle_profile_gen(
        self,
        node: ProfileGen,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        domain = params.get("domain")
        if domain:
            cx, cy = params["domain_center"]
            relative_points = [[pt[0] - cx, pt[1] - cy] for pt in domain.outer_boundary]
            holes = [[[pt[0] - cx, pt[1] - cy] for pt in hole] for hole in domain.inner_boundaries]
            geometry_data: dict[str, Any] = {"points": relative_points, "holes": holes}
            edge_treatment = params.get("edge_treatment")
            if edge_treatment:
                geometry_data["edge_treatment"] = edge_treatment
            profile_item = Item(
                kind="shape",
                type="Polygon",
                geometry=Geometry(data=geometry_data),
                placement=Placement(center_xy_mm=(cx, cy)),
                feature=_feature_from_profile_gen(node),
                shape_id=self._next_shape_id("generated_profile"),
            )
        else:
            geometry_data = {"w_mm": region.width, "h_mm": region.height}
            edge_treatment = params.get("edge_treatment")
            if edge_treatment:
                geometry_data["edge_treatment"] = edge_treatment
            profile_item = Item(
                kind="shape",
                type="Rect",
                geometry=Geometry(data=geometry_data),
                placement=Placement(center_xy_mm=region.center),
                feature=_feature_from_profile_gen(node),
                shape_id=self._next_shape_id("generated_profile"),
            )
        items.append(profile_item)

    def _handle_pocket_gen(
        self,
        node: PocketGen,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        domain = params.get("domain")
        if domain:
            cx, cy = params["domain_center"]
            relative_points = [[pt[0] - cx, pt[1] - cy] for pt in domain.outer_boundary]
            holes = [[[pt[0] - cx, pt[1] - cy] for pt in hole] for hole in domain.inner_boundaries]
            geometry_data: dict[str, Any] = {"points": relative_points, "holes": holes}
            edge_treatment = params.get("edge_treatment")
            if edge_treatment:
                geometry_data["edge_treatment"] = edge_treatment
            pocket_item = Item(
                kind="shape",
                type="Polygon",
                geometry=Geometry(data=geometry_data),
                placement=Placement(center_xy_mm=(cx, cy)),
                feature=Feature(
                    type="pocket",
                    depth_mm=node.depth_mm,
                    face=node.face,
                    feeds_override=node.feeds_override,
                    tool_name=node.tool_name,
                ),
                shape_id=self._next_shape_id("generated_pocket"),
            )
        else:
            geometry_data = {"w_mm": region.width, "h_mm": region.height}
            edge_treatment = params.get("edge_treatment")
            if edge_treatment:
                geometry_data["edge_treatment"] = edge_treatment
            pocket_item = Item(
                kind="shape",
                type="Rect",
                geometry=Geometry(data=geometry_data),
                placement=Placement(center_xy_mm=region.center),
                feature=Feature(
                    type="pocket",
                    depth_mm=node.depth_mm,
                    face=node.face,
                    feeds_override=node.feeds_override,
                    tool_name=node.tool_name,
                ),
                shape_id=self._next_shape_id("generated_pocket"),
            )
        items.append(pocket_item)

    def _handle_raised_panel_gen(
        self,
        node: RaisedPanelGen,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        domain = params.get("domain")
        if not domain:
            domain = Domain.from_rectangle(
                width_mm=region.width,
                height_mm=region.height,
                center=region.center,
            )

        generator_params = RaisedPanelParams(
            border_width_mm=node.border_width_mm,
            border_depth_mm=node.border_depth_mm,
            field_depth_mm=node.field_depth_mm,
            profile=node.profile,
            v_angle_deg=node.v_angle_deg,
        )

        shape_id_prefix = self._next_shape_id("raised_panel")
        items.extend(
            replace(item, feature=replace(item.feature, tool_name=node.tool_name, feeds_override=node.feeds_override))
            if item.feature is not None
            else item
            for item in raised_panel_generator(
                domain, generator_params, allow_empty=False, shape_id_prefix=shape_id_prefix
            )
        )

    def _handle_chamfer_gen(
        self,
        node: ChamferGen,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        import math

        chamfer_angle = math.degrees(math.atan2(node.depth_mm, node.width_mm))

        domain = params.get("domain")
        if domain:
            cx, cy = params["domain_center"]
            relative_points = [[pt[0] - cx, pt[1] - cy] for pt in domain.outer_boundary]
            holes = [[[pt[0] - cx, pt[1] - cy] for pt in hole] for hole in domain.inner_boundaries]
            chamfer_item = Item(
                kind="shape",
                type="Polygon",
                geometry=Geometry(data={"points": relative_points, "holes": holes}),
                placement=Placement(center_xy_mm=(cx, cy)),
                feature=Feature(
                    type="chamfer",
                    depth_mm=node.depth_mm,
                    tool_name=node.tool_name,
                    feeds_override=node.feeds_override,
                    chamfer_width_mm=node.width_mm,
                    chamfer_angle_deg=chamfer_angle,
                ),
                shape_id=self._next_shape_id("generated_chamfer"),
            )
        else:
            chamfer_item = Item(
                kind="shape",
                type="Rect",
                geometry=Geometry(
                    data={
                        "w_mm": region.width,
                        "h_mm": region.height,
                    }
                ),
                placement=Placement(center_xy_mm=region.center),
                feature=Feature(
                    type="chamfer",
                    depth_mm=node.depth_mm,
                    tool_name=node.tool_name,
                    feeds_override=node.feeds_override,
                    chamfer_width_mm=node.width_mm,
                    chamfer_angle_deg=chamfer_angle,
                ),
                shape_id=self._next_shape_id("generated_chamfer"),
            )
        items.append(chamfer_item)

    def _handle_roundover_gen(
        self,
        node: RoundoverGen,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        domain = params.get("domain")
        if domain:
            cx, cy = params["domain_center"]
            relative_points = [[pt[0] - cx, pt[1] - cy] for pt in domain.outer_boundary]
            holes = [[[pt[0] - cx, pt[1] - cy] for pt in hole] for hole in domain.inner_boundaries]
            roundover_item = Item(
                kind="shape",
                type="Polygon",
                geometry=Geometry(data={"points": relative_points, "holes": holes}),
                placement=Placement(center_xy_mm=(cx, cy)),
                feature=Feature(
                    type="roundover",
                    depth_mm=node.radius_mm,
                    tool_name=node.tool_name,
                    feeds_override=node.feeds_override,
                    roundover_radius_mm=node.radius_mm,
                ),
                shape_id=self._next_shape_id("generated_roundover"),
            )
        else:
            roundover_item = Item(
                kind="shape",
                type="Rect",
                geometry=Geometry(
                    data={
                        "w_mm": region.width,
                        "h_mm": region.height,
                    }
                ),
                placement=Placement(center_xy_mm=region.center),
                feature=Feature(
                    type="roundover",
                    depth_mm=node.radius_mm,
                    tool_name=node.tool_name,
                    feeds_override=node.feeds_override,
                    roundover_radius_mm=node.radius_mm,
                ),
                shape_id=self._next_shape_id("generated_roundover"),
            )
        items.append(roundover_item)

    def _handle_x_panel_gen(
        self,
        node: XPanelGen,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        domain = self._domain_for_region(params, region)

        generator_params = XPanelParams(
            bar_width_mm=node.bar_width_mm,
            depth_mm=node.depth_mm,
        )

        shape_id_prefix = self._next_shape_id("x_panel")
        try:
            generated_items = x_panel_generator(
                domain,
                generator_params,
                allow_empty=True,
                shape_id_prefix=shape_id_prefix,
            )
            items.extend(generated_items)
        except GeneratorSkipError:
            pass

    def _handle_radial_pocket_gen(
        self,
        node: RadialPocketGen,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        domain = self._domain_for_region(params, region)

        generator_params = RadialPocketParams(
            rays=node.rays,
            depth_mm=node.depth_mm,
            bar_width_mm=node.bar_width_mm,
            shape=node.shape,  # type: ignore[arg-type]
            center_shape=node.center_shape,
            center_size_mm=node.center_size_mm,
            start_angle_deg=node.start_angle_deg,
            end_angle_deg=node.end_angle_deg,
            radius_mm=node.radius_mm,
        )

        shape_id_prefix = self._next_shape_id("radial_pocket")
        try:
            generated_items = radial_pocket_generator(
                domain,
                generator_params,
                allow_empty=True,
                shape_id_prefix=shape_id_prefix,
            )
            items.extend(
                replace(item, feature=replace(item.feature, tool_name=node.tool_name))
                if item.feature is not None
                else item
                for item in generated_items
            )
        except GeneratorSkipError:
            pass

    def _handle_radial_tick_gen(
        self,
        node: RadialTickGen,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        domain = self._domain_for_region(params, region)

        generator_params = RadialTickParams(
            rays=node.rays,
            depth_mm=node.depth_mm,
            minor_subdivisions=node.minor_subdivisions,
            tick_length_mm=node.tick_length_mm,
            minor_tick_length_mm=node.minor_tick_length_mm,
            inward=node.inward,
            labels=node.labels,
            label_list=node.label_list,
            label_height_mm=node.label_height_mm,
            start_angle_deg=node.start_angle_deg,
            end_angle_deg=node.end_angle_deg,
            radius_mm=node.radius_mm,
        )

        shape_id_prefix = self._next_shape_id("radial_tick")
        try:
            generated_items = radial_tick_generator(
                domain,
                generator_params,
                allow_empty=True,
                shape_id_prefix=shape_id_prefix,
            )
            items.extend(generated_items)
        except GeneratorSkipError:
            pass

    def _resolve_svg_path_data(self, svg_path: str, node_label: str) -> str:
        if not svg_path.lower().endswith(".svg"):
            return svg_path
        if not self.ast.source_dir:
            raise ValueError(f"{node_label} references file '{svg_path}' but no source directory is available.")
        file_path = os.path.join(self.ast.source_dir, svg_path)
        try:
            return extract_path_data(file_path)
        except FileNotFoundError:
            raise ValueError(f"{node_label}: SVG file not found: {file_path}") from None

    def _handle_radial_svg_gen(
        self,
        node: RadialSvgGen,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        domain = self._domain_for_region(params, region)
        svg_path_data = self._resolve_svg_path_data(node.svg_path, "Radial SVG")

        generator_params = RadialSvgParams(
            rays=node.rays,
            depth_mm=node.depth_mm,
            svg_path=svg_path_data,
            feature_type=node.feature_type,  # type: ignore[arg-type]
            scale_mode=node.scale_mode,  # type: ignore[arg-type]
            svg_unit_mm=node.svg_unit_mm,
            rotate_element=node.rotate_element,
            start_angle_deg=node.start_angle_deg,
            end_angle_deg=node.end_angle_deg,
            radius_mm=node.radius_mm,
            stamp_size_mm=node.stamp_size_mm,
        )

        shape_id_prefix = self._next_shape_id("radial_svg")
        try:
            generated_items = radial_svg_generator(
                domain,
                generator_params,
                allow_empty=True,
                shape_id_prefix=shape_id_prefix,
            )
            items.extend(generated_items)
        except GeneratorSkipError:
            pass

    def _handle_radial_label_gen(
        self,
        node: RadialLabelGen,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        domain = self._domain_for_region(params, region)

        generator_params = RadialLabelParams(
            rays=node.rays,
            depth_mm=node.depth_mm,
            values=node.values,
            label_height_mm=node.label_height_mm,
            start_angle_deg=node.start_angle_deg,
            end_angle_deg=node.end_angle_deg,
            radius_mm=node.radius_mm,
        )

        shape_id_prefix = self._next_shape_id("radial_label")
        try:
            generated_items = radial_label_generator(
                domain,
                generator_params,
                allow_empty=True,
                shape_id_prefix=shape_id_prefix,
            )
            items.extend(generated_items)
        except GeneratorSkipError:
            pass

    def _handle_phyllotaxis_hole_gen(
        self,
        node: PhyllotaxisHoleGen,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        domain = self._domain_for_region(params, region)

        generator_params = PhyllotaxisHoleParams(
            count=node.count,
            spacing_mm=node.spacing_mm,
            diameter_mm=node.diameter_mm,
            depth_mm=node.depth_mm,  # type: ignore[arg-type]
            angle_deg=node.angle_deg,
        )

        shape_id_prefix = self._next_shape_id("phyllotaxis_hole")
        try:
            generated_items = phyllotaxis_hole_generator(
                domain,
                generator_params,
                allow_empty=True,
                shape_id_prefix=shape_id_prefix,
            )
            items.extend(
                replace(item, feature=replace(item.feature, tool_name=node.tool_name))
                if item.feature is not None
                else item
                for item in generated_items
            )
        except GeneratorSkipError:
            pass

    def _handle_phyllotaxis_pocket_gen(
        self,
        node: PhyllotaxisPocketGen,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        domain = self._domain_for_region(params, region)

        generator_params = PhyllotaxisPocketParams(
            count=node.count,
            spacing_mm=node.spacing_mm,
            diameter_mm=node.diameter_mm,
            depth_mm=node.depth_mm,
            angle_deg=node.angle_deg,
            scale_with_radius=node.scale_with_radius,
            min_size_mm=node.min_size_mm,
        )

        shape_id_prefix = self._next_shape_id("phyllotaxis_pocket")
        try:
            generated_items = phyllotaxis_pocket_generator(
                domain,
                generator_params,
                allow_empty=True,
                shape_id_prefix=shape_id_prefix,
            )
            items.extend(
                replace(item, feature=replace(item.feature, tool_name=node.tool_name))
                if item.feature is not None
                else item
                for item in generated_items
            )
        except GeneratorSkipError:
            pass

    def _handle_phyllotaxis_svg_gen(
        self,
        node: PhyllotaxisSvgGen,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        domain = self._domain_for_region(params, region)

        generator_params = PhyllotaxisSvgParams(
            count=node.count,
            spacing_mm=node.spacing_mm,
            svg_path=self._resolve_svg_path_data(node.svg_path, "Phyllotaxis SVG"),
            size_mm=node.size_mm,
            depth_mm=node.depth_mm,
            angle_deg=node.angle_deg,
            scale_with_radius=node.scale_with_radius,
            min_size_mm=node.min_size_mm,
            feature_type=node.feature_type,  # type: ignore[arg-type]
            rotate_element=node.rotate_element,
        )

        shape_id_prefix = self._next_shape_id("phyllotaxis_svg")
        try:
            generated_items = phyllotaxis_svg_generator(
                domain,
                generator_params,
                allow_empty=True,
                shape_id_prefix=shape_id_prefix,
            )
            items.extend(generated_items)
        except GeneratorSkipError:
            pass

    def _handle_hole_grid_gen(
        self,
        node: HoleGridGen,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        domain = self._domain_for_region(params, region)

        generator_params = HoleGridParams(
            spacing_mm=node.spacing_mm,
            diameter_mm=node.diameter_mm,
            depth_mm=node.depth,  # type: ignore[arg-type]
            pattern=node.pattern,  # type: ignore[arg-type]
            inset_mm=node.inset_mm,
            align=node.align,  # type: ignore[arg-type]
        )

        shape_id_prefix = self._next_shape_id("hole")
        try:
            generated_items = hole_grid_generator(
                domain,
                generator_params,
                allow_empty=True,
                shape_id_prefix=shape_id_prefix,
            )
            items.extend(generated_items)
        except GeneratorSkipError:
            pass

    def _handle_waste_cuts(
        self,
        node: WasteCuts,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        from nesting.waste_decomposition import PartBounds, WasteStrategy, compute_waste_rectangles

        working_width = self.ast.sheet.working_width_mm
        working_height = self.ast.sheet.working_height_mm

        tool_diameter = self._profile_diameter_mm
        held = node.tab_count > 0 or any(
            item.feature is not None and ((item.feature.tab_count or 0) > 0 or (item.feature.onion_skin_mm or 0) > 0)
            for item in items
        )
        clearance = tool_diameter * (2 if held else 1) + (node.margin_mm or 0.0)

        part_bounds = []
        for item in items:
            if item.kind == "shape" and item.geometry and item.placement:
                bounds = compute_shape_bounds_dict(
                    item.type,
                    item.geometry.data,
                    item.placement.center_xy_mm,
                )
                part_bounds.append(
                    PartBounds(
                        x=bounds["x_min"] - clearance,
                        y=bounds["y_min"] - clearance,
                        width=bounds["x_max"] - bounds["x_min"] + 2 * clearance,
                        height=bounds["y_max"] - bounds["y_min"] + 2 * clearance,
                    )
                )

        strategy = WasteStrategy.LARGEST if node.strategy == "largest" else WasteStrategy.SIMPLE

        waste_rects = compute_waste_rectangles(
            sheet_width=working_width,
            sheet_height=working_height,
            margin=tool_diameter,
            parts=part_bounds,
            min_width=node.min_width_mm,
            min_height=node.min_height_mm,
            strategy=strategy,
            tool_clearance=clearance,
        )

        for i, wrect in enumerate(waste_rects):
            waste_item = Item(
                kind="shape",
                type="Rect",
                geometry=Geometry(
                    data={
                        "w_mm": wrect.width,
                        "h_mm": wrect.height,
                    }
                ),
                placement=Placement(center_xy_mm=(wrect.center_x, wrect.center_y)),
                feature=Feature(
                    type="profile",
                    depth_mm=0.0,
                    side="outside",
                    is_through=True,
                    tab_count=node.tab_count,
                    tab_height_mm=node.tab_height_mm,
                ),
                shape_id=self._next_shape_id(f"waste_{i}"),
            )
            items.append(waste_item)

    def _handle_wave_gen(
        self,
        node: WaveGen,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        domain = self._domain_for_region(params, region)

        generator_params = WaveParams(
            amplitude_mm=node.amplitude_mm,
            wavelength_mm=node.wavelength_mm,
            depth_mm=node.depth_mm,
            spacing_mm=node.spacing_mm,
            wave_count=node.wave_count,
            direction_rad=math.radians(node.direction_deg),
            phase_rad=math.radians(node.phase_deg),
        )

        shape_id_prefix = self._next_shape_id("wave")
        try:
            generated_items = wave_generator(
                domain,
                generator_params,
                allow_empty=True,
                shape_id_prefix=shape_id_prefix,
            )
            items.extend(generated_items)
        except GeneratorSkipError:
            pass

    def _handle_repeat(
        self,
        node: Repeat,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        transforms = repeat_transforms(node.count, Similarity(node.rotate_deg, node.scale, node.offset_mm))
        self._resolve_node(node.child, region, items, {**params, "repeat_transforms": transforms})

    def _resolve_curve(
        self,
        generator: CurveGenerator,
        generator_params: BaseParams,
        kind: str,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        domain = self._domain_for_region(params, region)
        shape_id_prefix = self._next_shape_id(kind)
        with suppress(GeneratorSkipError):
            items.extend(
                generator(
                    domain,
                    generator_params,
                    allow_empty=True,
                    shape_id_prefix=shape_id_prefix,
                    transforms=params.get("repeat_transforms"),
                    coordinates=self._work_coordinates,
                )
            )

    def _handle_rose_curve_gen(
        self,
        node: RoseCurveGen,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        generator_params = RoseCurveParams(
            lobes=node.lobes,
            depth_mm=node.depth_mm,
            size_mm=node.size_mm,
            rotation_deg=node.rotation_deg,
            tolerance_mm=node.tolerance_mm,
            min_length_mm=node.min_length_mm,
        )

        self._resolve_curve(rose_curve_generator, generator_params, "rose", region, items, params)

    def _handle_spirograph_curve_gen(
        self,
        node: SpirographCurveGen,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        generator_params = SpirographCurveParams(
            layers=tuple(
                SpirographLayerParams(
                    points=layer.points,
                    step=layer.step,
                    pens=_spirograph_pens(layer),
                    mode=layer.mode,  # type: ignore[arg-type]
                    rotation_deg=layer.rotation_deg,
                    rotation_step_deg=layer.rotation_step_deg,
                    depth_mm=layer.depth_mm,
                )
                for layer in node.layers
            ),
            depth_mm=node.depth_mm,
            size_mm=node.size_mm,
            rotation_deg=node.rotation_deg,
            tolerance_mm=node.tolerance_mm,
            min_length_mm=node.min_length_mm,
            max_cut_length_mm=node.max_cut_length_mm,
        )

        self._resolve_curve(spirograph_curve_generator, generator_params, "spirograph", region, items, params)

    def _handle_lissajous_curve_gen(
        self,
        node: LissajousCurveGen,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        generator_params = LissajousCurveParams(
            frequency_x=node.frequency_x,
            frequency_y=node.frequency_y,
            depth_mm=node.depth_mm,
            phase_deg=node.phase_deg,
            width_mm=node.width_mm,
            height_mm=node.height_mm,
            size_mm=node.size_mm,
            rotation_deg=node.rotation_deg,
            tolerance_mm=node.tolerance_mm,
            min_length_mm=node.min_length_mm,
        )

        self._resolve_curve(lissajous_curve_generator, generator_params, "lissajous", region, items, params)

    def _handle_superformula_curve_gen(
        self,
        node: SuperformulaCurveGen,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        generator_params = SuperformulaCurveParams(
            m=node.m,
            n1=node.n1,
            n2=node.n2,
            n3=node.n3,
            depth_mm=node.depth_mm,
            a=node.a,
            b=node.b,
            size_mm=node.size_mm,
            rotation_deg=node.rotation_deg,
            tolerance_mm=node.tolerance_mm,
            min_length_mm=node.min_length_mm,
        )

        self._resolve_curve(superformula_curve_generator, generator_params, "superformula", region, items, params)

    def _handle_harmonograph_curve_gen(
        self,
        node: HarmonographCurveGen,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        generator_params = HarmonographCurveParams(
            cycles=node.cycles,
            pendulums=tuple(
                HarmonographPendulumParams(
                    axis=pendulum.axis,  # type: ignore[arg-type]
                    amplitude_mm=pendulum.amplitude_mm,
                    frequency=pendulum.frequency,
                    phase_deg=pendulum.phase_deg,
                    damping=pendulum.damping,
                )
                for pendulum in node.pendulums
            ),
            depth_mm=node.depth_mm,
            size_mm=node.size_mm,
            rotation_deg=node.rotation_deg,
            tolerance_mm=node.tolerance_mm,
            min_length_mm=node.min_length_mm,
        )

        self._resolve_curve(harmonograph_curve_generator, generator_params, "harmonograph", region, items, params)

    def _handle_fluting_gen(
        self,
        node: FlutingGen,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        domain = self._domain_for_region(params, region)

        generator_params = FlutingParams(
            spacing_mm=node.spacing_mm,
            depth_mm=node.depth_mm,
            ramp_mm=node.ramp_mm,
            angle_deg=node.angle_deg,
            inset_mm=node.inset_mm,
        )

        shape_id_prefix = self._next_shape_id("fluting")
        try:
            generated_items = fluting_generator(
                domain,
                generator_params,
                allow_empty=True,
                shape_id_prefix=shape_id_prefix,
            )
            items.extend(generated_items)
        except GeneratorSkipError:
            pass

    def _handle_lines_gen(
        self,
        node: LinesGen,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        domain = self._domain_for_region(params, region)

        generator_params = LinePatternParams(
            angle_deg=node.angle_deg,
            spacing_mm=node.spacing_mm,
            line_width_mm=node.line_width_mm,
            depth_mm=node.depth_mm,
        )

        shape_id_prefix = self._next_shape_id("lines")
        try:
            generated_items = line_pattern_generator(
                domain,
                generator_params,
                allow_empty=True,
                shape_id_prefix=shape_id_prefix,
            )
            items.extend(generated_items)
        except GeneratorSkipError:
            pass

    def _handle_concentric_border_gen(
        self,
        node: ConcentricBorderGen,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        domain = self._domain_for_region(params, region)

        generator_params = ConcentricBorderParams(
            insets_mm=_concentric_insets(node),
            depth_mm=node.depth_mm,
            groove_width_mm=node.groove_width_mm,
            join_style=node.join,  # type: ignore[arg-type]
            mode=node.mode,  # type: ignore[arg-type]
        )

        shape_id_prefix = self._next_shape_id("border")
        try:
            generated_items = concentric_border_generator(
                domain,
                generator_params,
                allow_empty=True,
                shape_id_prefix=shape_id_prefix,
            )
            items.extend(generated_items)
        except GeneratorSkipError:
            pass

    def _handle_voronoi_gen(
        self,
        node: VoronoiGen,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        domain = self._domain_for_region(params, region)

        generator_params = VoronoiParams(
            depth_mm=node.depth_mm,
            seed_count=node.seed_count,
            points=node.points,
            seed=node.seed,
            min_spacing_mm=node.min_spacing_mm,
            margin_mm=node.margin_mm,
            mode=node.mode,
            line_width_mm=node.line_width_mm,
            cell_inset_mm=node.cell_inset_mm,
            min_length_mm=node.min_length_mm,
            rest=node.rest,
        )

        shape_id_prefix = self._next_shape_id("voronoi")
        try:
            generated_items = voronoi_generator(
                domain,
                generator_params,
                allow_empty=True,
                shape_id_prefix=shape_id_prefix,
            )
            items.extend(generated_items)
        except GeneratorSkipError:
            pass

    def _handle_string_art_gen(
        self,
        node: StringArtGen,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        domain = self._domain_for_region(params, region)

        generator_params = StringArtParams(
            anchors=node.anchors,
            rule=node.rule,  # type: ignore[arg-type]
            depth_mm=node.depth_mm,
            factor=node.factor,
            step=node.step,
            phase_deg=node.phase_deg,
            min_length_mm=node.min_length_mm,
        )

        shape_id_prefix = self._next_shape_id("string_art")
        try:
            generated_items = string_art_generator(
                domain,
                generator_params,
                allow_empty=True,
                shape_id_prefix=shape_id_prefix,
            )
            items.extend(generated_items)
        except GeneratorSkipError:
            pass

    def _handle_measurement_grid_gen(
        self,
        node: MeasurementGridGen,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        domain = self._domain_for_region(params, region)

        generator_params = MeasurementGridParams(
            unit=node.unit,  # type: ignore[arg-type]
            minor_spacing_mm=node.minor_spacing_mm,
            major_spacing_mm=node.major_spacing_mm,
            minor_length_mm=node.minor_length_mm,
            major_length_mm=node.major_length_mm,
            depth_mm=node.depth_mm,
            minor_ticks=node.minor_ticks,
            labels=node.labels,
            label_height_mm=node.label_height_mm,
            label_offset_mm=node.label_offset_mm,
            label_interval=node.label_interval,
            label_start=node.label_start,
        )

        shape_id_prefix = self._next_shape_id("measurement_grid")
        try:
            generated_items = measurement_grid_generator(
                domain,
                generator_params,
                allow_empty=True,
                shape_id_prefix=shape_id_prefix,
            )
            items.extend(generated_items)
        except GeneratorSkipError:
            pass

    def _handle_measurement_edge_gen(
        self,
        node: MeasurementEdgeGen,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        domain = self._domain_for_region(params, region)

        generator_params = MeasurementEdgeParams(
            edges=node.edges,  # type: ignore[arg-type]
            unit=node.unit,  # type: ignore[arg-type]
            minor_spacing_mm=node.minor_spacing_mm,
            major_spacing_mm=node.major_spacing_mm,
            minor_length_mm=node.minor_length_mm,
            major_length_mm=node.major_length_mm,
            depth_mm=node.depth_mm,
            minor_ticks=node.minor_ticks,
            labels=node.labels,
            label_height_mm=node.label_height_mm,
            label_offset_mm=node.label_offset_mm,
            label_interval=node.label_interval,
            label_start=node.label_start,
        )

        shape_id_prefix = self._next_shape_id("measurement_edge")
        try:
            generated_items = measurement_edge_generator(
                domain,
                generator_params,
                allow_empty=True,
                shape_id_prefix=shape_id_prefix,
            )
            items.extend(generated_items)
        except GeneratorSkipError:
            pass

    def _handle_grid_lines_gen(
        self,
        node: GridLinesGen,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        domain = self._domain_for_region(params, region)

        generator_params = GridLinesParams(
            unit=node.unit,  # type: ignore[arg-type]
            spacing_mm=node.spacing_mm,
            minor_spacing_mm=node.minor_spacing_mm,
            depth_mm=node.depth_mm,
            minor_lines=node.minor_lines,
        )

        shape_id_prefix = self._next_shape_id("grid_lines")
        try:
            generated_items = grid_lines_generator(
                domain,
                generator_params,
                allow_empty=True,
                shape_id_prefix=shape_id_prefix,
            )
            items.extend(generated_items)
        except GeneratorSkipError:
            pass

    def _handle_engrave_text_gen(
        self,
        node: EngraveTextGen,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        shape_id_prefix = self._next_shape_id("engrave_text")
        try:
            generated_items = engrave_text_at_position(
                text=node.text,
                position=region.center,
                height_mm=node.height_mm,
                depth_mm=node.depth_mm,
                font=node.font,
                alignment=node.alignment,
                orientation=node.orientation,
                shape_id_prefix=shape_id_prefix,
            )
            items.extend(generated_items)
        except GeneratorSkipError:
            pass

    def _handle_heightfield_gen(
        self,
        node: HeightfieldGen,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        domain = self._domain_for_region(params, region)

        image_path = node.image_path
        if self.ast.source_dir and not os.path.isabs(image_path):
            image_path = os.path.join(self.ast.source_dir, image_path)

        tool_entries = tuple(
            HeightfieldToolEntryParams(
                tool=t.tool,
                role=t.role,
                stepover_frac=t.stepover_frac,
                stepdown_mm=t.stepdown_mm,
                angle_deg=t.angle_deg,
            )
            for t in node.tools
        )
        generator_params = HeightfieldParams(
            image_path=image_path,
            width_mm=node.width_mm,
            height_mm=node.height_mm,
            depth_mm=node.depth_mm,
            white_is_high=node.white_is_high,
            tools=tool_entries,
        )

        shape_id_prefix = self._next_shape_id("heightfield")
        try:
            generated_items = heightfield_generator(
                domain,
                generator_params,
                allow_empty=True,
                shape_id_prefix=shape_id_prefix,
            )
            items.extend(generated_items)
        except GeneratorSkipError:
            pass

    def _handle_svg_stamp_gen(
        self,
        node: SvgStampGen,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        domain = self._domain_for_region(params, region)

        svg_path_data = node.svg_path
        if svg_path_data.lower().endswith(".svg"):
            if not self.ast.source_dir:
                raise ValueError(
                    f"SvgStamp references file '{svg_path_data}' but no source directory is available. "
                    "Use inline SVG path data or run from a PML file."
                )
            file_path = os.path.join(self.ast.source_dir, svg_path_data)
            try:
                svg_path_data = extract_path_data(file_path)
            except FileNotFoundError:
                raise ValueError(f"SvgStamp: SVG file not found: {file_path}") from None

        is_through = node.depth == "through"
        depth_mm = self.ast.sheet.thickness_mm if is_through else float(node.depth)

        transforms = params.get("repeat_transforms")
        if transforms is not None:
            thickness_mm = self.ast.sheet.thickness_mm
            if not 0 <= depth_mm < thickness_mm or round_position(depth_mm) >= thickness_mm:
                raise ValueError(
                    "Repeat SvgStamp child depth must be finite and less than the sheet thickness after G-code rounding"
                )

        generator_params = SVGPathParams(
            svg_path=svg_path_data,
            depth_mm=depth_mm,
            feature_type=node.feature_type,  # type: ignore[arg-type]
            scale_mode=node.scale_mode,  # type: ignore[arg-type]
            svg_unit_mm=node.svg_unit_mm,
            center=node.center,
            invert_y=node.invert_y,
            is_through=is_through,
        )

        try:
            generated_items = svg_stamp_generator(
                domain,
                generator_params,
                allow_empty=True,
                shape_id_prefix=self._next_shape_id("svg") if transforms is not None else "svg",
                transforms=transforms,
                coordinates=self._work_coordinates,
            )
            items.extend(generated_items)
        except GeneratorSkipError:
            pass

    def _handle_split_horizontal(
        self,
        node: SplitHorizontal,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        n = node.n
        gap_mm = node.gap_mm

        if n < 1:
            raise ValueError(f"split_horizontal: n must be at least 1, got {n}")
        if gap_mm < 0:
            raise ValueError(f"split_horizontal: gap cannot be negative, got {gap_mm}mm")

        total_gap = gap_mm * (n - 1)
        available_height = region.height - total_gap
        if available_height <= 0:
            raise ValueError(
                f"split_horizontal: gap {gap_mm}mm x {n - 1} = {total_gap}mm exceeds region height {region.height}mm"
            )
        cell_height = available_height / n

        child_params = {k: v for k, v in params.items() if k not in ("domain", "domain_center")}
        num_children = len(node.children)
        for i in range(n):
            y_min = region.y_min + i * (cell_height + gap_mm)
            y_max = y_min + cell_height
            cell_region = ResolvedRegion(
                x_min=region.x_min,
                y_min=y_min,
                x_max=region.x_max,
                y_max=y_max,
            )

            if num_children == n:
                self._resolve_node(node.children[i], cell_region, items, child_params)
            else:
                for child in node.children:
                    self._resolve_node(child, cell_region, items, child_params)

    def _handle_split_vertical(
        self,
        node: SplitVertical,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        n = node.n
        gap_mm = node.gap_mm

        if n < 1:
            raise ValueError(f"split_vertical: n must be at least 1, got {n}")
        if gap_mm < 0:
            raise ValueError(f"split_vertical: gap cannot be negative, got {gap_mm}mm")

        total_gap = gap_mm * (n - 1)
        available_width = region.width - total_gap
        if available_width <= 0:
            raise ValueError(
                f"split_vertical: gap {gap_mm}mm x {n - 1} = {total_gap}mm exceeds region width {region.width}mm"
            )
        cell_width = available_width / n

        child_params = {k: v for k, v in params.items() if k not in ("domain", "domain_center")}
        num_children = len(node.children)
        for i in range(n):
            x_min = region.x_min + i * (cell_width + gap_mm)
            x_max = x_min + cell_width
            cell_region = ResolvedRegion(
                x_min=x_min,
                y_min=region.y_min,
                x_max=x_max,
                y_max=region.y_max,
            )

            if num_children == n:
                self._resolve_node(node.children[i], cell_region, items, child_params)
            else:
                for child in node.children:
                    self._resolve_node(child, cell_region, items, child_params)

    def _handle_split_grid(
        self,
        node: SplitGrid,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        rows = node.rows
        cols = node.cols
        gap_mm = node.gap_mm

        if rows < 1:
            raise ValueError(f"split_grid: rows must be at least 1, got {rows}")
        if cols < 1:
            raise ValueError(f"split_grid: cols must be at least 1, got {cols}")
        if gap_mm < 0:
            raise ValueError(f"split_grid: gap cannot be negative, got {gap_mm}mm")

        total_h_gap = gap_mm * (cols - 1)
        total_v_gap = gap_mm * (rows - 1)
        available_width = region.width - total_h_gap
        available_height = region.height - total_v_gap

        if available_width <= 0:
            raise ValueError(
                f"split_grid: horizontal gap {gap_mm}mm x {cols - 1} = {total_h_gap}mm exceeds "
                f"region width {region.width}mm"
            )
        if available_height <= 0:
            raise ValueError(
                f"split_grid: vertical gap {gap_mm}mm x {rows - 1} = {total_v_gap}mm exceeds "
                f"region height {region.height}mm"
            )

        cell_width = available_width / cols
        cell_height = available_height / rows

        child_params = {k: v for k, v in params.items() if k not in ("domain", "domain_center")}
        for row in range(rows):
            for col in range(cols):
                x_min = region.x_min + col * (cell_width + gap_mm)
                y_min = region.y_min + row * (cell_height + gap_mm)
                cell_region = ResolvedRegion(
                    x_min=x_min,
                    y_min=y_min,
                    x_max=x_min + cell_width,
                    y_max=y_min + cell_height,
                )

                for child in node.children:
                    self._resolve_node(child, cell_region, items, child_params)

    def _handle_split_horizontal_gaps(
        self,
        node: SplitHorizontalGaps,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        n = node.n
        gap_mm = node.gap_mm

        if n < 1:
            raise ValueError(f"split_horizontal_gaps: n must be at least 1, got {n}")
        if gap_mm <= 0:
            raise ValueError(f"split_horizontal_gaps: gap must be positive, got {gap_mm}mm")

        total_gap_space = n * gap_mm
        if total_gap_space >= region.height:
            raise ValueError(
                f"split_horizontal_gaps: {n} gaps x {gap_mm}mm = {total_gap_space}mm "
                f"exceeds region height {region.height}mm"
            )

        remaining_height = region.height - total_gap_space
        slat_height = remaining_height / (n + 1)

        child_params = {k: v for k, v in params.items() if k not in ("domain", "domain_center")}
        for i in range(n):
            gap_y_min = region.y_min + (i + 1) * slat_height + i * gap_mm
            gap_y_max = gap_y_min + gap_mm

            gap_region = ResolvedRegion(
                x_min=region.x_min,
                y_min=gap_y_min,
                x_max=region.x_max,
                y_max=gap_y_max,
            )

            for child in node.children:
                self._resolve_node(child, gap_region, items, child_params)

    def _handle_at_position(
        self,
        node: AtPosition,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        if node.child is None:
            return

        width = node.width_mm if node.width_mm is not None else region.width
        height = node.height_mm if node.height_mm is not None else region.height

        child_region = ResolvedRegion(
            x_min=node.x_mm - width / 2,
            y_min=node.y_mm - height / 2,
            x_max=node.x_mm + width / 2,
            y_max=node.y_mm + height / 2,
        )

        child_params = {k: v for k, v in params.items() if k not in ("domain", "domain_center")}
        self._resolve_node(node.child, child_region, items, child_params)

    def _dispatch_children_in_domain(
        self,
        domain: Domain,
        children: tuple[Any, ...],
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        bounds = domain.bounds
        region = ResolvedRegion(
            x_min=bounds.x_min,
            y_min=bounds.y_min,
            x_max=bounds.x_max,
            y_max=bounds.y_max,
        )

        child_params = {
            **params,
            "domain": domain,
            "domain_center": region.center,
        }
        for child in children:
            self._resolve_node(child, region, items, child_params)

    def _handle_shell_gen(
        self,
        node: ShellGen,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        if node.wall_mm <= 0:
            raise ValueError(f"Shell: wall must be positive, got {node.wall_mm}")
        if node.interior not in ("profile", "pocket"):
            raise ValueError(f"Shell: interior must be 'profile' or 'pocket', got '{node.interior}'")
        if node.interior == "pocket":
            if node.depth == "through":
                raise ValueError("Shell: interior=pocket requires numeric depth, not 'through'")
            if not isinstance(node.depth, (int, float)) or node.depth <= 0:
                raise ValueError(f"Shell: pocket depth must be positive, got {node.depth}")
        for child in node.children:
            if isinstance(child, ShellGen):
                raise ValueError("Shell: nested Shell is not supported")

        domain = params.get("domain")
        if not domain:
            domain = Domain.from_rectangle(region.width, region.height, center=region.center)

        inner_multi = domain.inset(node.wall_mm)
        if inner_multi.is_empty:
            bounds = domain.bounds
            raise GeneratorSkipError(
                f"Shell: wall {node.wall_mm}mm exceeds shape capacity. "
                f"Domain bounds: {bounds.width:.1f}mm x {bounds.height:.1f}mm"
            )
        if len(inner_multi.domains) != 1:
            raise GeneratorSkipError(
                f"Shell: wall inset produced {len(inner_multi.domains)} disjoint regions. "
                f"Concave shapes with thick walls may split — reduce wall thickness or simplify shape."
            )

        inner_domain = inner_multi.domains[0]
        inner_center = inner_domain.centroid
        cx, cy = inner_center
        inner_relative = [[pt[0] - cx, pt[1] - cy] for pt in inner_domain.outer_boundary]
        inner_holes = [[[pt[0] - cx, pt[1] - cy] for pt in hole] for hole in inner_domain.inner_boundaries]

        if node.interior == "profile":
            depth_value = node.depth
            is_through = depth_value == "through"
            depth_mm = 0.0 if is_through else float(depth_value)
            interior_item = Item(
                kind="shape",
                type="Polygon",
                geometry=Geometry(data={"points": inner_relative, "holes": inner_holes}),
                placement=Placement(center_xy_mm=inner_center),
                feature=Feature(
                    type="profile",
                    depth_mm=depth_mm,
                    side="inside",
                    is_through=is_through,
                ),
                shape_id=self._next_shape_id("shell_interior"),
            )
        else:
            interior_item = Item(
                kind="shape",
                type="Polygon",
                geometry=Geometry(data={"points": inner_relative, "holes": inner_holes}),
                placement=Placement(center_xy_mm=inner_center),
                feature=Feature(
                    type="pocket",
                    depth_mm=float(node.depth),
                ),
                shape_id=self._next_shape_id("shell_interior"),
            )
        items.append(interior_item)

        ring_domains = domain.subtract(inner_domain)
        for ring_domain in ring_domains:
            self._dispatch_children_in_domain(ring_domain, node.children, items, params)

    def _handle_subtract(
        self,
        node: Subtract,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        inner_inset = node.inner_inset_mm

        outer = Domain.from_rectangle(region.width, region.height, center=region.center)
        inner = outer.inset(inner_inset).domains[0]
        ring_domains = outer.subtract(inner)

        for ring_domain in ring_domains:
            self._dispatch_children_in_domain(ring_domain, node.children, items, params)

    def _handle_arch(
        self,
        node: Arch,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        arch_domain = Domain.from_arch(node.width_mm, node.height_mm, node.radius_mm, center=region.center)
        bounds = arch_domain.bounds
        arch_region = ResolvedRegion(
            x_min=bounds.x_min,
            y_min=bounds.y_min,
            x_max=bounds.x_max,
            y_max=bounds.y_max,
        )

        cx, cy = arch_region.center
        relative_points = [[pt[0] - cx, pt[1] - cy] for pt in arch_domain.outer_boundary]

        if node.feature is not None:
            arch_item = Item(
                kind="shape",
                type="Polygon",
                geometry=Geometry(data={"points": relative_points, "holes": []}),
                placement=Placement(center_xy_mm=arch_region.center),
                feature=node.feature,
                shape_id=node.id or self._next_shape_id("arch"),
                label=node.label if node.label else node.id,
            )
            items.append(arch_item)

        child_params = {**params, "domain": arch_domain, "domain_center": arch_region.center}
        for child in node.children:
            if isinstance(child, Frame):
                if child.rail_height_mm is not None and child.rail_height_mm != child.width_mm:
                    raise ResolutionAssertionError(
                        f"Arch Frame: rail_height must match width {child.width_mm}mm, got {child.rail_height_mm}mm"
                    )
                inset = arch_domain.inset(child.width_mm)
                if len(inset.domains) != 1:
                    raise ResolutionAssertionError(
                        f"Arch Frame: width {child.width_mm}mm leaves {len(inset.domains)} regions; "
                        "expected one connected inset arch"
                    )
                self._dispatch_children_in_domain(inset.domains[0], child.children, items, params)
            else:
                self._resolve_node(child, arch_region, items, child_params)

    def _handle_polygon(
        self,
        node: Polygon,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        abs_points = list(node.points)

        xs = [p[0] for p in abs_points]
        ys = [p[1] for p in abs_points]
        bounds_center = ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2)

        cx, cy = bounds_center
        relative_points = [[pt[0] - cx, pt[1] - cy] for pt in abs_points]

        if node.feature is not None or params.get("zone_geometry", False):
            polygon_item = Item(
                kind="shape",
                type="Polygon",
                geometry=Geometry(data={"points": relative_points, "holes": []}),
                placement=Placement(center_xy_mm=bounds_center),
                feature=node.feature,
                shape_id=node.id or self._next_shape_id("polygon"),
                label=node.label if node.label else node.id,
            )
            items.append(polygon_item)

        polygon_region = ResolvedRegion(
            x_min=min(xs),
            y_min=min(ys),
            x_max=max(xs),
            y_max=max(ys),
        )

        domain = Domain.from_polygon(abs_points)
        child_params = {**params, "domain": domain, "domain_center": bounds_center}
        for child in node.children:
            self._resolve_node(child, polygon_region, items, child_params)

    def _handle_triangle(
        self,
        node: Triangle,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        cx, cy = region.center
        half_base = node.base_mm / 2
        half_height = node.height_mm / 2

        triangle_center = (cx, cy)

        relative_points = [
            (-half_base, -half_height),
            (half_base, -half_height),
            (0, half_height),
        ]

        if node.feature is not None or params.get("zone_geometry", False):
            triangle_item = Item(
                kind="shape",
                type="Polygon",
                geometry=Geometry(data={"points": relative_points, "holes": []}),
                placement=Placement(center_xy_mm=triangle_center),
                feature=node.feature,
                shape_id=node.id or self._next_shape_id("triangle"),
                label=node.label if node.label else node.id,
            )
            items.append(triangle_item)

        triangle_region = ResolvedRegion(
            x_min=cx - half_base,
            y_min=cy - half_height,
            x_max=cx + half_base,
            y_max=cy + half_height,
        )

        abs_points = [(cx + rx, cy + ry) for rx, ry in relative_points]
        domain = Domain.from_polygon(abs_points)
        child_params = {**params, "domain": domain, "domain_center": triangle_center}
        for child in node.children:
            self._resolve_node(child, triangle_region, items, child_params)

    def _handle_ellipse(
        self,
        node: Ellipse,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        from core.geometry import ellipse_points

        cx, cy = region.center

        if node.rx_mm is not None and node.ry_mm is not None:
            rx = node.rx_mm
            ry = node.ry_mm
        else:
            rx = region.width / 2
            ry = region.height / 2

        ellipse_center = (cx, cy)
        relative_points = ellipse_points(0.0, 0.0, rx, ry)

        if node.feature is not None:
            ellipse_item = Item(
                kind="shape",
                type="Polygon",
                geometry=Geometry(data={"points": relative_points, "holes": []}),
                placement=Placement(center_xy_mm=ellipse_center),
                feature=node.feature,
                shape_id=node.id or self._next_shape_id("ellipse"),
                label=node.label if node.label else node.id,
            )
            items.append(ellipse_item)

        ellipse_region = ResolvedRegion(
            x_min=cx - rx,
            y_min=cy - ry,
            x_max=cx + rx,
            y_max=cy + ry,
        )

        abs_points = [(cx + px, cy + py) for px, py in relative_points]
        domain = Domain.from_polygon(abs_points)
        child_params = {**params, "domain": domain, "domain_center": ellipse_center}
        for child in node.children:
            self._resolve_node(child, ellipse_region, items, child_params)

    def _build_joinery_from_config(
        self,
        config: str | Any,
        default_finger_width: float | None,
        default_finger_count: int | None,
        default_clearance: float,
        *,
        default_dado_depth: float | None = None,
    ):
        from layout_ast.compositional import InterfaceConfig
        from layout_ast.layout import DogboneSpec

        if config is None:
            return None
        if config == "none":
            return "none"

        if isinstance(config, str):
            joinery_name = config.lower()
        elif isinstance(config, InterfaceConfig):
            joinery_name = config.joinery.lower()
        else:
            joinery_name = "butt"

        dogbone_resolved: DogboneSpec | None = DogboneSpec()
        if isinstance(config, InterfaceConfig):
            if config.dogbone is False:
                dogbone_resolved = None
            elif config.dogbone is True or config.dogbone is None:
                dogbone_resolved = DogboneSpec()
            elif isinstance(config.dogbone, DogboneSpec):
                dogbone_resolved = config.dogbone

        if joinery_name == "finger":
            if isinstance(config, InterfaceConfig):
                return Finger(
                    width_mm=config.finger_width_mm or default_finger_width,
                    count=config.finger_count or default_finger_count,
                    clearance_mm=config.clearance_mm or default_clearance,
                    dogbone=dogbone_resolved,
                )
            return Finger(
                width_mm=default_finger_width,
                count=default_finger_count,
                clearance_mm=default_clearance,
            )
        elif joinery_name == "captured" or joinery_name == "dado":
            if isinstance(config, InterfaceConfig):
                return Captured(
                    dado_depth_mm=config.dado_depth_mm if config.dado_depth_mm is not None else default_dado_depth,
                    inset_mm=config.inset_mm,
                    receiving=config.receiving,  # type: ignore[arg-type]
                    dogbone=dogbone_resolved,
                )
            return Captured(dado_depth_mm=default_dado_depth)
        elif joinery_name == "half_lap":
            if isinstance(config, InterfaceConfig):
                return HalfLap(dogbone=dogbone_resolved)
            return HalfLap()
        else:
            return Butt()

    def _handle_assembly(
        self,
        node: AssemblyDecl,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        gap = self._layout_gap(node.layout_gap_mm)
        assembly = self._build_assembly(node)
        panel_specs = assembly.resolve()

        edge_clearance = self._layout_edge_clearance(node.layout_gap_mm)

        items.extend(
            self._panels_to_items(
                self._row_wrap_positions(
                    panel_specs,
                    region,
                    gap_mm=gap,
                    edge_clearance_mm=edge_clearance,
                ),
                show_labels=node.show_labels,
                show_edge_colors=node.show_edge_colors,
            )
        )

    def _build_assembly(self, node: AssemblyDecl) -> Any:
        from layout_ast.compositional import InterfaceConfig

        assembly_type = node.type

        default_finger_width = node.finger_width_mm or 12.0
        default_finger_count = node.finger_count
        default_clearance = node.clearance_mm

        side_joinery = self._build_joinery_from_config(
            node.joinery,
            default_finger_width,
            default_finger_count,
            default_clearance,
        )

        top_joinery = self._build_joinery_from_config(
            node.top,
            default_finger_width,
            default_finger_count,
            default_clearance,
        )

        bottom_joinery = self._build_joinery_from_config(
            node.bottom,
            default_finger_width,
            default_finger_count,
            default_clearance,
        )

        if assembly_type == "box":
            box_perimeter_joinery_raw = self._build_joinery_from_config(
                node.perimeter_joinery,
                default_finger_width,
                default_finger_count,
                default_clearance,
            )
            box_perimeter_joinery = None if box_perimeter_joinery_raw == "none" else box_perimeter_joinery_raw
            return box(
                width=node.width_mm,
                length=node.depth_mm,
                height=node.height_mm,
                thickness=node.thickness_mm,
                side_joinery=side_joinery or Finger(),
                perimeter_joinery=box_perimeter_joinery,
                top=top_joinery,
                bottom=bottom_joinery,
            )
        elif assembly_type == "carcass":
            if node.vertical_partitions != 0:
                raise ResolutionAssertionError(
                    f"Carcass vertical_partitions is not implemented; got {node.vertical_partitions}. "
                    "Partition-to-shelf interfaces must be defined before these panels can be generated."
                )
            perimeter_joinery_raw = self._build_joinery_from_config(
                node.perimeter_joinery,
                default_finger_width,
                default_finger_count,
                default_clearance,
            )
            perimeter_joinery = None if perimeter_joinery_raw == "none" else perimeter_joinery_raw

            shelf_joinery_raw = self._build_joinery_from_config(
                node.shelf_joinery,
                default_finger_width,
                default_finger_count,
                default_clearance,
                default_dado_depth=node.shelf_dado_depth_mm,
            )
            shelf_joinery = Butt() if shelf_joinery_raw == "none" else (shelf_joinery_raw or Captured())

            partition_joinery_raw = self._build_joinery_from_config(
                node.partition_joinery,
                default_finger_width,
                default_finger_count,
                default_clearance,
                default_dado_depth=node.partition_dado_depth_mm,
            )
            partition_joinery = Butt() if partition_joinery_raw == "none" else (partition_joinery_raw or Captured())

            back_joinery = self._build_joinery_from_config(
                node.back,
                default_finger_width,
                default_finger_count,
                default_clearance,
            )

            return carcass(
                width=node.width_mm,
                length=node.depth_mm,
                height=node.height_mm,
                thickness=node.thickness_mm,
                side_joinery=side_joinery or Butt(),
                cap_style=node.cap_style,  # type: ignore[arg-type]
                perimeter_joinery=perimeter_joinery,
                top=top_joinery,
                bottom=bottom_joinery,
                back=back_joinery,
                back_thickness=node.back_thickness_mm,
                back_inset=node.back_inset_mm,
                fixed_shelves=node.fixed_shelves,
                shelf_joinery=shelf_joinery,
                shelf_back_support=node.shelf_back_support,
                toe_kick_height=node.toe_kick_height_mm,
                toe_kick_setback=node.toe_kick_depth_mm,
                toe_kick_style=node.toe_kick_style,  # type: ignore[arg-type]
                toe_kick_cover=node.toe_kick_cover,
            )
        elif assembly_type == "cubby":
            grid = node.grid or (2, 2)
            perimeter_joinery_raw = self._build_joinery_from_config(
                node.perimeter_joinery,
                default_finger_width,
                default_finger_count,
                default_clearance,
            )
            perimeter_joinery = Butt() if perimeter_joinery_raw == "none" else (perimeter_joinery_raw or Finger())

            shelf_joinery_raw = self._build_joinery_from_config(
                node.shelf_joinery,
                default_finger_width,
                default_finger_count,
                default_clearance,
                default_dado_depth=node.shelf_dado_depth_mm,
            )
            shelf_joinery = Butt() if shelf_joinery_raw == "none" else (shelf_joinery_raw or Captured())

            partition_joinery_raw = self._build_joinery_from_config(
                node.partition_joinery,
                default_finger_width,
                default_finger_count,
                default_clearance,
                default_dado_depth=node.partition_dado_depth_mm,
            )
            partition_joinery = Butt() if partition_joinery_raw == "none" else (partition_joinery_raw or Captured())

            internal_joinery_raw = self._build_joinery_from_config(
                node.internal_joinery,
                default_finger_width,
                default_finger_count,
                default_clearance,
            )
            internal_joinery = Butt() if internal_joinery_raw == "none" else (internal_joinery_raw or HalfLap())

            back_rabbet_width = node.back_thickness_mm or node.thickness_mm
            back_rabbet_depth = node.back_rabbet_depth_mm or (node.thickness_mm / 2)

            back_joinery = None
            back_config = node.back if node.back is not None else node.back_joinery
            if isinstance(back_config, InterfaceConfig):
                back_joinery = self._build_joinery_from_config(
                    back_config,
                    default_finger_width,
                    default_finger_count,
                    default_clearance,
                )
            elif isinstance(back_config, str) and back_config.lower() == "captured":
                back_joinery = Captured(
                    dado_depth_mm=back_rabbet_depth,
                    dado_width_mm=back_rabbet_width,
                )
            elif node.back_thickness_mm:
                back_joinery = (
                    self._build_joinery_from_config(
                        back_config,
                        default_finger_width,
                        default_finger_count,
                        default_clearance,
                    )
                    or Butt()
                )
            elif node.back_rabbet_depth_mm:
                back_joinery = Captured(
                    dado_depth_mm=back_rabbet_depth,
                    dado_width_mm=back_rabbet_width,
                )

            return cubby(
                width=node.width_mm,
                length=node.depth_mm,
                height=node.height_mm,
                thickness=node.thickness_mm,
                rows=grid[1],
                cols=grid[0],
                perimeter_joinery=perimeter_joinery,
                shelf_joinery=shelf_joinery,
                partition_joinery=partition_joinery,
                internal_joinery=internal_joinery,
                back=back_joinery,
                back_thickness=node.back_thickness_mm,
                back_inset=node.back_inset_mm,
                back_internal_support=node.back_internal_support,
            )
        else:
            raise ResolutionAssertionError(f"Unsupported assembly type: {assembly_type}")

    @staticmethod
    def _row_wrap_positions(
        panel_specs: list[PanelSpec],
        region: ResolvedRegion,
        *,
        gap_mm: float,
        edge_clearance_mm: float,
    ) -> list[tuple[PanelSpec, float, float]]:
        positions: list[tuple[PanelSpec, float, float]] = []
        x_cursor = region.x_min + edge_clearance_mm
        y_cursor = region.y_min + edge_clearance_mm
        row_height = 0.0
        x_max_with_clearance = region.x_max - edge_clearance_mm

        for spec in panel_specs:
            panel_width = spec.width_mm
            panel_height = spec.height_mm

            if x_cursor + panel_width > x_max_with_clearance:
                x_cursor = region.x_min + edge_clearance_mm
                y_cursor += row_height + gap_mm
                row_height = 0.0

            positions.append((spec, x_cursor, y_cursor))
            x_cursor += panel_width + gap_mm
            row_height = max(row_height, panel_height)

        return positions

    def _panels_to_items(  # noqa: C901 — panel layout dispatcher
        self,
        panel_positions: Sequence[tuple[PanelSpec, float, float]],
        *,
        show_labels: bool,
        show_edge_colors: bool,
    ) -> list[Item]:
        edge_name_map = {0: "bottom", 1: "right", 2: "top", 3: "left"}

        result_items: list[Item] = []

        for spec, x_cursor, y_cursor in panel_positions:
            first_item = len(result_items)
            part_id = self._next_shape_id(f"part_{spec.name}")
            if abs(spec.thickness_mm - self.ast.sheet.thickness_mm) > _STOCK_THICKNESS_TOLERANCE_MM:
                raise ValueError(
                    f"Assembly panel '{spec.name}' thickness {spec.thickness_mm}mm does not match sheet thickness "
                    f"{self.ast.sheet.thickness_mm}mm; use matching stock for each panel"
                )
            panel_width = spec.width_mm
            panel_height = spec.height_mm

            panel_center = (
                x_cursor + panel_width / 2,
                y_cursor + panel_height / 2,
            )

            panel_params = NotchedPanelParams(
                width_mm=panel_width,
                height_mm=panel_height,
                notches=spec.notches,
                part_name=spec.name,
            )

            panel_label = spec.name.upper().replace("_", " ") if show_labels else None
            panel_items = notched_panel_generator(
                panel_params,
                center=panel_center,
                shape_id_prefix=self._next_shape_id(f"assembly_{spec.name}"),
                label=panel_label,
            )

            if show_edge_colors and panel_items:
                edge_colors = {
                    "top": "#5ab9ea",
                    "bottom": "#ff9500",
                    "left": "#4cd964",
                    "right": "#ffcc00",
                }
                edge_lines = []
                edge_labels = []
                x_min = x_cursor
                x_max = x_cursor + panel_width
                y_min = y_cursor
                y_max = y_cursor + panel_height

                edges_with_notches = set(n.edge_index for n in spec.notches)
                for edge_idx in edges_with_notches:
                    edge_name = edge_name_map.get(edge_idx, f"edge_{edge_idx}")
                    color = edge_colors.get(edge_name, "#ffffff")
                    label_text = f"{spec.name}.{edge_name}"
                    if edge_name == "top":
                        edge_lines.append({"x1": x_min, "y1": y_max, "x2": x_max, "y2": y_max, "color": color})
                        edge_labels.append(
                            {
                                "x": (x_min + x_max) / 2,
                                "y": y_max + 5,
                                "text": label_text,
                                "color": color,
                                "anchor": "middle",
                            }
                        )
                    elif edge_name == "bottom":
                        edge_lines.append({"x1": x_min, "y1": y_min, "x2": x_max, "y2": y_min, "color": color})
                        edge_labels.append(
                            {
                                "x": (x_min + x_max) / 2,
                                "y": y_min - 5,
                                "text": label_text,
                                "color": color,
                                "anchor": "middle",
                            }
                        )
                    elif edge_name == "left":
                        edge_lines.append({"x1": x_min, "y1": y_min, "x2": x_min, "y2": y_max, "color": color})
                        edge_labels.append(
                            {
                                "x": x_min - 5,
                                "y": (y_min + y_max) / 2,
                                "text": label_text,
                                "color": color,
                                "anchor": "end",
                            }
                        )
                    elif edge_name == "right":
                        edge_lines.append({"x1": x_max, "y1": y_min, "x2": x_max, "y2": y_max, "color": color})
                        edge_labels.append(
                            {
                                "x": x_max + 5,
                                "y": (y_min + y_max) / 2,
                                "text": label_text,
                                "color": color,
                                "anchor": "start",
                            }
                        )

                updated_item = replace(
                    panel_items[0],
                    params=(
                        {"edge_lines": edge_lines, "edge_labels": edge_labels}
                        if panel_items[0].params is None
                        else {**panel_items[0].params, "edge_lines": edge_lines, "edge_labels": edge_labels}
                    ),
                )
                panel_items = [updated_item, *panel_items[1:]]

            result_items.extend(panel_items)

            for dado in spec.dados:
                span_start, span_end = dado.span_for_panel(panel_width, panel_height)
                if dado.orientation == "vertical":
                    if dado.edge == "right":
                        dado_x = x_cursor + panel_width - dado.position_from_edge_mm - dado.width_mm / 2
                    else:
                        dado_x = x_cursor + dado.position_from_edge_mm + dado.width_mm / 2
                    dado_center = (dado_x, y_cursor + (span_start + span_end) / 2)
                    dado_w = dado.width_mm
                    dado_h = span_end - span_start
                else:
                    if dado.edge == "bottom":
                        dado_y = y_cursor + dado.position_from_edge_mm + dado.width_mm / 2
                    else:
                        dado_y = y_cursor + panel_height - dado.position_from_edge_mm - dado.width_mm / 2
                    dado_center = (x_cursor + (span_start + span_end) / 2, dado_y)
                    dado_w = span_end - span_start
                    dado_h = dado.width_mm

                dado_item = Item(
                    kind="shape",
                    type="Rect",
                    geometry=Geometry(
                        data={
                            "w_mm": dado_w,
                            "h_mm": dado_h,
                        }
                    ),
                    placement=Placement(center_xy_mm=dado_center),
                    feature=Feature(
                        type="pocket",
                        depth_mm=dado.depth_mm,
                        dogbone=dado.dogbone,
                    ),
                    shape_id=self._next_shape_id(f"assembly_{spec.name}_dado"),
                )
                result_items.append(dado_item)

            for notch in spec.notches:
                if notch.dogbone is None:
                    continue
                edge_idx = notch.edge_index
                u_start = notch.u_start_mm
                u_len = notch.u_len_mm
                depth = notch.depth_mm

                if edge_idx == 0:
                    c1 = (x_cursor + u_start, y_cursor + depth)
                    c2 = (x_cursor + u_start + u_len, y_cursor + depth)
                    notch_center = (x_cursor + u_start + u_len / 2, y_cursor + depth / 2)
                    notch_w = u_len
                    notch_h = depth
                elif edge_idx == 1:
                    c1 = (x_cursor + panel_width - depth, y_cursor + u_start)
                    c2 = (x_cursor + panel_width - depth, y_cursor + u_start + u_len)
                    notch_center = (x_cursor + panel_width - depth / 2, y_cursor + u_start + u_len / 2)
                    notch_w = depth
                    notch_h = u_len
                elif edge_idx == 2:
                    c1 = (x_cursor + u_start, y_cursor + panel_height - depth)
                    c2 = (x_cursor + u_start + u_len, y_cursor + panel_height - depth)
                    notch_center = (x_cursor + u_start + u_len / 2, y_cursor + panel_height - depth / 2)
                    notch_w = u_len
                    notch_h = depth
                else:
                    c1 = (x_cursor + depth, y_cursor + u_start)
                    c2 = (x_cursor + depth, y_cursor + u_start + u_len)
                    notch_center = (x_cursor + depth / 2, y_cursor + u_start + u_len / 2)
                    notch_w = depth
                    notch_h = u_len

                notch_item = Item(
                    kind="shape",
                    type="Rect",
                    geometry=Geometry(
                        data={
                            "w_mm": notch_w,
                            "h_mm": notch_h,
                        }
                    ),
                    placement=Placement(center_xy_mm=notch_center),
                    feature=Feature(
                        type="pocket",
                        depth_mm=0.0,
                        is_through=True,
                        dogbone=notch.dogbone,
                        dogbone_corners=(c1, c2),
                        dogbone_reference_point=notch_center,
                    ),
                    shape_id=self._next_shape_id(f"assembly_{spec.name}_notch_dogbone"),
                )
                result_items.append(notch_item)

            result_items[first_item:] = [replace(item, part_id=part_id) for item in result_items[first_item:]]

        return result_items

    def _beam_removal_item(
        self,
        spec: BeamSpec,
        source: Any,
        center: tuple[float, float],
        geometry_data: dict[str, Any],
        *,
        shape_type: str,
        feature_type: str,
        depth_mm: float,
        is_through: bool,
    ) -> Item:
        return Item(
            kind="shape",
            type=shape_type,
            geometry=Geometry(data=geometry_data),
            placement=Placement(center_xy_mm=center),
            feature=Feature(
                type=feature_type,
                depth_mm=0.0 if is_through else depth_mm,
                is_through=is_through,
            ),
            shape_id=self._next_shape_id(f"beam_{spec.name}_{type(source).__name__.lower()}"),
        )

    def _beam_face_items(
        self,
        spec: BeamSpec,
        feat: FaceFeature,
        origin: tuple[float, float],
        layer_idx: int,
    ) -> list[Item]:
        from assembly.beam import BOUNDS_TOLERANCE_MM, DrillHole, SquareMortise

        if not isinstance(feat, (DrillHole, SquareMortise)):
            raise ResolutionAssertionError(f"Unsupported beam face feature: {type(feat).__name__}")

        depth_into_layer = dict(spec.layers_reached(feat.face, feat.depth_mm)).get(layer_idx)
        if depth_into_layer is None:
            return []

        is_through = depth_into_layer >= spec.thickness_mm - BOUNDS_TOLERANCE_MM
        center = (origin[0] + feat.x_mm, origin[1] + feat.y_mm)

        if isinstance(feat, DrillHole):
            return [
                self._beam_removal_item(
                    spec,
                    feat,
                    center,
                    {"diameter_mm": feat.diameter_mm},
                    shape_type="Circle",
                    feature_type="hole",
                    depth_mm=depth_into_layer,
                    is_through=is_through,
                )
            ]
        return [
            self._beam_removal_item(
                spec,
                feat,
                center,
                {"w_mm": feat.width_mm, "h_mm": feat.height_mm},
                shape_type="Rect",
                feature_type="pocket",
                depth_mm=depth_into_layer,
                is_through=is_through,
            )
        ]

    def _beam_edge_items(
        self,
        spec: BeamSpec,
        feat: EdgeFeature,
        origin: tuple[float, float],
        layer_idx: int,
    ) -> list[Item]:
        from assembly.beam import BOUNDS_TOLERANCE_MM, EdgeDado, EdgeNotch, Rabbet

        if not isinstance(feat, (Rabbet, EdgeDado, EdgeNotch)):
            raise ResolutionAssertionError(f"Unsupported beam edge feature: {type(feat).__name__}")
        if not spec._should_apply_edge_feature(feat, layer_idx):
            return []

        if isinstance(feat, Rabbet):
            u_start = feat.start_mm
            u_end = feat.end_mm if feat.end_mm is not None else spec.length_mm
            v_extent = feat.width_mm
            depth_mm = feat.depth_mm
            is_through = depth_mm >= spec.thickness_mm - BOUNDS_TOLERANCE_MM
        else:
            u_start = feat.position_mm
            u_end = feat.position_mm + feat.width_mm
            v_extent = feat.depth_mm
            depth_mm = spec.thickness_mm
            is_through = True

        v_start = 0.0 if feat.edge == "bottom" else spec.width_mm - v_extent
        center = (origin[0] + (u_start + u_end) / 2, origin[1] + v_start + v_extent / 2)

        return [
            self._beam_removal_item(
                spec,
                feat,
                center,
                {"w_mm": u_end - u_start, "h_mm": v_extent},
                shape_type="Rect",
                feature_type="pocket",
                depth_mm=depth_mm,
                is_through=is_through,
            )
        ]

    def _beam_cutout_items(
        self,
        spec: BeamSpec,
        cutout: Cutout,
        panel_origin: tuple[float, float],
    ) -> list[Item]:
        v_extent = cutout.width_mm if cutout.width_mm is not None else spec.width_mm
        v_start = cutout.offset_from_edge_mm if cutout.width_mm is not None else 0.0
        center = (
            panel_origin[0] + cutout.start_mm + cutout.length_mm / 2,
            panel_origin[1] + v_start + v_extent / 2,
        )

        return [
            self._beam_removal_item(
                spec,
                cutout,
                center,
                {"w_mm": cutout.length_mm, "h_mm": v_extent},
                shape_type="Rect",
                feature_type="pocket",
                depth_mm=spec.thickness_mm,
                is_through=True,
            )
        ]

    def _beam_layer_feature_items(
        self,
        spec: BeamSpec,
        layer_idx: int,
        panel_origin: tuple[float, float],
        left_exts: list[float],
    ) -> list[Item]:
        x_cursor, y_cursor = panel_origin
        if isinstance(spec.layers, tuple):
            beam_origin = (x_cursor - spec.layers[layer_idx].offset_mm, y_cursor)
            cutouts = spec.layers[layer_idx].cutouts
        else:
            beam_origin = (x_cursor + left_exts[layer_idx], y_cursor)
            cutouts = ()

        result_items: list[Item] = []
        for face_feature in spec.face_features:
            result_items.extend(self._beam_face_items(spec, face_feature, beam_origin, layer_idx))
        for edge_feature in spec.edge_features:
            result_items.extend(self._beam_edge_items(spec, edge_feature, beam_origin, layer_idx))
        for cutout in cutouts:
            result_items.extend(self._beam_cutout_items(spec, cutout, panel_origin))
        return result_items

    def _handle_beam_decl(
        self,
        node: BeamDecl,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        from assembly.beam import BeamRole, BeamSpec

        layers = node.layers if isinstance(node.layers, int) else tuple(_convert_beam_layer(ld) for ld in node.layers)

        role = None
        if node.role:
            role = BeamRole[node.role.upper()]

        face_features = tuple(_convert_beam_face_feature(f) for f in node.face_features)
        end_features = tuple(_convert_beam_end_feature(f) for f in node.end_features)
        edge_features = tuple(_convert_beam_edge_feature(f) for f in node.edge_features)

        beam_spec = BeamSpec(
            name=node.name,
            length_mm=node.length_mm,
            width_mm=node.width_mm,
            thickness_mm=node.thickness_mm,
            layers=layers,
            face_features=face_features,
            end_features=end_features,
            edge_features=edge_features,
            role=role,
        )

        if abs(beam_spec.thickness_mm - self.ast.sheet.thickness_mm) > _STOCK_THICKNESS_TOLERANCE_MM:
            raise ResolutionAssertionError(
                f"Beam '{node.name}' layer thickness {beam_spec.thickness_mm}mm does not match sheet thickness "
                f"{self.ast.sheet.thickness_mm}mm; layer panels are cut from the sheet, so a beam laminated "
                f"from other stock cannot be machined in this program"
            )

        edge_clearance = self._layout_edge_clearance(node.layout_gap_mm)
        sheet_size = region.width - 2 * edge_clearance
        panel_specs = beam_spec.expand(sheet_size)
        gap = self._layout_gap(node.layout_gap_mm)

        segments = beam_spec.layer_segments(sheet_size)

        layer_cutouts = (
            tuple(layer.cutouts for layer in beam_spec.layers) if isinstance(beam_spec.layers, tuple) else ()
        )
        is_spliced = segments is not None and any(len(layer_segments) > 1 for layer_segments in segments)
        if is_spliced and (face_features or edge_features or any(layer_cutouts)):
            raise ResolutionAssertionError(
                f"Beam '{node.name}' splices across sheets; its face, edge, and cutout features belong to the "
                f"Phase C strip program, which is machined on the glued-up layer strip, not on the sheet"
            )
        panel_index_is_layer_index = len(panel_specs) == beam_spec.layer_count

        from assembly.beam import Tenon as _Tenon

        left_exts: list[float] = []
        right_exts: list[float] = []
        for li in range(beam_spec.layer_count):
            left = 0.0
            right = 0.0
            for feat in beam_spec.end_features:
                if isinstance(feat, _Tenon) and beam_spec._should_apply_tenon(feat, li):
                    if feat.end == "left":
                        left += feat.extension_mm
                    else:
                        right += feat.extension_mm
            left_exts.append(left)
            right_exts.append(right)
        max_left = max(left_exts) if left_exts else 0.0

        max_right = max(right_exts) if right_exts else 0.0
        max_layer_length = max_left + beam_spec.length_mm + max_right
        if isinstance(beam_spec.layers, tuple):
            max_layer_length = max(ls.length_mm for ls in beam_spec.layers)

        beam_structure = _build_beam_structure(
            beam_spec,
            max_layer_length,
            segments,
            left_exts,
            right_exts,
            max_left,
        )
        self._beam_structures.append(beam_structure)

        for layer_idx, (spec, x_cursor, y_cursor) in enumerate(
            self._row_wrap_positions(
                panel_specs,
                region,
                gap_mm=gap,
                edge_clearance_mm=edge_clearance,
            )
        ):
            panel_width = spec.width_mm
            panel_height = spec.height_mm

            panel_center = (
                x_cursor + panel_width / 2,
                y_cursor + panel_height / 2,
            )

            panel_label = spec.name.upper().replace("_", " ") if node.show_labels else None
            panel_item = Item(
                kind="shape",
                type="Rect",
                geometry=Geometry(
                    data={
                        "w_mm": panel_width,
                        "h_mm": panel_height,
                    }
                ),
                placement=Placement(center_xy_mm=panel_center),
                feature=Feature(
                    type="profile",
                    depth_mm=0.0,
                    side="outside",
                    is_through=True,
                ),
                shape_id=self._next_shape_id(f"beam_{spec.name}"),
                label=panel_label,
            )
            first_item = len(items)
            items.append(panel_item)

            if panel_index_is_layer_index:
                items.extend(self._beam_layer_feature_items(beam_spec, layer_idx, (x_cursor, y_cursor), left_exts))

            items[first_item:] = [replace(item, part_id=panel_item.shape_id) for item in items[first_item:]]

    def resolve(self) -> LayoutAST:
        sheet_region = ResolvedRegion(
            x_min=0.0,
            y_min=0.0,
            x_max=self.ast.sheet.working_width_mm,
            y_max=self.ast.sheet.working_height_mm,
        )

        items: list[Item] = []
        self._resolve_node(self.ast.root, sheet_region, items, params={})

        if self.ast.surface is not None:
            items.extend(self._desugar_surface(self.ast.surface))

        config: dict = {}
        if self._layout_gaps:
            config["layout_gaps"] = self._layout_gaps
        if self._beam_structures:
            config["beam_structures"] = self._beam_structures

        return LayoutAST(
            sheet=self.ast.sheet,
            items=tuple(items),
            project=self.ast.project,
            kerf_width_mm=self.ast.kerf_width_mm,
            config=config,
            machining=self.ast.machining,
            machining_clearance=self._machining_clearance,
            unresolved_features=tuple(self._unresolved_features),
        )

    def _desugar_surface(self, surface: SurfaceDecl) -> list[Item]:
        sheet = self.ast.sheet
        working_w = sheet.working_width_mm
        working_h = sheet.working_height_mm
        margin = surface.margin_mm

        rect_w = working_w + 2 * margin
        rect_h = working_h + 2 * margin
        cx = working_w / 2.0
        cy = working_h / 2.0

        items: list[Item] = []
        for k in range(surface.passes):
            pass_params = {
                "surface_cooling": {
                    "stepover_pct": surface.stepover_pct,
                    "direction": surface.direction,
                    "cool_every": surface.cool_every,
                    "cool_dwell_s": surface.cool_dwell_s,
                    "start_depth_mm": k * surface.depth_mm,
                },
            }
            items.append(
                Item(
                    kind="shape",
                    type="Rect",
                    geometry=Geometry(data={"w_mm": rect_w, "h_mm": rect_h}),
                    placement=Placement(center_xy_mm=(cx, cy)),
                    feature=Feature(
                        type="surface",
                        tool_name=surface.tool_name,
                        feeds_override=surface.feeds_override,
                        depth_mm=(k + 1) * surface.depth_mm,
                    ),
                    params=pass_params,
                    shape_id=f"surface_pass_{k}",
                )
            )
        return items

    _NODE_HANDLERS: dict[type, NodeHandler] | None = None

    def _get_handler_map(self) -> dict[type, NodeHandler]:
        if LayoutResolver._NODE_HANDLERS is None:
            LayoutResolver._NODE_HANDLERS = {
                Panel: LayoutResolver._handle_panel,
                Inset: LayoutResolver._handle_inset,
                Frame: LayoutResolver._handle_frame,
                Grid: LayoutResolver._handle_grid,
                Split: LayoutResolver._handle_split,
                Cell: LayoutResolver._handle_cell,
                UseComponent: LayoutResolver._handle_use_component,
                ComponentInstance: LayoutResolver._handle_component_instance,
                Place: LayoutResolver._handle_place,
                Rect: LayoutResolver._handle_rect,
                Circle: LayoutResolver._handle_circle,
                RoundedRect: LayoutResolver._handle_rounded_rect,
                Line: LayoutResolver._handle_line,
                Polyline: LayoutResolver._handle_polyline,
                SplinePath: LayoutResolver._handle_spline_path,
                Keepout: LayoutResolver._handle_keepout,
                Item: LayoutResolver._handle_item,
                ProfileGen: LayoutResolver._handle_profile_gen,
                PocketGen: LayoutResolver._handle_pocket_gen,
                RaisedPanelGen: LayoutResolver._handle_raised_panel_gen,
                ChamferGen: LayoutResolver._handle_chamfer_gen,
                RoundoverGen: LayoutResolver._handle_roundover_gen,
                WaveGen: LayoutResolver._handle_wave_gen,
                Repeat: LayoutResolver._handle_repeat,
                RoseCurveGen: LayoutResolver._handle_rose_curve_gen,
                SpirographCurveGen: LayoutResolver._handle_spirograph_curve_gen,
                LissajousCurveGen: LayoutResolver._handle_lissajous_curve_gen,
                SuperformulaCurveGen: LayoutResolver._handle_superformula_curve_gen,
                HarmonographCurveGen: LayoutResolver._handle_harmonograph_curve_gen,
                PhyllotaxisHoleGen: LayoutResolver._handle_phyllotaxis_hole_gen,
                PhyllotaxisPocketGen: LayoutResolver._handle_phyllotaxis_pocket_gen,
                PhyllotaxisSvgGen: LayoutResolver._handle_phyllotaxis_svg_gen,
                SplitHorizontal: LayoutResolver._handle_split_horizontal,
                SplitVertical: LayoutResolver._handle_split_vertical,
                SplitGrid: LayoutResolver._handle_split_grid,
                LinesGen: LayoutResolver._handle_lines_gen,
                FlutingGen: LayoutResolver._handle_fluting_gen,
                ConcentricBorderGen: LayoutResolver._handle_concentric_border_gen,
                VoronoiGen: LayoutResolver._handle_voronoi_gen,
                StringArtGen: LayoutResolver._handle_string_art_gen,
                SplitHorizontalGaps: LayoutResolver._handle_split_horizontal_gaps,
                AtPosition: LayoutResolver._handle_at_position,
                Subtract: LayoutResolver._handle_subtract,
                ShellGen: LayoutResolver._handle_shell_gen,
                Arch: LayoutResolver._handle_arch,
                Polygon: LayoutResolver._handle_polygon,
                Triangle: LayoutResolver._handle_triangle,
                Ellipse: LayoutResolver._handle_ellipse,
                XPanelGen: LayoutResolver._handle_x_panel_gen,
                RadialPocketGen: LayoutResolver._handle_radial_pocket_gen,
                RadialSvgGen: LayoutResolver._handle_radial_svg_gen,
                RadialTickGen: LayoutResolver._handle_radial_tick_gen,
                RadialLabelGen: LayoutResolver._handle_radial_label_gen,
                HoleGridGen: LayoutResolver._handle_hole_grid_gen,
                MeasurementGridGen: LayoutResolver._handle_measurement_grid_gen,
                MeasurementEdgeGen: LayoutResolver._handle_measurement_edge_gen,
                GridLinesGen: LayoutResolver._handle_grid_lines_gen,
                EngraveTextGen: LayoutResolver._handle_engrave_text_gen,
                SvgStampGen: LayoutResolver._handle_svg_stamp_gen,
                HeightfieldGen: LayoutResolver._handle_heightfield_gen,
                WasteCuts: LayoutResolver._handle_waste_cuts,
                AssemblyDecl: LayoutResolver._handle_assembly,
                BeamDecl: LayoutResolver._handle_beam_decl,
            }
        return LayoutResolver._NODE_HANDLERS

    def _resolve_node(
        self,
        node: Any,
        region: ResolvedRegion,
        items: list[Item],
        params: dict[str, Any],
    ) -> None:
        if node is None:
            return

        children = getattr(node, "children", ())
        if children:
            expanded = tuple(child for value in children for child in _expanded_nodes(value))
            node = replace(node, children=expanded)

        handler_map = self._get_handler_map()
        node_type = type(node)

        if node_type in handler_map:
            first_item = len(items)
            handler_map[node_type](self, node, region, items, params)
            items[first_item:] = [
                replace(item, shape_id=self._next_shape_id(item.type.lower()))
                if item.feature is not None and not item.shape_id
                else item
                for item in items[first_item:]
            ]
            if isinstance(node, AtPosition) and node.part_id is not None:
                items[first_item:] = [replace(item, part_id=node.part_id) for item in items[first_item:]]
            if isinstance(node, (Rect, Polygon, Circle, RoundedRect, Arch, Ellipse, Triangle, Place, AtPosition)):
                emitted = items[first_item:]
                profiles = [
                    item
                    for item in emitted
                    if item.feature is not None and item.feature.type == "profile" and item.feature.side == "outside"
                ]
                if len(profiles) == 1:
                    part_id = profiles[0].part_id or profiles[0].shape_id or self._next_shape_id("part")
                    items[first_item:] = [
                        replace(item, part_id=part_id) if item.part_id is None else item for item in emitted
                    ]


def resolve_layout(
    ast: CompositionalLayoutAST,
    validate: bool = True,
    *,
    machining_clearance: MachiningClearance | None = None,
    y_origin: str = "back",
) -> LayoutAST:
    results = resolve_layout_multi(ast, validate=validate, machining_clearance=machining_clearance, y_origin=y_origin)
    if len(results) > 1:
        raise ResolutionAssertionError(
            f"Assembly requires {len(results)} sheets but resolve_layout() "
            f"returns a single LayoutAST. Use resolve_layout_multi()."
        )
    return results[0]


def _expanded_nodes(root: Any) -> tuple[Any, ...]:
    if isinstance(root, ComponentInstance):
        return _expanded_nodes(root.body)
    if isinstance(root, Panel):
        nodes: list[Any] = []
        for child in root.children:
            nodes.extend(_expanded_nodes(child))
        return tuple(nodes)
    return () if root is None else (root,)


def _find_assembly_node(root: Any) -> AssemblyDecl | None:
    return next((node for node in _expanded_nodes(root) if isinstance(node, AssemblyDecl)), None)


def _has_beam_content(root: Any) -> bool:
    return any(isinstance(node, BeamDecl) for node in _expanded_nodes(root))


def requires_machining_clearance(root: Any) -> bool:
    if isinstance(root, (AssemblyDecl, BeamDecl)):
        return True
    if isinstance(root, ComponentInstance):
        return requires_machining_clearance(root.body)
    if any(requires_machining_clearance(child) for child in getattr(root, "children", ())):
        return True
    child = getattr(root, "child", None)
    return child is not None and requires_machining_clearance(child)


def resolve_layout_multi(
    ast: CompositionalLayoutAST,
    validate: bool = True,
    *,
    machining_clearance: MachiningClearance | None = None,
    y_origin: str = "back",
) -> list[LayoutAST]:
    from assembly.partitioner import partition_panels

    resolver = LayoutResolver(ast, validate=validate, machining_clearance=machining_clearance, y_origin=y_origin)
    assembly_node = _find_assembly_node(ast.root)
    if assembly_node is None:
        return [resolver.resolve()]

    assembly_obj = resolver._build_assembly(assembly_node)
    panel_specs = assembly_obj.resolve()

    working_w = ast.sheet.working_width_mm
    working_h = ast.sheet.working_height_mm
    gap = resolver._layout_gap(assembly_node.layout_gap_mm)
    edge_clearance = resolver._layout_edge_clearance(assembly_node.layout_gap_mm)

    partition = partition_panels(
        panel_specs,
        usable_width_mm=working_w,
        usable_height_mm=working_h,
        gap_mm=gap,
        edge_clearance_mm=edge_clearance,
    )

    if partition.unplaceable:
        names = [p.name for p in partition.unplaceable]
        dims = [f"{p.width_mm}x{p.height_mm}mm" for p in partition.unplaceable]
        raise ResolutionAssertionError(
            f"Panels too large for sheet ({working_w}x{working_h}mm working area): "
            + ", ".join(f"{n} ({d})" for n, d in zip(names, dims, strict=True))
        )

    standalone_assembly = _expanded_nodes(ast.root) == (assembly_node,)
    if len(partition.sheets) <= 1 and not standalone_assembly:
        return [resolver.resolve()]

    if not standalone_assembly:
        raise ResolutionAssertionError(
            f"Assembly requires {len(partition.sheets)} sheets but PML contains "
            f"non-assembly items or additional assemblies. Move the assembly to its own PML file."
        )

    if _has_beam_content(ast.root):
        raise ResolutionAssertionError("Multi-sheet partitioning is not supported for beam assemblies.")

    results: list[LayoutAST] = []
    for sheet_panels in partition.sheets:
        sheet_resolver = LayoutResolver(
            ast, validate=validate, machining_clearance=machining_clearance, y_origin=y_origin
        )

        panel_items = sheet_resolver._panels_to_items(
            [(placement.panel, placement.x_min_mm, placement.y_min_mm) for placement in sheet_panels],
            show_labels=assembly_node.show_labels,
            show_edge_colors=assembly_node.show_edge_colors,
        )
        if ast.surface is not None:
            panel_items.extend(sheet_resolver._desugar_surface(ast.surface))

        results.append(
            LayoutAST(
                sheet=ast.sheet,
                items=tuple(panel_items),
                project=ast.project,
                kerf_width_mm=ast.kerf_width_mm,
                config={"layout_gaps": resolver._layout_gaps} if resolver._layout_gaps else {},
                machining_clearance=machining_clearance,
                machining=ast.machining,
            )
        )

    return results
