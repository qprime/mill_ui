from __future__ import annotations

from dataclasses import replace

from layout_ast.layout import LayoutAST, Sheet

from .template_expander import placement_to_items
from .types import NestingResult, SheetLayout


def sheet_layout_to_ast(sheet_layout: SheetLayout, *, local_parts: dict[str, LayoutAST] | None = None) -> LayoutAST:
    sheet_spec = sheet_layout.sheet_spec

    sheet = Sheet(
        width_mm=sheet_spec.width_mm,
        height_mm=sheet_spec.height_mm,
        thickness_mm=sheet_spec.thickness_mm,
        margin_mm=sheet_spec.margin_mm,
    )

    all_items = []
    for placement in sheet_layout.placements:
        local = local_parts.get(placement.part_spec.name) if local_parts else None
        items = placement_to_items(placement, sheet_spec.thickness_mm, local=local)
        for item in items:
            if item.placement is None:
                raise ValueError(f"Nested item {item.shape_id} is missing its placement")
            x, y = item.placement.center_xy_mm
            working_placement = replace(
                item.placement, center_xy_mm=(x - sheet_spec.margin_mm, y - sheet_spec.margin_mm)
            )
            all_items.append(replace(item, placement=working_placement))

    return LayoutAST(
        sheet=sheet,
        items=tuple(all_items),
        kerf_width_mm=sheet_spec.kerf_mm,
        config={"nested_instances": tuple(part.instance_name for part in sheet_layout.placements)},
    )


def nesting_result_to_asts(
    result: NestingResult, *, local_parts: dict[str, LayoutAST] | None = None
) -> list[LayoutAST]:
    return [sheet_layout_to_ast(sheet, local_parts=local_parts) for sheet in result.sheets]


__all__ = ["nesting_result_to_asts", "sheet_layout_to_ast"]
