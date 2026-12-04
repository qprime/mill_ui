from __future__ import annotations

import argparse
import re
from io import BytesIO
from math import ceil, floor, isfinite
from pathlib import Path
from xml.etree import ElementTree as ET

import tinycss2
from shapely import get_parts
from shapely.geometry import LineString, Polygon
from svgelements import SVG, Group, Matrix, Shape, Use
from svgelements import Path as VectorPath
from svgelements import Polygon as VectorPolygon

from generators.svg.parser import parse_svg_path, polylines_bounds

SVG_NS = "http://www.w3.org/2000/svg"
SVG_TAG = f"{{{SVG_NS}}}"
SVG_METADATA = {f"{SVG_TAG}{tag}" for tag in ("defs", "desc", "metadata", "style", "title")}
XLINK = "{http://www.w3.org/1999/xlink}href"
BORDER_MM = 12.0
PEN_MARK_WIDTH_MM = 0.5
PEN_FILL_SPACING_MM = 0.4


def classes(element):
    return set(element.values.get("class", "").split())


def glyph_reference(element):
    return element.get("href") or element.get(XLINK) or ""


def validate_css_declarations(content, allowed: dict[str, str]) -> bool:
    hides_placeholders = False
    for declaration in tinycss2.parse_declaration_list(content, skip_whitespace=True, skip_comments=True):
        if declaration.type != "declaration":
            raise ValueError("Unsupported score SVG CSS. Flatten styles to unclipped vector paths before preparing.")
        name = declaration.lower_name
        if name in {"font-style", "font-weight"}:
            continue
        value = tinycss2.serialize(declaration.value).strip().lower()
        if allowed.get(name) != value:
            raise ValueError(f"Unsupported score SVG CSS property {name!r}. Flatten styles to unclipped vector paths.")
        hides_placeholders |= name == "visibility"
    return hides_placeholders


def validate_styles(root: ET.Element) -> bool:
    root_id = root.get("id", "")
    has_css_id = re.fullmatch(r"[a-zA-Z_][\w-]*", root_id) is not None
    scope = f"#{root_id}"
    stroke_selectors = ", ".join(f"{scope} {tag}" for tag in ("ellipse", "path", "polygon", "polyline", "rect"))
    verovio_styles = {
        stroke_selectors: {"stroke": "currentcolor"},
        f"{scope} g.cursor": {"fill": "dodgerblue", "color": "dodgerblue"},
        f"{scope} g.cursor.chord": {"fill": "limegreen", "color": "limegreen"},
        f"{scope} g.placeholder": {"visibility": "hidden"},
    }
    hides_placeholders = False
    for node in root.iter():
        if "style" in node.attrib:
            validate_css_declarations(node.attrib["style"], {})
        if node.tag != f"{SVG_TAG}style":
            continue
        if node.get("type", "text/css") != "text/css" or node.get("media", "all") != "all":
            raise ValueError(
                "Unsupported score SVG stylesheet type or media. Flatten styles to unclipped vector paths."
            )
        for rule in tinycss2.parse_stylesheet(node.text or "", skip_whitespace=True, skip_comments=True):
            if rule.type != "qualified-rule":
                raise ValueError("Unsupported score SVG stylesheet rule. Flatten styles to unclipped vector paths.")
            selectors = ", ".join(
                " ".join(selector.split()) for selector in tinycss2.serialize(rule.prelude).split(",")
            )
            allowed = verovio_styles.get(selectors, {}) if has_css_id else {}
            hides_placeholders |= validate_css_declarations(rule.content, allowed)
    return hides_placeholders


def validate_visible_marks(node: ET.Element) -> None:
    if node.tag in SVG_METADATA or node.get("display", "").strip() == "none":
        return
    if node.tag not in {f"{SVG_TAG}g", f"{SVG_TAG}svg"}:
        tag = node.tag.rsplit("}", 1)[-1]
        text = " ".join("".join(node.itertext()).split())
        mark = f"<{tag}> {text!r}" if text else f"<{tag}>"
        raise ValueError(
            f"Unsupported visible score mark {mark} outside a measure. Convert the full score to paths and use SvgStamp directly."
        )
    system = node.tag == f"{SVG_TAG}g" and "system" in node.get("class", "").split()
    for child in node:
        if not (system and child.tag == f"{SVG_TAG}g" and "measure" in child.get("class", "").split()):
            validate_visible_marks(child)


def validate_source(source: Path) -> ET.Element:
    document = ET.iterparse(source, events=("pi",))
    for _, instruction in document:
        if instruction.text and instruction.text.split(maxsplit=1)[0] == "xml-stylesheet":
            raise ValueError("Unsupported score SVG external stylesheet. Flatten styles to unclipped vector paths.")
    root = document.root
    if root.tag != f"{SVG_TAG}svg":
        raise ValueError("Export a one-system score as an SVG with Verovio.")
    tags = {"clipPath", "filter", "image", "mask", "foreignObject", "link"}
    attributes = {"clip-path", "filter", "mask", "transform-origin", "transform-box", "visibility"}
    for node in root.iter():
        tag = node.tag.rsplit("}", 1)[-1]
        if tag in tags or attributes & node.attrib.keys():
            raise ValueError(f"Unsupported score SVG geometry <{tag}>. Export the notation as unclipped vector paths.")

    if validate_styles(root):
        for parent in list(root.iter()):
            for child in list(parent):
                if child.tag == f"{SVG_TAG}g" and "placeholder" in child.get("class", "").split():
                    parent.remove(child)
    validate_visible_marks(root)

    definitions = {
        node.get("id"): node
        for definition in root.findall(f".//{{{SVG_NS}}}defs")
        for node in definition.iter()
        if node.get("id")
    }
    for node in root.findall(f".//{{{SVG_NS}}}use"):
        reference = glyph_reference(node)
        definition = definitions.get(reference[1:]) if reference.startswith("#") else None
        if definition is None or {part.tag.rsplit("}", 1)[-1] for part in definition.iter()} - {"g", "path"}:
            raise ValueError(
                f"Unsupported or missing glyph reference {reference!r}. Export with embedded Verovio glyphs."
            )
        if not any(part.get("d") for part in definition.iter(f"{{{SVG_NS}}}path")):
            raise ValueError(f"Glyph reference {reference!r} has no path geometry. Re-export the score.")
    return root


def measure_paths(group, parents=frozenset(), glyph=""):
    parent_classes = classes(group)
    ancestry = parents | parent_classes
    for element in group:
        if isinstance(element, Use):
            yield from measure_paths(element, ancestry, glyph_reference(element.values))
        elif isinstance(element, Group):
            yield from measure_paths(element, ancestry, glyph)
        elif isinstance(element, Shape):
            vector = VectorPath(element).reify()
            if len(vector) > 1:
                filled = ("notehead" in ancestry and glyph.startswith("#E0A4-")) or (
                    isinstance(element, VectorPolygon) and "beam" in parent_classes
                )
                staff = "staff" in parent_classes and vector.bbox()[1] == vector.bbox()[3]
                yield vector, filled, staff
        else:
            tag = element.values.get("tag", type(element).__name__)
            raise ValueError(f"Unsupported score mark <{tag}> in a measure. Prepare the music as vector paths first.")


def svg_text(paths: list[str], frame: tuple[float, float, float, float], *, filled: bool) -> str:
    x0, y0, x1, y1 = frame
    width, height = x1 - x0, y1 - y0
    root = ET.Element(
        "svg",
        {
            "xmlns": SVG_NS,
            "width": f"{width:.6f}mm",
            "height": f"{height:.6f}mm",
            "viewBox": f"{x0:.6f} {y0:.6f} {width:.6f} {height:.6f}",
        },
    )
    style = {"fill": "black"} if filled else {"fill": "none", "stroke": "black", "stroke-width": "0.35"}
    for path in paths:
        ET.SubElement(root, "path", {"d": path, **style})
    ET.indent(root)
    return ET.tostring(root, encoding="unicode") + "\n"


def bounds(paths: list[str]) -> tuple[float, float, float, float]:
    return polylines_bounds([line for path in paths for line in parse_svg_path(path, tolerance=0.1)])


def pen_fill_paths(fills: list[str]) -> list[str]:
    strokes = []
    for path in fills:
        rings = parse_svg_path(path, tolerance=0.1)
        if len(rings) != 1 or rings[0][0] != rings[0][-1]:
            raise ValueError("Each filled notehead or beam must be one closed outline. Re-export with Bravura glyphs.")
        region = Polygon(rings[0])
        if not region.is_valid:
            raise ValueError("A filled notehead or beam has an invalid outline. Re-export with Bravura glyphs.")
        interior = region.buffer(-PEN_MARK_WIDTH_MM / 2)
        if interior.is_empty:
            continue
        left, top, right, bottom = interior.bounds
        for row in range(ceil(top / PEN_FILL_SPACING_MM), floor(bottom / PEN_FILL_SPACING_MM) + 1):
            y = row * PEN_FILL_SPACING_MM
            cross_section = LineString([(left, y), (right, y)]).intersection(interior)
            for segment in get_parts(cross_section):
                if isinstance(segment, LineString) and segment.length >= 0.01:
                    x0, _ = segment.coords[0]
                    x1, _ = segment.coords[-1]
                    strokes.append(f"M {x0:.6f},{y:.6f} L {x1:.6f},{y:.6f}")
    return strokes


def pml_text(
    path: str, artwork: tuple[float, float, float, float], frame: tuple[float, float, float, float], feature: str
) -> str:
    x0, y0, x1, y1 = artwork
    fx0, fy0, fx1, fy1 = frame
    width, height = fx1 - fx0 + 2 * BORDER_MM, fy1 - fy0 + 2 * BORDER_MM
    center_x = BORDER_MM + (x0 + x1) / 2 - fx0
    center_y = BORDER_MM + fy1 - (y0 + y1) / 2
    return f"""project: Sheet music {feature}

Sheet: {{width: {width:.6f}mm, height: {height:.6f}mm, thickness: 6mm, material: mdf}}

children:
  - Rect:
      at: {{x: {center_x:.6f}mm, y: {center_y:.6f}mm, width: {x1 - x0 + 1:.6f}mm, height: {y1 - y0 + 1:.6f}mm}}
      children:
        - SvgStamp: {{path: {path}, scale: none, svg_unit: 1, feature: {feature}, depth: 0.3mm}}
"""


def prepare(source: Path, staff_width: float) -> dict[str, str]:
    if not isfinite(staff_width) or staff_width <= 0:
        raise ValueError("The staff width must be a finite number of millimeters greater than zero.")
    root = validate_source(source)
    svg = SVG.parse(BytesIO(ET.tostring(root)), reify=True)
    systems = [element for element in svg.elements() if isinstance(element, Group) and "system" in classes(element)]
    if len(systems) != 1:
        raise ValueError("Export one system of music per SVG.")
    measures = [element for element in systems[0] if isinstance(element, Group) and "measure" in classes(element)]
    if not measures or any(
        sum(isinstance(element, Group) and "staff" in classes(element) for element in measure) != 1
        for measure in measures
    ):
        raise ValueError("Export a score with one staff per measure.")
    artwork = [shape for measure in measures for shape in measure_paths(measure)]
    staff = [vector.bbox() for vector, _, is_staff in artwork if is_staff]
    if not staff or len({round(y0, 6) for _, y0, _, _ in staff}) != 5:
        raise ValueError("Expected five staff lines with positions in the score SVG.")
    x0 = min(box[0] for box in staff)
    x_span = max(box[2] for box in staff) - x0
    if x_span <= 0:
        raise ValueError("The score contains no drawable staff width.")
    y0 = min(vector.bbox()[1] for vector, _, _ in artwork)
    scale = staff_width / x_span
    transform = Matrix(scale, 0, 0, scale, -x0 * scale, -y0 * scale)
    positioned = [((vector * transform).reify().d(), filled) for vector, filled, _ in artwork]
    outline = [path for path, _ in positioned]
    fills = [path for path, filled in positioned if filled]
    frame = bounds(outline)
    files = {
        "notation.svg": svg_text(outline, frame, filled=False),
        "sheet_music.pml.yml": pml_text("notation.svg", frame, frame, "engrave"),
    }
    if fills:
        files["fills.svg"] = svg_text(fills, frame, filled=True)
        files["sheet_music_fills.pml.yml"] = pml_text("fills.svg", bounds(fills), frame, "pocket")
        files["notation-pen.svg"] = svg_text([*outline, *pen_fill_paths(fills)], frame, filled=False)
        files["sheet_music_pen.pml"] = pml_text("notation-pen.svg", frame, frame, "engrave")
    return files


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepare one Verovio SVG system for Mill UI engraving and plotting.")
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path, help="New directory for prepared SVG and PML files")
    parser.add_argument("--staff-width", type=float, default=210.0, help="Physical staff width in mm")
    args = parser.parse_args()
    try:
        files = prepare(args.input, args.staff_width)
        args.output.mkdir(parents=True)
        for name, content in files.items():
            (args.output / name).write_text(content, encoding="utf-8")
    except (ET.ParseError, OSError, ValueError) as error:
        parser.exit(1, f"Score preparation failed: {error}\n")


if __name__ == "__main__":
    main()
