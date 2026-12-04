from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

from adapters.ast_to_removal import ast_to_removal_intents
from cam.compilation import resolve_pml_for_machining
from cam.planner.passes.pen import POSITION_PRECISION, PlotError, Point, plan_pen
from cam.planner.passes.tools import select_pen
from cam.post.gcode import write_gcode
from config.machine_loader import Endmill, FeedsEntry, MachineConfig, Pen
from core.constants import FeatureType
from export.pen_svg import render_pen_preview
from layout_ast.layout import Feature, Item, LayoutAST, UnresolvedFeature
from pml.yaml_parser import parse_pml_yaml
from resolution.layout_resolver import ResolutionAssertionError, requires_machining_clearance, resolve_layout


@dataclass(frozen=True)
class PlotOptions:
    y_origin: str = "back"
    show_start_label: bool = True
    clearance_mm: float | None = None
    feature_ids: tuple[str, ...] = ()
    guide_ids: tuple[str, ...] = ()
    hatch: bool = False


@dataclass(frozen=True)
class PlotReview:
    tool_id: str
    tool_name: str
    mark_width_mm: float
    entry_xy_mm: Point
    start_z_mm: float
    clearance_mm: float
    work_coordinate_system: str = "G54"
    spindle: str = "off"

    @property
    def start(self) -> str:
        x, y = self.entry_xy_mm
        return f"Start {self.work_coordinate_system} X{x:.3f} Y{y:.3f} Z{self.start_z_mm:.3f} mm"


@dataclass(frozen=True)
class PlotArtifacts:
    gcode: str
    svg: str
    review: PlotReview


def load_plot_pml(
    source: Path,
    machine: MachineConfig,
    *,
    kerf_mm: float | None = None,
    endmills: list[Endmill] | None = None,
    feeds: list[FeedsEntry] | None = None,
    preset_path: Path | None = None,
    y_origin: str = "back",
) -> LayoutAST:
    parsed = replace(parse_pml_yaml(source.read_text(encoding="utf-8")), source_dir=str(source.parent.resolve()))
    try:
        if not requires_machining_clearance(parsed.root):
            return resolve_layout(parsed, y_origin=y_origin)
        sheets, _ = resolve_pml_for_machining(
            parsed,
            machine_config=machine,
            kerf_mm=kerf_mm,
            endmills=endmills,
            feeds=feeds,
            preset_path=preset_path,
            y_origin=y_origin,
        )
        if len(sheets) != 1:
            raise PlotError(f"Plot output requires a single resolved sheet, got {len(sheets)}")
        return sheets[0]
    except (ResolutionAssertionError, ValueError) as error:
        raise PlotError(str(error)) from error


def _is_zero_depth_pocket(feature: Feature | None) -> bool:
    return (
        feature is not None and feature.type == FeatureType.POCKET and feature.depth_mm == 0 and not feature.is_through
    )


def _selected_items(ast: LayoutAST, options: PlotOptions) -> tuple[Item, ...]:
    shapes = tuple(item for item in ast.items if item.kind == "shape")
    has_features = any(item.feature is not None for item in shapes)
    candidates: tuple[Item | UnresolvedFeature, ...] = (*shapes, *ast.unresolved_features)
    explicit: dict[str, Item | UnresolvedFeature] = {}
    for feature_id in dict.fromkeys((*options.feature_ids, *options.guide_ids)):
        matches = [item for item in candidates if item.shape_id == feature_id]
        if len(matches) != 1:
            available = ", ".join(sorted({item.shape_id for item in candidates if item.shape_id}))
            raise PlotError(f"Select exactly one feature for ID {feature_id!r}. Feature IDs: {available}")
        explicit[feature_id] = matches[0]

    for guide_id in options.guide_ids:
        if not _is_zero_depth_pocket(explicit[guide_id].feature):
            raise PlotError(f"Plot guide {guide_id!r} must be a zero-depth pocket")

    explicit_items = {id(item) for item in explicit.values()}
    for unresolved in ast.unresolved_features:
        if id(unresolved) in explicit_items or (
            not options.feature_ids and not _is_zero_depth_pocket(unresolved.feature)
        ):
            raise PlotError(f"Selected feature {unresolved.shape_id!r}: {unresolved.reason}")
    selected = tuple(
        item
        for item in shapes
        if id(item) in explicit_items or (not options.feature_ids and (item.feature is not None or not has_features))
    )
    for item in selected:
        if item.feature is not None and item.feature.type == FeatureType.SURFACE:
            raise PlotError(f"Selected feature {item.shape_id!r} has no supported pen layout (surface)")
    return (*selected, *(item for item in ast.items if item.kind == "keepout"))


def compile_plot(ast: LayoutAST, machine: MachineConfig, pen: Pen, options: PlotOptions | None = None) -> PlotArtifacts:
    options = options or PlotOptions()
    warnings: list[str] = []
    selected = replace(ast, items=_selected_items(ast, options))
    try:
        tool = select_pen(pen, machine.capabilities)
        intents = ast_to_removal_intents(selected, warnings=warnings, include_nominal_outlines=True)
    except ValueError as error:
        raise PlotError(str(error)) from error
    if warnings:
        raise PlotError("\n".join(warnings))
    clearance_mm = options.clearance_mm if options.clearance_mm is not None else ast.sheet.safe_z_mm
    plan = plan_pen(
        intents,
        tool=tool,
        sheet=ast.sheet,
        machine=machine,
        y_origin=options.y_origin,
        clearance_mm=machine.defaults.safe_z_mm if clearance_mm is None else clearance_mm,
        guide_ids=frozenset((*options.guide_ids, *options.feature_ids)),
        hatch=options.hatch,
    )
    review = PlotReview(pen.tool_id, pen.name, plan.tool.diameter, plan.entry_xy, 0.0, plan.clearance_mm)
    return PlotArtifacts(
        gcode=write_gcode(plan.moves, prec=POSITION_PRECISION, safe_z=plan.clearance_mm, spindle_off=True),
        svg=render_pen_preview(plan, ast.sheet, review.start, show_start_label=options.show_start_label),
        review=review,
    )
