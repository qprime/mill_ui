"""Review and repeat evidence for authored product nests. Never a machining input."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict
from difflib import unified_diff
from importlib.metadata import version
from pathlib import Path
from typing import Any

from adapters.ast_to_removal import ast_to_removal_intents
from cam.compilation import CompilationContext
from cam.pipeline import SheetRun
from cam.planner.passes.tools import ToolCatalog
from nesting.types import NestingResult
from pml.nest_parser import NestJob
from pml.revision_header import build_provenance
from product_catalog.library import digest, outside_checkout
from product_catalog.parts import ConfiguredPart


def read_order(path: Path) -> dict[str, Any]:
    data = json.loads(outside_checkout(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("format") != 1 or not isinstance(data.get("lines"), dict):
        raise ValueError(f"Order: expected a format 1 order record, got {path}")
    return data


def replay_pins(record: dict[str, Any], source: bytes) -> dict[str, Any]:
    if record.get("source_sha256") != hashlib.sha256(source).hexdigest():
        raise ValueError("Order: source differs from the pinned job. Use --compare for a proposed change.")
    pins = {}
    for name, line in record["lines"].items():
        if (
            not isinstance(line, dict)
            or not isinstance(line.get("design"), dict)
            or not isinstance(line["design"].get("dependencies"), dict)
        ):
            raise ValueError(f"Order: missing design pin for {name}")
        pins[name] = line["design"]
    return pins


def _lines(job: NestJob, products: dict[str, ConfiguredPart]) -> dict[str, Any]:
    lines = {}
    for part in job.parts:
        if not part.product:
            continue
        local = products[part.name]
        features = []
        for intent in ast_to_removal_intents(local.layout):
            bounds = intent.bounds
            features.append(
                {
                    "id": intent.original_id,
                    "type": intent.feature_type or intent.hint_type,
                    "face": intent.face,
                    "shape": intent.shape,
                    "width_mm": bounds.x_max - bounds.x_min,
                    "height_mm": bounds.y_max - bounds.y_min,
                    "center_mm": list(bounds.center),
                    "depth_mm": -intent.depth_profile.z_bottom,
                    "geometry_sha256": digest(asdict(intent.shape_geometry)),
                }
            )
        lines[part.name] = {
            "quantity": part.quantity,
            "holding": part.holding.to_dict() if part.holding else {},
            "design": local.record(),
            "features": features,
        }
    return lines


def compare_designs(job: NestJob, products: dict[str, ConfiguredPart], previous: dict[str, Any]) -> str:
    def describe(lines: dict[str, Any]) -> list[str]:
        return json.dumps(lines, indent=2, sort_keys=True).splitlines()

    changes = unified_diff(
        describe(previous["lines"]),
        describe(_lines(job, products)),
        fromfile="reviewed products",
        tofile="proposed products",
        lineterm="",
    )
    return "\n".join(changes) or "No product changes."


def _placements(nesting: NestingResult, job: NestJob) -> list[dict[str, Any]]:
    placed = [
        {
            "line": part.part_spec.name,
            "instance": part.instance_id,
            "sheet": index,
            "center_mm": [part.x_mm, part.y_mm],
            "rotation_deg": 90 if part.rotated else 0,
        }
        for index, sheet in enumerate(nesting.sheets, 1)
        for part in sheet.placements
    ]
    expected = sorted((part.name, i) for part in job.parts for i in range(part.quantity))
    actual = sorted((entry["line"], entry["instance"]) for entry in placed)
    if expected != actual:
        raise ValueError(f"Order: expected placements {expected}, got {actual}")
    return placed


def _check_operations(run: SheetRun, require_svg: bool) -> None:
    result = run.result
    required = [item.shape_id for item in result.ast.items if item.feature is not None]
    planned = {name for operation in result.passes for _, _, ids in operation.move_ranges for name in ids}
    missing = [name for name in required if name not in planned]
    if (
        result.errors
        or missing
        or len(required) != len(set(required))
        or not result.gcode
        or (require_svg and result.svg is None)
    ):
        diagnostics = " ".join(result.errors + result.warnings)
        raise ValueError(
            f"Order sheet {run.sheet_index}: expected complete unique operations and requested outputs, "
            f"got missing features {missing}. {diagnostics}"
        )


def build_order(
    job: NestJob,
    source: bytes,
    products: dict[str, ConfiguredPart],
    nesting: NestingResult,
    context: CompilationContext,
    runs: list[SheetRun],
    *,
    require_svg: bool,
    previous: dict[str, Any] | None,
) -> dict[str, Any]:
    for run in runs:
        _check_operations(run, require_svg)
    tools = context.tools
    setup = {
        **context.setup_summary(),
        "machine_sha256": digest(asdict(context.machine_config)),
        "tool_catalog_sha256": digest(
            asdict(tools) if isinstance(tools, ToolCatalog) else [asdict(tool) for tool in tools]
        ),
        "tools_used": sorted({operation.tool_selection.name for run in runs for operation in run.result.passes}),
    }
    record = {
        "format": 1,
        "compiler": {**build_provenance(), "version": version("mill_ui")},
        "source": runs[0].source,
        "source_sha256": hashlib.sha256(source).hexdigest(),
        "units": "mm",
        "stock": {**asdict(nesting.sheets[0].sheet_spec), "material": job.material},
        "algorithm": job.algorithm,
        "setup": setup,
        "lines": _lines(job, products),
        "placements": _placements(nesting, job),
        "programs_sha256": digest([run.result.gcode for run in runs]),
    }
    if previous is not None:
        for key in ("lines", "stock", "setup", "placements", "programs_sha256"):
            if previous.get(key) != record[key]:
                raise ValueError(f"Order: mismatch in pinned {key}, review as a new job")
    return record
