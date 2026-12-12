from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

import templates
from pml.yaml_parser import parse_dimension

DEMO = Path(templates.__file__).resolve().parent
_SIZE = {"width", "height"}


def outside_checkout(path: Path) -> Path:
    resolved = path.resolve()
    for parent in (resolved, *resolved.parents):
        if parent == DEMO.parent or (parent / "src/python/templates/shaker.pml.yml").is_file():
            raise ValueError(f"Catalog: use a shop location outside the Mill UI checkout, got {path}")
    return resolved


def output_directory(path: Path) -> Path:
    directory = outside_checkout(path)
    if directory.exists() and (not directory.is_dir() or any(directory.iterdir())):
        raise ValueError(f"Catalog: expected a new or empty output directory, got {path}")
    return directory


def digest(value: Any) -> str:
    try:
        encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Content identity requires finite JSON values, got {exc}") from exc
    return hashlib.sha256(encoded.encode()).hexdigest()


def _mapping(value: Any, context: str, required: str = "", optional: str = "") -> dict[str, Any]:
    if not isinstance(value, dict) or not all(isinstance(key, str) for key in value):
        raise ValueError(f"Catalog: {context} must be a mapping with string keys, got {value!r}")
    if required:
        missing = set(required.split()) - value.keys()
        unknown = value.keys() - set((required + " " + optional).split())
        if missing or unknown:
            raise ValueError(f"Catalog: {context} missing {sorted(missing)}, unknown keys {sorted(unknown)}")
    return value


def _yaml(raw: bytes, context: str) -> dict[str, Any]:
    try:
        return _mapping(YAML(typ="safe").load(raw), context)
    except YAMLError as exc:
        raise ValueError(f"Catalog: invalid {context} YAML, got {exc}") from exc


def _positive_int(value: Any, field: str) -> int:
    if type(value) is not int or value < 1:
        raise ValueError(f"Catalog: {field} must be a positive integer, got {value!r}")
    return value


def _id(value: Any, context: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", value):
        raise ValueError(f"Catalog: {context} requires a lowercase identifier, got {value!r}")
    return value


def dimension(value: Any) -> float:
    mm = parse_dimension(value)
    if isinstance(value, bool) or not math.isfinite(mm) or mm <= 0:
        raise ValueError(f"Catalog: expected a finite positive dimension, got {value!r}")
    return mm


def _dimensions(value: Any, context: str) -> dict[str, float]:
    return {key: dimension(v) for key, v in _mapping(value, context).items()}


@dataclass(frozen=True)
class Dependency:
    name: str
    file: str
    revision: int

    def read(self, root: Path) -> bytes:
        path = (root / self.file).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            raise ValueError(f"Catalog: missing or external {self.name} revision {self.revision} ({self.file})")
        return path.read_bytes()


def _dependency(name: str, entry: Any) -> Dependency:
    data = _mapping(entry, name, "file revision")
    file = data["file"]
    if not isinstance(file, str) or Path(file).is_absolute() or ".." in Path(file).parts:
        raise ValueError(f"Catalog: {name} requires a library-relative file, got {file!r}")
    return Dependency(name, file, _positive_int(data["revision"], name + " revision"))


def _dependencies(data: dict[str, Any]) -> tuple[Dependency, ...]:
    result = [_dependency("family", data["family"])]
    components = _mapping(data.get("components", {}), "components")
    for name in sorted(components):
        result.append(_dependency("component:" + _id(name, "component"), components[name]))
    assets = data.get("assets", [])
    if not isinstance(assets, list):
        raise ValueError(f"Catalog: assets must be a list, got {assets!r}")
    for entry in assets:
        dep = _dependency("asset", entry)
        result.append(Dependency("asset:" + dep.file, dep.file, dep.revision))
    if len({dep.name for dep in result}) != len(result):
        raise ValueError("Catalog: expected unique asset files, got duplicate entries")
    return tuple(result)


@dataclass(frozen=True)
class Style:
    reference: str
    revision: int
    name: str
    representative: dict[str, float]
    material: str
    thickness_mm: float
    inputs: dict[str, tuple[float, float]]
    defaults: dict[str, float]
    locked: dict[str, float]
    features: dict[str, int]
    dependencies: tuple[Dependency, ...]
    sha256: str

    def parameters(self, supplied: dict[str, Any]) -> dict[str, float]:
        values = {**self.defaults, **_mapping(supplied, "inputs")}
        if invalid := values.keys() - self.inputs.keys():
            raise ValueError(
                f"{self.reference}: unknown or locked inputs {sorted(invalid)}, allowed {sorted(self.inputs)}"
            )
        if missing := self.inputs.keys() - values.keys():
            raise ValueError(f"{self.reference}: missing finished dimensions {sorted(missing)}")
        normalized = _dimensions(values, "inputs")
        for key, mm in normalized.items():
            low, high = self.inputs[key]
            if not low <= mm <= high:
                raise ValueError(f"{self.reference}: {key} must be {low:g}..{high:g}mm, got {mm:g}mm")
        return {**self.locked, **normalized}


def _limits(data: dict[str, Any]) -> dict[str, tuple[float, float]]:
    ranges = {}
    for key, pair in _mapping(data["inputs"], "inputs").items():
        if not isinstance(pair, list) or len(pair) != 2 or dimension(pair[0]) > dimension(pair[1]):
            raise ValueError(f"Catalog: {key} expects [minimum, maximum], got {pair!r}")
        ranges[key] = (dimension(pair[0]), dimension(pair[1]))
    return ranges


def _style(catalog: str, entry: Any) -> Style:
    data = _mapping(
        entry,
        "style",
        "id revision name representative material thickness family inputs features",
        "defaults locked components assets",
    )
    if not isinstance(data["id"], str):
        raise ValueError(f"Catalog: expected a style ID, got {data['id']!r}")
    reference = catalog + ":" + "/".join(_id(part, "style") for part in data["id"].split("/"))
    name = data["name"]
    if not isinstance(name, str) or not name.strip():
        raise ValueError(f"{reference}: expected display name, got {name!r}")
    inputs = _limits(data)
    defaults = _dimensions(data.get("defaults", {}), "defaults")
    locked = _dimensions(data.get("locked", {}), "locked")
    if defaults.keys() & _SIZE or inputs.keys() != _SIZE | defaults.keys() or locked.keys() & inputs.keys():
        raise ValueError(f"{reference}: inputs must be width, height and unlocked defaults, got {sorted(inputs)}")
    features = _mapping(data["features"], "features")
    counts = {key: _positive_int(count, key) for key, count in features.items()}
    if counts.get("profile") != 1 or counts.keys() - {"profile", "pocket", "engrave", "hole"}:
        raise ValueError(f"{reference}: expected one profile and front details, got {counts}")
    style = Style(
        reference,
        _positive_int(data["revision"], "revision"),
        name,
        _dimensions(_mapping(data["representative"], "representative", "width height"), "representative"),
        _id(data["material"], "material"),
        dimension(data["thickness"]),
        inputs,
        defaults,
        locked,
        counts,
        _dependencies(data),
        digest(data),
    )
    style.parameters(style.representative)
    return style


class Catalog:
    """An explicit, in-memory index. Each lookup rechecks its library and source files."""

    def __init__(self, directories: Iterable[Path] = (DEMO,)):
        self._roots: dict[str, Path] = {}
        self._styles: dict[tuple[str, int], Style] = {}
        for directory in directories:
            root = directory.resolve()
            if root != DEMO:
                outside_checkout(root)
            catalog, entries = self._manifest(root)
            if catalog in self._roots or (catalog == "demo" and root != DEMO):
                raise ValueError(f"Catalog: duplicate or reserved catalog ID {catalog!r}")
            self._roots[catalog] = root
            for entry in entries:
                style = _style(catalog, entry)
                key = style.reference, style.revision
                if key in self._styles:
                    raise ValueError(f"Catalog: duplicate style {style.reference} revision {style.revision}")
                self._styles[key] = style

    @staticmethod
    def _manifest(root: Path) -> tuple[str, list[Any]]:
        raw = Dependency("manifest", "catalog.yml", 1).read(root)
        data = _mapping(_yaml(raw, "manifest"), "manifest", "format catalog styles")
        if _positive_int(data["format"], "format") != 1 or not isinstance(data["styles"], list) or not data["styles"]:
            raise ValueError("Catalog: expected format 1 with at least one style")
        return _id(data["catalog"], "catalog"), [_mapping(entry, "style") for entry in data["styles"]]

    def styles(self) -> tuple[Style, ...]:
        return tuple(self._styles[key] for key in sorted(self._styles))

    def inspect(self, reference: str, revision: int) -> Style:
        _positive_int(revision, "revision")
        if not isinstance(reference, str) or ":" not in reference:
            raise ValueError(f"Catalog: ambiguous style, expected catalog:style, got {reference!r}")
        style = self._styles.get((reference, revision))
        if style is None:
            raise ValueError(f"Catalog: unavailable {reference} revision {revision}")
        return style

    def sources(self, style: Style) -> tuple[Path, dict[str, bytes]]:
        catalog, style_id = style.reference.split(":")
        root = self._roots[catalog]
        current, entries = self._manifest(root)
        matches = [
            entry for entry in entries if entry.get("id") == style_id and entry.get("revision") == style.revision
        ]
        if current != catalog or len(matches) != 1 or digest(matches[0]) != style.sha256:
            raise ValueError(f"Catalog: changed or missing {style.reference} revision {style.revision}")
        return root, {dep.name: dep.read(root) for dep in style.dependencies}
