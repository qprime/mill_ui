from __future__ import annotations

import math
from collections.abc import Iterator
from typing import TYPE_CHECKING

from core.geometry import clip_line_to_domain
from domains.transforms import local_to_sheet_batch
from generators.area.engrave_text import engrave_number_label
from generators.core import GeneratorSkipError, generate_shape_id, validate_domain_for_generation
from generators.utils import create_line_item, get_local_bounds
from layout_ast.layout import Item

if TYPE_CHECKING:
    from domains import Domain
    from generators.params.measurement_base import MeasurementParamsBase


def create_engraved_line(
    start_local: tuple[float, float],
    end_local: tuple[float, float],
    suffix: str,
    domain: Domain,
    depth_mm: float,
    shape_id_prefix: str,
    item_index: int,
) -> list[Item]:
    sheet_points = local_to_sheet_batch([start_local, end_local], domain)
    sheet_start, sheet_end = sheet_points[0], sheet_points[1]

    clipped = clip_line_to_domain(sheet_start, sheet_end, domain)

    items: list[Item] = []
    for seg_start, seg_end in clipped:
        item = create_line_item(
            start=seg_start,
            end=seg_end,
            depth_mm=depth_mm,
            shape_id=generate_shape_id(shape_id_prefix, item_index + len(items), suffix),
        )
        items.append(item)

    return items


def measurement_ticks(
    origin: float, end: float, minor_spacing: float, major_spacing: float, minor_ticks: bool
) -> Iterator[tuple[float, bool]]:
    """Merge independent tick sequences, keeping the longer mark at shared positions."""
    minor_index = major_index = 0
    limit = end - origin + 0.001
    while True:
        minor = minor_index * minor_spacing if minor_ticks else math.inf
        major = major_index * major_spacing
        if min(minor, major) > limit:
            return
        if math.isclose(minor, major, rel_tol=0.0, abs_tol=1e-9):
            minor_index += 1
        elif minor < major:
            yield origin + minor, False
            minor_index += 1
            continue
        yield origin + major, True
        major_index += 1


def tick_value(distance: float) -> float:
    """Preserve fractional millimeters and avoid trailing .0 on whole labels."""
    value = round(distance, 9)
    return int(value) if value.is_integer() else value


def should_label(value: float, label_start: int, label_spacing: float) -> bool:
    if value < label_start:
        return False
    intervals = (value - label_start) / label_spacing
    return math.isclose(intervals, round(intervals), rel_tol=0.0, abs_tol=1e-9)


def create_label_items(
    local_pos: tuple[float, float],
    value: float,
    orientation: str,
    domain: Domain,
    depth_mm: float,
    label_height_mm: float,
    shape_id_prefix: str,
    label_index: int,
    alignment: str = "center",
    vertical_alignment: str = "center",
) -> list[Item]:
    sheet_pos = local_to_sheet_batch([local_pos], domain)[0]
    return engrave_number_label(
        value=value,
        position=sheet_pos,
        height_mm=label_height_mm,
        depth_mm=depth_mm,
        alignment=alignment,
        vertical_alignment=vertical_alignment,
        orientation=orientation,
        shape_id_prefix=f"{shape_id_prefix}_label_{label_index}",
    )


def compute_label_offset(
    major_length: float,
    label_height_mm: float,
    label_offset_mm: float | None,
) -> float:
    if label_offset_mm is not None:
        return label_offset_mm
    return major_length + label_height_mm * 0.8


def validate_items_generated(
    items: list[Item],
    allow_empty: bool,
    generator_name: str,
) -> None:
    if not items and not allow_empty:
        raise GeneratorSkipError(
            f"{generator_name}: Could not generate any tick marks. Domain may be too small for the specified spacing."
        )


def measurement_items(  # noqa: C901 — edge-type dispatcher
    domain: Domain,
    params: MeasurementParamsBase,
    *,
    edges: tuple[str, ...],
    allow_empty: bool,
    shape_id_prefix: str,
    generator_name: str,
) -> list[Item]:
    if not validate_domain_for_generation(
        domain,
        min_area_mm2=1.0,
        allow_empty=allow_empty,
        generator_name=generator_name,
    ):
        return []

    local_bounds = get_local_bounds(domain)
    local_x_min = local_bounds.x_min
    local_x_max = local_bounds.x_max
    local_y_min = local_bounds.y_min
    local_y_max = local_bounds.y_max

    minor_spacing = params.get_minor_spacing()
    major_spacing = params.get_major_spacing()
    minor_length = params.minor_length_mm
    major_length = params.major_length_mm

    items: list[Item] = []
    item_index = 0

    x_origin = local_x_min
    y_origin = local_y_min

    edges_set = set(edges)

    label_offset = compute_label_offset(major_length, params.label_height_mm, params.label_offset_mm)
    label_index = 0

    has_left = "left" in edges_set
    has_bottom = "bottom" in edges_set

    label_spacing = major_spacing * params.label_interval

    if "bottom" in edges_set or "top" in edges_set:
        first_major = True
        for x, is_major in measurement_ticks(x_origin, local_x_max, minor_spacing, major_spacing, params.minor_ticks):
            tick_length = major_length if is_major else minor_length

            if "bottom" in edges_set:
                new_items = create_engraved_line(
                    (x, local_y_min),
                    (x, local_y_min + tick_length),
                    "bottom",
                    domain,
                    params.depth_mm,
                    shape_id_prefix,
                    item_index,
                )
                items.extend(new_items)
                item_index += len(new_items)

            if "top" in edges_set:
                new_items = create_engraved_line(
                    (x, local_y_max),
                    (x, local_y_max - tick_length),
                    "top",
                    domain,
                    params.depth_mm,
                    shape_id_prefix,
                    item_index,
                )
                items.extend(new_items)
                item_index += len(new_items)

            if is_major:
                value = tick_value(x - x_origin)
                skip_label = first_major and has_left and value == 0
                if (
                    value >= 0
                    and not skip_label
                    and params.labels
                    and should_label(value, params.label_start, label_spacing)
                ):
                    if "bottom" in edges_set:
                        new_items = create_label_items(
                            (x, local_y_min - label_offset),
                            value,
                            "horizontal",
                            domain,
                            params.depth_mm,
                            params.label_height_mm,
                            shape_id_prefix,
                            label_index,
                        )
                        items.extend(new_items)
                        label_index += 1
                    if "top" in edges_set:
                        new_items = create_label_items(
                            (x, local_y_max + label_offset),
                            value,
                            "horizontal",
                            domain,
                            params.depth_mm,
                            params.label_height_mm,
                            shape_id_prefix,
                            label_index,
                        )
                        items.extend(new_items)
                        label_index += 1
                first_major = False

    if "left" in edges_set or "right" in edges_set:
        first_major = True
        for y, is_major in measurement_ticks(y_origin, local_y_max, minor_spacing, major_spacing, params.minor_ticks):
            tick_length = major_length if is_major else minor_length

            if "left" in edges_set:
                new_items = create_engraved_line(
                    (local_x_min, y),
                    (local_x_min + tick_length, y),
                    "left",
                    domain,
                    params.depth_mm,
                    shape_id_prefix,
                    item_index,
                )
                items.extend(new_items)
                item_index += len(new_items)

            if "right" in edges_set:
                new_items = create_engraved_line(
                    (local_x_max, y),
                    (local_x_max - tick_length, y),
                    "right",
                    domain,
                    params.depth_mm,
                    shape_id_prefix,
                    item_index,
                )
                items.extend(new_items)
                item_index += len(new_items)

            if is_major:
                value = tick_value(y - y_origin)
                skip_label = first_major and has_bottom and value == 0
                if (
                    value >= 0
                    and not skip_label
                    and params.labels
                    and should_label(value, params.label_start, label_spacing)
                ):
                    if "left" in edges_set:
                        new_items = create_label_items(
                            (local_x_min - label_offset, y),
                            value,
                            "vertical",
                            domain,
                            params.depth_mm,
                            params.label_height_mm,
                            shape_id_prefix,
                            label_index,
                            "center",
                            "bottom",
                        )
                        items.extend(new_items)
                        label_index += 1
                    if "right" in edges_set:
                        new_items = create_label_items(
                            (local_x_max + label_offset, y),
                            value,
                            "vertical",
                            domain,
                            params.depth_mm,
                            params.label_height_mm,
                            shape_id_prefix,
                            label_index,
                            "center",
                            "top",
                        )
                        items.extend(new_items)
                        label_index += 1
                first_major = False

    validate_items_generated(items, allow_empty, generator_name)

    return items


__all__ = [
    "compute_label_offset",
    "create_engraved_line",
    "create_label_items",
    "measurement_items",
    "measurement_ticks",
    "should_label",
    "tick_value",
    "validate_items_generated",
]
