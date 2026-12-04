from __future__ import annotations

from xml.etree.ElementTree import Element, SubElement, tostring

from cam.planner.passes.pen import POSITION_PRECISION, PenPlan
from domains.domain import Bounds2D
from layout_ast.layout import Sheet

_PADDING_MM = 2.0
_LABEL_HEIGHT_MM = 6.0
_LABEL_SIZE_MM = 3.0
_LABEL_MIN_WIDTH_MM = 92.0


def render_pen_preview(plan: PenPlan, sheet: Sheet, start: str, *, show_start_label: bool) -> str:
    strokes = plan.strokes
    bounds = Bounds2D.from_points(point for stroke in strokes for point in stroke)
    padding = plan.tool.diameter / 2 + _PADDING_MM
    left = min(0.0, bounds.x_min - padding)
    right = max(sheet.width_mm, bounds.x_max + padding)
    top = min(0.0, sheet.height_mm - bounds.y_max - padding)
    bottom = max(sheet.height_mm, sheet.height_mm - bounds.y_min + padding)
    if show_start_label:
        top -= _LABEL_HEIGHT_MM
        right = max(right, left + _LABEL_MIN_WIDTH_MM)
    width, height = right - left, bottom - top
    svg = Element(
        "svg",
        {
            "xmlns": "http://www.w3.org/2000/svg",
            "width": f"{width}mm",
            "height": f"{height}mm",
            "viewBox": f"{left} {top} {width} {height}",
        },
    )
    SubElement(svg, "title").text = start
    marks = SubElement(
        svg,
        "g",
        {
            "transform": f"translate(0,{sheet.height_mm}) scale(1,-1)",
            "fill": "none",
            "stroke": "black",
            "stroke-width": str(float(plan.tool.diameter)),
            "stroke-linecap": "round",
            "stroke-linejoin": "round",
        },
    )
    for stroke in strokes:
        points = " ".join(f"{x:.{POSITION_PRECISION}f},{y:.{POSITION_PRECISION}f}" for x, y in stroke)
        SubElement(marks, "polyline", {"points": points})
    if show_start_label:
        SubElement(
            svg,
            "text",
            {"x": str(left + _PADDING_MM), "y": str(top + 2 * _PADDING_MM), "font-size": str(_LABEL_SIZE_MM)},
        ).text = start
    return tostring(svg, encoding="unicode") + "\n"
