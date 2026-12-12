from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

from ir.removal_intent import RemovalIntent
from layout_ast.layout import LayoutAST

if TYPE_CHECKING:
    from cam.planner.passes.tools import ToolSelection


def render_blueprint_svg(
    layout_ast: LayoutAST,
    removal_intents: Sequence[RemovalIntent] | None = None,
    theme: str = "dark",
    y_origin: str = "back",
    view_face: str = "front",
    edge_tools: Sequence[ToolSelection] | None = None,
    *,
    padding_mm: float | None = None,
) -> str:
    from adapters.layoutast_to_ir import layoutast_to_diagram_ir
    from diagram_ir.diagram import ViewportSpec
    from diagram_render import render_diagram_svg
    from diagram_render.render_svg import DIAGRAM_THEMES

    kerf_width = 0.0
    if layout_ast.kerf_width_mm is not None:
        kerf_width = float(layout_ast.kerf_width_mm)

    diagram_ir = layoutast_to_diagram_ir(
        ast=layout_ast,
        y_origin=y_origin,
        show_dimensions=getattr(layout_ast.sheet, "show_dimensions", True),
        show_toolpaths=True,
        kerf_width_mm=kerf_width,
        view_face=view_face,
        edge_tools=edge_tools,
        removal_intents=removal_intents,
    )

    diagram_theme = DIAGRAM_THEMES.get(theme, DIAGRAM_THEMES["dark"])

    return render_diagram_svg(
        diagram=diagram_ir,
        viewport=ViewportSpec(y_flip=False)
        if padding_mm is None
        else ViewportSpec(y_flip=False, padding_mm=padding_mm),
        theme=diagram_theme,
    )


render_blueprint_svg_via_ir = render_blueprint_svg


__all__ = [
    "render_blueprint_svg",
    "render_blueprint_svg_via_ir",
]
