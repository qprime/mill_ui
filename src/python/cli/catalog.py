"""List, inspect and preview explicitly selected local product catalogs."""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from html import escape
from pathlib import Path

from export.blueprint_svg import render_blueprint_svg
from product_catalog.library import DEMO, Catalog, output_directory
from product_catalog.parts import ConfiguredPart, configure

# A full-size part has no spare sheet area for stacked dimensions.
_PREVIEW_PADDING_MM = 70.0


def write_previews(parts: list[ConfiguredPart], directory: Path) -> Path:
    directory = output_directory(directory)
    figures = []
    drawings = []
    for index, part in enumerate(parts, 1):
        style, sheet = part.style, part.layout.sheet
        filename = f"part-{index}.svg"
        drawings.append((filename, render_blueprint_svg(part.layout, padding_mm=_PREVIEW_PADDING_MM)))
        figures.append(
            f"<article><h2>{escape(style.name)}</h2><code>{escape(style.reference)} · r{style.revision}</code>"
            f"<p>{sheet.width_mm:g} &times; {sheet.height_mm:g} mm · {sheet.thickness_mm:g} mm {escape(sheet.material.upper())}</p>"
            f'<a href="{filename}"><img alt="{escape(style.name)} blueprint" src="{filename}"></a></article>'
        )
    header = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Mill UI · Door collection</title>
<style>
body{max-width:1500px;margin:auto;padding:2rem;background:#f5f3ec;color:#192d32;font:16px system-ui}
main{display:grid;gap:1.2rem;grid-template-columns:repeat(auto-fit,minmax(min(290px,100%),1fr))}
article{padding:1rem;background:white;border-top:4px solid #22766d}
h2{margin:0 0 .4rem}img{width:100%;display:block}code{color:#356665}
</style><h1>Door collection</h1>
<p>Finished sizes · Select a drawing for dimensions. Design preview only. Setup and machining require compilation and review.</p>
<main>"""
    directory.mkdir(parents=True, exist_ok=True)
    for filename, svg in drawings:
        (directory / filename).write_text(svg, encoding="utf-8")
    index_path = directory / "index.html"
    index_path.write_text(header + "\n".join(figures) + "</main></html>\n", encoding="utf-8")
    return index_path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", action="append", default=[], type=Path, help="add an external catalog directory")
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("list")
    inspect = commands.add_parser("inspect")
    preview = commands.add_parser("preview")
    collection = commands.add_parser("collection")
    for command in (inspect, preview):
        command.add_argument("style")
        command.add_argument("--revision", type=int, required=True)
    for command in (collection, preview):
        command.add_argument("-o", "--output", required=True, type=Path)
        command.add_argument("--width")
        command.add_argument("--height")
    preview.add_argument("--input", action="append", default=[], metavar="NAME=MM")
    args = parser.parse_args()
    try:
        catalog = Catalog([DEMO, *args.catalog])
        if args.action == "list":
            for style in catalog.styles():
                print(f"{style.reference}\t{style.revision}\t{style.name}")
            return
        if args.action == "inspect":
            print(json.dumps(asdict(catalog.inspect(args.style, args.revision)), indent=2))
            return
        if (args.width is None) != (args.height is None):
            parser.error("supply both finished width and height")
        selected = catalog.styles() if args.action == "collection" else (catalog.inspect(args.style, args.revision),)
        parts = []
        for style in selected:
            inputs = dict(style.representative) if args.width is None else {"width": args.width, "height": args.height}
            for argument in getattr(args, "input", []):
                key, separator, value = argument.partition("=")
                if not separator or key in inputs:
                    parser.error(f"expected unique NAME=MM, got {argument!r}")
                inputs[key] = value
            parts.append(configure(catalog, style.reference, style.revision, inputs))
        print(write_previews(parts, args.output))
    except (ValueError, OSError) as exc:
        parser.exit(1, f"Error: {exc}\n")


if __name__ == "__main__":
    main()
