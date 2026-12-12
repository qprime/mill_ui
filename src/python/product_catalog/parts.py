from __future__ import annotations

import hashlib
from collections import Counter
from dataclasses import asdict, dataclass, fields, is_dataclass, replace
from typing import Any

from adapters.ast_to_removal import ast_to_removal_intents
from layout_ast.layout import LayoutAST, Sheet
from pml.yaml_parser import PMLParseError, parse_template_yaml
from resolution.layout_resolver import LayoutResolver, ResolutionAssertionError
from templates.loader import bind_template

from .library import Catalog, Style, _yaml, digest, dimension


@dataclass(frozen=True)
class ConfiguredPart:
    style: Style
    parameters: dict[str, float | str]
    pins: dict[str, dict[str, Any]]
    layout: LayoutAST

    def record(self) -> dict[str, Any]:
        """Identity and resolved dimensions, independent of installation and placement."""
        return {
            "style": self.style.reference,
            "revision": self.style.revision,
            "sha256": self.style.sha256,
            "dependencies": self.pins,
            "parameters_mm": self.parameters,
            "material": self.layout.sheet.material,
            "thickness_mm": self.layout.sheet.thickness_mm,
            "geometry_sha256": digest([asdict(item) for item in self.layout.items]),
        }


def _check_assets(node: Any, assets: set[str]) -> None:
    # Check bound values, including paths introduced by component arguments.
    if isinstance(node, tuple):
        for child in node:
            _check_assets(child, assets)
    elif is_dataclass(node) and not isinstance(node, type):
        for field in fields(node):
            value = getattr(node, field.name)
            if field.name == "image_path":
                raise ValueError(f"Catalog: heightfields are unsupported, got {value!r}")
            if field.name == "svg_path" and value.lower().endswith(".svg") and value not in assets:
                raise ValueError(f"Catalog: missing declared SVG dependency {value!r}")
            _check_assets(value, assets)


def _check_layout(style: Style, layout: LayoutAST) -> None:
    sheet = layout.sheet
    for item in layout.items:
        if item.kind != "shape" or not item.geometry or "islands" in item.geometry.data:
            raise ValueError(
                f"{style.reference}: expected part-local shape geometry, got {item.shape_id} with {item.kind} or sheet islands"
            )
    features = [item for item in layout.items if item.feature is not None]
    counts = Counter(i.feature.type for i in features if i.feature)
    if layout.unresolved_features or counts != style.features:
        raise ValueError(
            f"{style.reference}: expected features {style.features}, got {dict(counts)} and {layout.unresolved_features}"
        )
    warnings: list[str] = []
    intents = ast_to_removal_intents(layout, warnings)
    if warnings or len(intents) != len(features):
        raise ValueError(f"{style.reference}: incomplete removal intent, got {warnings}")
    for item, intent in zip(features, intents, strict=True):
        feature = item.feature
        assert feature is not None
        bounds = intent.bounds
        if (
            feature.face != "front"
            or feature.tab_count is not None
            or feature.onion_skin_mm is not None
            or feature.feeds_override
            or feature.dogbone
            or feature.dogbone_corners is not None
            or feature.dogbone_reference_point is not None
            or feature.rest
        ):
            raise ValueError(f"{style.reference}: expected front design without setup overrides, got {feature}")
        if not (
            0 <= bounds.x_min <= bounds.x_max <= sheet.width_mm and 0 <= bounds.y_min <= bounds.y_max <= sheet.height_mm
        ):
            raise ValueError(f"{style.reference}: {item.shape_id} must fit finished size, got {bounds}")
        if feature.type == "profile":
            if (
                not feature.is_through
                or feature.side != "outside"
                or (bounds.x_min, bounds.y_min, bounds.x_max, bounds.y_max) != (0, 0, sheet.width_mm, sheet.height_mm)
            ):
                raise ValueError(
                    f"{style.reference}: expected full-size outside through profile, got {feature} at {bounds}"
                )
        elif feature.is_through or not 0 < feature.depth_mm < sheet.thickness_mm:
            raise ValueError(
                f"{style.reference}: {item.shape_id} depth must be within {sheet.thickness_mm}mm, got {feature.depth_mm}mm"
            )


def configure(
    catalog: Catalog,
    reference: str,
    revision: int,
    inputs: dict[str, Any],
    *,
    material: str | None = None,
    thickness_mm: float | None = None,
    pinned: dict[str, Any] | None = None,
) -> ConfiguredPart:
    style = catalog.inspect(reference, revision)
    if pinned is not None and (pinned.get("style"), pinned.get("revision"), pinned.get("sha256")) != (
        reference,
        revision,
        style.sha256,
    ):
        raise ValueError(f"Catalog: changed pinned style {reference} revision {revision}")
    if material is not None and material != style.material:
        raise ValueError(f"{reference}: material must be {style.material}, got {material!r}")
    if thickness_mm is not None and dimension(thickness_mm) != style.thickness_mm:
        raise ValueError(f"{reference}: thickness must be {style.thickness_mm}mm, got {thickness_mm}mm")
    values = style.parameters(inputs)
    sheet = Sheet(values.pop("width"), values.pop("height"), style.thickness_mm, material=style.material)
    root, sources = catalog.sources(style)
    pins = {}
    components = {}
    assets = set()
    for dep in style.dependencies:
        raw = sources[dep.name]
        pins[dep.name] = {"file": dep.file, "revision": dep.revision, "sha256": hashlib.sha256(raw).hexdigest()}
        if pinned is not None and pinned.get("dependencies", {}).get(dep.name) != pins[dep.name]:
            raise ValueError(f"{reference}: changed pinned {dep.name} revision {dep.revision} ({dep.file})")
        if dep.name.startswith("component:"):
            components[dep.name.split(":")[1]] = _yaml(raw, dep.name)
        if dep.name.startswith("asset:"):
            assets.add(dep.file)
    try:
        raw_text = sources["family"].decode()
        ast, params = bind_template(parse_template_yaml(raw_text), raw_text, values, sheet, components=components)
        if ast.root is None:
            raise ValueError(f"{reference}: expected a Template body, got none")
        _check_assets(ast.root, assets)
        layout = LayoutResolver(replace(ast, source_dir=str(root))).resolve()
        _check_layout(style, layout)
    except (PMLParseError, ResolutionAssertionError, ValueError) as exc:
        raise ValueError(f"{reference} revision {revision}: {exc}") from exc
    part = ConfiguredPart(style, params, pins, layout)
    if pinned is not None and part.record() != pinned:
        raise ValueError(f"{reference}: pinned definition, inputs or geometry differ for revision {revision}")
    return part
