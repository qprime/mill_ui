from __future__ import annotations

import argparse
import json
import shutil
import sys
from collections.abc import Mapping
from dataclasses import asdict, replace
from pathlib import Path

from cam.blueprint_plot import load_blueprint_outline
from cam.compilation import CompilationContext, default_machine_name
from cam.compilation import load_pml_asts as load_pml_asts
from cam.pipeline import GcodeNameCollisionError, SheetRun, run_sheets, write_run_outputs
from cam.planner.passes.pen import MIN_PEN_CLEARANCE_MM, PlotError
from cam.plot import PlotOptions, compile_plot, load_plot_pml
from cam.post.gcode import ParkingError, ParkingRequest
from cli.nest import nest_machining_job
from cli.project import (
    DEFAULT_KERF_MM,
    DEFAULT_MARGIN_MM,
    add_project_arg,
    get_project_dir,
    parse_sheet_dimensions,
    resolve_input_path,
    resolve_output_dir,
)
from config.machine_loader import (
    Endmill,
    FeedsEntry,
    MachineConfig,
    list_available_machines,
    load_endmills,
    load_feeds,
    load_machine_by_name,
    load_pen,
)
from layout_ast.layout import LayoutAST
from pml.revision_header import build_provenance, format_pml_header
from pml.yaml_parser import PMLParseError as ParseError
from pml.yaml_parser import parse_nest_yaml
from validation.recipes import Recipe, recipe_at, recipe_job_stem

RECIPE_THEME = "dark"


def generate_layout_scaffold(
    sheet_width: float,
    sheet_height: float,
    thickness: float,
    margin: float,
    kerf: float,
    project_name: str | None = None,
) -> str:
    working_width = sheet_width - 2 * margin
    working_height = sheet_height - 2 * margin

    header = format_pml_header()
    header += f"# Working area: {working_width:.0f}x{working_height:.0f}mm\n"
    header += f"# Valid X: 0 to {working_width:.0f}mm, Valid Y: 0 to {working_height:.0f}mm\n"
    header += "#\n"
    header += "# Place parts using center coordinates (x, y) and size (width, height).\n"
    header += "# Use simple round numbers. Do NOT calculate offsets.\n"
    header += "\n"

    project_line = f"project: {project_name}\n" if project_name else ""

    pml = f"""{header}{project_line}Sheet:
  working_width: {working_width:.0f}mm
  working_height: {working_height:.0f}mm
  thickness: {thickness:.1f}mm
  margin: {margin:.0f}mm

children:
  []


"""
    return pml


def generate_assembly_scaffold(
    sheet_width: float,
    sheet_height: float,
    thickness: float,
    margin: float,
    kerf: float,
    project_name: str | None = None,
) -> str:
    working_width = sheet_width - 2 * margin
    working_height = sheet_height - 2 * margin

    header = format_pml_header()
    header += f"# Physical sheet: {sheet_width:.0f}x{sheet_height:.0f}mm\n"
    header += f"# Working area: {working_width:.0f}x{working_height:.0f}mm\n"
    header += "#\n"
    header += "# Assembly projects auto-layout parts within the working area.\n"
    header += "# Do NOT add kerf/tool offsets - CAM handles tool compensation.\n"
    header += "\n"

    project_line = f"project: {project_name}\n" if project_name else ""

    pml = f"""{header}{project_line}Sheet:
  width: {sheet_width:.0f}mm
  height: {sheet_height:.0f}mm
  thickness: {thickness:.1f}mm
  margin: {margin:.0f}mm

kerf: {kerf}mm

children:
  - Assembly:
      type: box
      width: TODO
      depth: TODO
      height: TODO
      thickness: {thickness:.1f}mm
      joinery: finger
      finger_width: 12mm
      clearance: 0.15mm
      show_labels: true
"""
    return pml


def init_project(args) -> None:
    project_type = args.init_project

    if not args.sheet:
        print("Error: --sheet is required with --init_project", file=sys.stderr)
        sys.exit(1)
    if args.thickness is None:
        print("Error: --thickness is required with --init_project", file=sys.stderr)
        sys.exit(1)

    try:
        sheet_width, sheet_height = parse_sheet_dimensions(args.sheet)
    except ValueError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)

    margin = args.margin if args.margin is not None else DEFAULT_MARGIN_MM
    kerf = args.kerf if args.kerf is not None else DEFAULT_KERF_MM

    if args.project:
        project_dir = get_project_dir(args.project)
        output_path = project_dir / "layout.pml.yml"
    else:
        output_path = Path("layout.pml.yml")

    if output_path.exists():
        print(f"Error: {output_path} already exists. Delete it first to regenerate.", file=sys.stderr)
        sys.exit(1)

    if project_type == "layout":
        pml_content = generate_layout_scaffold(
            sheet_width=sheet_width,
            sheet_height=sheet_height,
            thickness=args.thickness,
            margin=margin,
            kerf=kerf,
            project_name=args.project,
        )
    elif project_type == "assembly":
        pml_content = generate_assembly_scaffold(
            sheet_width=sheet_width,
            sheet_height=sheet_height,
            thickness=args.thickness,
            margin=margin,
            kerf=kerf,
            project_name=args.project,
        )
    else:
        print(f"Error: Unknown project type: {project_type}", file=sys.stderr)
        sys.exit(1)

    if args.project:
        project_dir.mkdir(parents=True, exist_ok=True)

    output_path.write_text(pml_content, encoding="utf-8")
    print(f"Created {output_path}", file=sys.stderr)

    print(f"  Type: {project_type}", file=sys.stderr)
    print(f"  Physical sheet: {sheet_width:.0f}x{sheet_height:.0f}mm", file=sys.stderr)
    if project_type == "layout":
        working_width = sheet_width - 2 * margin
        working_height = sheet_height - 2 * margin
        print(f"  Working area: {working_width:.0f}x{working_height:.0f}mm", file=sys.stderr)
    print(f"  Margin: {margin:.0f}mm", file=sys.stderr)
    print(f"  Kerf: {kerf}mm", file=sys.stderr)


def collect_input_files(project: str | None, input_arg: str | None) -> list[Path]:
    if input_arg:
        input_path = resolve_input_path(project, input_arg)
        if input_path.is_file():
            return [input_path]
        if input_path.is_dir():
            return sorted([*input_path.glob("*.pml.yml"), *input_path.glob("*.nest.yml")])
        print(f"Error: Input not found: {input_path}", file=sys.stderr)
        sys.exit(1)

    if project:
        project_dir = get_project_dir(project)
        pml_files = sorted([*project_dir.glob("*.pml.yml"), *project_dir.glob("*.nest.yml")])
        if pml_files:
            return pml_files
        print(f"Error: No authored .pml.yml or .nest.yml files found in {project_dir}", file=sys.stderr)
        sys.exit(1)

    print("Error: --input or --project required", file=sys.stderr)
    sys.exit(1)


DESIGN_ERROR_EXIT_CODE = 3


def _compile(
    asts: list[LayoutAST],
    source_path: Path,
    job_stem: str,
    *,
    kerf_mm: float | None,
    theme: str,
    y_origin: str,
    generate_svg: bool,
    machine_config: MachineConfig | None,
    endmills: list[Endmill] | None = None,
    feeds: list[FeedsEntry] | None = None,
    tool_db: list[dict] | None = None,
    context: CompilationContext | None = None,
    parking: ParkingRequest | None = None,
) -> list[SheetRun]:
    pipeline_kwargs: dict = {
        "kerf_mm": kerf_mm,
        "generate_svg": generate_svg,
        "svg_theme": theme,
        "y_origin": y_origin,
        "machine_config": machine_config,
        "context": context,
        "parking": parking,
    }
    if tool_db is not None:
        pipeline_kwargs["tool_db"] = tool_db
    if endmills is not None and feeds is not None and tool_db is None:
        pipeline_kwargs["endmills"] = endmills
        pipeline_kwargs["feeds"] = feeds

    return run_sheets(asts, source=source_path.name, job_stem=job_stem, **pipeline_kwargs)


def _report_runs(runs: list[SheetRun]) -> None:
    multi_sheet = len(runs) > 1

    for run in runs:
        result = run.result
        if multi_sheet:
            print(f"  Sheet {run.sheet_index}/{len(runs)}:", file=sys.stderr)
        sheet = result.ast.sheet
        print(f"  Sheet: {sheet.width_mm}x{sheet.height_mm}x{sheet.thickness_mm}mm", file=sys.stderr)
        print(f"  Items: {len(result.ast.items)}", file=sys.stderr)

        if result.errors:
            print("\nErrors:", file=sys.stderr)
            for error in result.errors:
                print(f"  - {error}", file=sys.stderr)

        if result.warnings:
            print("\nWarnings:", file=sys.stderr)
            for warning in result.warnings:
                print(f"  - {warning}", file=sys.stderr)

        print(f"  Pipeline: {result.metrics['timing']['total_ms']:.1f}ms", file=sys.stderr)


def _finish_run(
    runs: list[SheetRun],
    output_dir: Path,
    build_params: dict,
    provenance: Mapping[str, str] | None,
) -> None:
    outputs = write_run_outputs(
        runs, output_dir, clean_output_dir=False, build_params=build_params, provenance=provenance
    )
    _report_outputs(runs, outputs)


def _report_outputs(runs: list[SheetRun], outputs: Mapping[str, Path]) -> None:
    print("  Outputs:", file=sys.stderr)
    for path in outputs.values():
        print(f"    {path.name}", file=sys.stderr)
    if "manifest" in outputs:
        print(f"\nGenerated {len(runs)} sheets, manifest: {outputs['manifest'].name}", file=sys.stderr)

    if any(run.result.errors for run in runs):
        sys.exit(DESIGN_ERROR_EXIT_CODE)


def _load_machine(name: str | None) -> MachineConfig | None:
    if name is None:
        return None
    try:
        return load_machine_by_name(name)
    except FileNotFoundError:
        available = ", ".join(sorted(list_available_machines()))
        print(f"Error: Unknown machine '{name}'. Available: {available}", file=sys.stderr)
        sys.exit(1)


def _load_tool_library(args) -> tuple[list[Endmill] | None, list[FeedsEntry] | None]:
    endmills = load_endmills(Path(args.endmills)) if args.endmills else None
    feeds = load_feeds(Path(args.feeds)) if args.feeds else None
    if feeds is not None and endmills is None:
        raise ValueError("--feeds requires --endmills; cutting parameters are explicit build inputs")
    return endmills, feeds


class PlotInputError(ValueError):
    pass


def _plot_layout(input_path: Path, machine: MachineConfig, args: argparse.Namespace) -> LayoutAST:
    svg_stroke = args.plot_svg_stroke
    if input_path.suffix.lower() == ".svg":
        if not svg_stroke:
            raise PlotInputError("Blueprint plotting requires --plot-svg-stroke with a path ID")
        return load_blueprint_outline(input_path, svg_stroke)
    if svg_stroke is not None:
        raise PlotInputError("--plot-svg-stroke requires a blueprint SVG input")
    if not input_path.name.lower().endswith((".pml.yml", ".pml", ".txt")):
        raise PlotInputError("Plot output requires one authored PML file or selected blueprint outline")
    endmills, feeds = _load_tool_library(args)
    return load_plot_pml(
        input_path,
        machine,
        kerf_mm=args.kerf,
        endmills=endmills,
        feeds=feeds,
        preset_path=Path(args.preset) if args.preset else None,
        y_origin=args.y_origin,
    )


def _write_plot(input_files: list[Path], output_dir: Path, args: argparse.Namespace) -> None:
    if len(input_files) != 1:
        raise PlotInputError("Plot output requires exactly one input file")
    input_path = input_files[0]
    machine_profile = args.machine or default_machine_name()
    machine = _load_machine(machine_profile)
    if machine is None:
        raise PlotInputError("Plot output requires a machine configuration")
    try:
        pen = load_pen("whiteboard-medium" if args.pen is None else args.pen)
    except ValueError as error:
        raise PlotInputError(str(error)) from error
    ast = _plot_layout(input_path, machine, args)
    options = PlotOptions(
        y_origin=args.y_origin,
        show_start_label=input_path.suffix.lower() != ".svg",
        clearance_mm=args.plot_clearance,
        feature_ids=tuple(args.plot_feature),
        guide_ids=tuple(args.plot_guide),
        hatch=args.plot_hatch,
    )
    result = compile_plot(ast, machine, pen, options)
    try:
        output_dir.mkdir(parents=True)
    except OSError as error:
        raise PlotInputError(f"Plot output requires a new output directory: {error}") from error
    svg = output_dir / f"{input_path.stem}.plot.svg"
    program = output_dir / f"{input_path.stem}.plot.nc"
    review = output_dir / f"{input_path.stem}.plot.json"
    review_record = {
        "schema_version": 1,
        "machine_profile": machine_profile,
        "program": program.name,
        "preview": svg.name,
        **asdict(result.review),
    }
    svg.write_text(result.svg, encoding="utf-8")
    review.write_text(json.dumps(review_record, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    staged = program.with_suffix(".tmp")
    try:
        staged.write_text(result.gcode, encoding="utf-8")
        staged.replace(program)
    finally:
        staged.unlink(missing_ok=True)
    print(f"  Pen: {pen.name} ({pen.tool_id}, {pen.mark_width_mm:g} mm)", file=sys.stderr)
    print(
        f"  {result.review.start}\n  Work clearance: {result.review.clearance_mm:g} mm"
        f"\n  Outputs: {program.name}, {svg.name}, {review.name}",
        file=sys.stderr,
    )


def _validate_plot_args(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    if not args.plot and (
        args.pen is not None
        or args.plot_clearance is not None
        or args.plot_svg_stroke is not None
        or args.plot_feature
        or args.plot_guide
        or args.plot_hatch
    ):
        parser.error("Pen and plot options require --plot")
    if args.plot and (not args.out or args.recipe or args.init_project or args.no_svg or args.no_clean):
        parser.error("--plot requires a new --out directory and writes an SVG preview")


def _validate_parking_args(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    if (args.park_z is not None or args.work_offset is not None) and not args.park:
        parser.error("--park-z and --work-offset require --park")
    if args.park and (args.plot or args.init_project):
        parser.error("--park requires a milling export")


def _parking_request(args: argparse.Namespace) -> ParkingRequest | None:
    if not args.park:
        return None
    if args.work_offset is None:
        raise ParkingError("Parking requires --work-offset X Y Z in mm for the selected work coordinate system")
    x, y, z = args.work_offset
    return ParkingRequest(work_offset_mm=(x, y, z), z_mm=args.park_z)


def process_file(
    input_path: Path,
    args,
    *,
    kerf_mm: float | None,
    theme: str,
    machine_config: MachineConfig | None,
    endmills: list[Endmill] | None,
    feeds: list[FeedsEntry] | None,
) -> list[SheetRun]:
    input_name = input_path.name.lower()
    if input_name.endswith(".json"):
        raise ValueError(
            "Resolved-layout JSON is no longer a machining input. Rebuild from the original .pml.yml or .nest.yml source and current machine/preset configuration."
        )
    if input_name.endswith(".nest.yml"):
        job = parse_nest_yaml(input_path.read_text(encoding="utf-8"))
        if args.kerf is not None:
            job = replace(job, kerf_mm=args.kerf, kerf_explicit=True)
        result, context = nest_machining_job(
            job,
            endmills=endmills,
            feeds=feeds,
            machine_config=machine_config,
            preset_path=Path(args.preset) if args.preset else None,
        )
        asts = result["output"]
    elif input_name.endswith((".pml.yml", ".pml", ".txt")):
        asts, context = load_pml_asts(
            input_path,
            kerf_mm=args.kerf,
            endmills=endmills,
            feeds=feeds,
            machine_config=machine_config,
            preset_path=Path(args.preset) if args.preset else None,
            y_origin=args.y_origin,
        )
    else:
        raise ValueError(f"Unsupported input format: {input_name}; supply authored .pml.yml or .nest.yml")

    print(f"Compiling: {input_path.name}", file=sys.stderr)
    runs = _compile(
        asts,
        input_path,
        input_path.stem,
        kerf_mm=kerf_mm,
        theme=theme,
        y_origin=args.y_origin,
        generate_svg=not args.no_svg,
        machine_config=machine_config,
        context=context,
        parking=_parking_request(args),
    )
    _report_runs(runs)
    return runs


def _load_recipe_source(
    source: Path,
    kerf_mm: float | None,
    *,
    endmills: list[Endmill] | None = None,
    feeds: list[FeedsEntry] | None = None,
    machine_config: MachineConfig | None = None,
    preset_path: Path | None = None,
    y_origin: str = "back",
) -> tuple[list[LayoutAST], float | None, CompilationContext]:
    if source.name.endswith(".nest.yml"):
        job = parse_nest_yaml(source.read_text(encoding="utf-8"))
        if kerf_mm is not None:
            job = replace(job, kerf_mm=kerf_mm, kerf_explicit=True)
        result, context = nest_machining_job(
            job, endmills=endmills, feeds=feeds, machine_config=machine_config, preset_path=preset_path
        )
        unplaced = result["nesting_result"].unplaced_parts
        if unplaced:
            names = ", ".join(f"{part.quantity}x {part.name}" for part in unplaced)
            raise ValueError(f"{source.name}: parts do not fit the nesting sheets: {names}")
        if not result["output"]:
            raise ValueError(f"{source.name}: nesting produced 0 sheets")
        return result["output"], kerf_mm if kerf_mm is not None else job.kerf_mm if job.kerf_explicit else None, context
    asts, context = load_pml_asts(
        source,
        kerf_mm=kerf_mm,
        endmills=endmills,
        feeds=feeds,
        machine_config=machine_config,
        preset_path=preset_path,
        y_origin=y_origin,
    )
    return asts, kerf_mm, context


def write_recipe_outputs(
    recipe: Recipe,
    output_dir: Path,
    *,
    kerf_mm: float | None = None,
    theme: str = RECIPE_THEME,
    y_origin: str = "back",
    generate_svg: bool = True,
    machine_config: MachineConfig | None = None,
    endmills: list[Endmill] | None = None,
    feeds: list[FeedsEntry] | None = None,
    preset_path: Path | None = None,
    parking: ParkingRequest | None = None,
) -> tuple[list[SheetRun], dict[str, Path]]:
    machine_config = machine_config or load_machine_by_name(default_machine_name(recipe=True))
    runs = []
    source_kerfs = {}
    for source in recipe.sources:
        asts, source_kerf, context = _load_recipe_source(
            source,
            kerf_mm,
            endmills=endmills,
            feeds=feeds,
            machine_config=machine_config,
            preset_path=preset_path,
            y_origin=y_origin,
        )
        source_kerfs[source.name] = source_kerf
        source_runs = _compile(
            asts,
            source,
            recipe_job_stem(recipe, source),
            kerf_mm=source_kerf,
            theme=theme,
            y_origin=y_origin,
            generate_svg=generate_svg,
            machine_config=machine_config,
            context=context,
            parking=parking,
        )
        runs.extend(source_runs)
    kerfs = set(source_kerfs.values())
    build_params: dict[str, object] = {
        "kerf_mm": next(iter(kerfs)) if len(kerfs) == 1 else None,
        "theme": theme,
        "y_origin": y_origin,
    }
    if len(kerfs) > 1:
        build_params["source_kerfs_mm"] = source_kerfs
    outputs = write_run_outputs(runs, output_dir, build_params=build_params)
    return runs, outputs


def process_recipe(recipe_dir: Path, args) -> None:
    recipe = recipe_at(recipe_dir)
    if recipe is None:
        print(f"Error: No *.pml.yml or *.nest.yml in {recipe_dir}", file=sys.stderr)
        sys.exit(1)
    print(f"Recipe: {recipe.name}", file=sys.stderr)
    for source in recipe.sources:
        print(f"Compiling: {source.name}", file=sys.stderr)
    endmills, feeds = _load_tool_library(args)
    runs, outputs = write_recipe_outputs(
        recipe,
        recipe_dir / "output",
        kerf_mm=args.kerf,
        theme=args.theme if args.theme is not None else RECIPE_THEME,
        y_origin=args.y_origin,
        generate_svg=not args.no_svg,
        machine_config=_load_machine(args.machine or default_machine_name(recipe=True)),
        preset_path=Path(args.preset) if args.preset else None,
        endmills=endmills,
        feeds=feeds,
        parking=_parking_request(args),
    )
    _report_runs(runs)
    _report_outputs(runs, outputs)


def main():
    parser = argparse.ArgumentParser(
        description="Compile PML to G-code and SVG blueprint",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:

  python -m cli.mill --project my_table

  python -m cli.mill --project my_table --input door.pml.yml

  python -m cli.mill --input /path/to/layout.pml.yml --out output/

  python -m cli.mill --input door.pml.yml --out pen-output --plot --pen whiteboard-fine

  python -m cli.mill --project cabinet --input panel.pml.yml --kerf 3.175

  python -m cli.mill --recipe docs/recipes/doors/shaker_door

  python -m cli.mill --init_project layout --sheet 1220x1220 --thickness 19

  python -m cli.mill --init_project assembly --sheet 800x600 --thickness 6

  python -m cli.mill --project my_table --init_project layout --sheet 1220x1220 --thickness 19

Output files:
  {op}-{tool_diameter}mm.nc   G-code per pass (multi-sheet: sheet_N.{op}-...;
                              several input files: {input_stem}.{op}-...;
                              same-diameter tools: ...mm-{kind|angle|radius|rotation})
  {basename}.svg              Blueprint drawing
  metrics.json                Pipeline metrics, errors and warnings for the whole run
                              (multi-sheet: one entry per sheet under "sheets")
  machining_summary.json      Stock, per-file tool, feeds, strategy and estimated runtime,
                              feature counts, safe Z and kerf for the whole run
                              (multi-sheet: one entry per sheet under "sheets")
  manifest.json               Every sheet with its source (runs with more than one sheet)
  {basename}.plot.nc          Pen program with clearance moves (--plot)
  {basename}.plot.svg         Scale preview of the pen marks (--plot)
  {basename}.plot.json        Selected pen, G54 entry, starting Z and clearance (--plot)

Exit codes:
  0  success
  1  input, parse, or unexpected error
  2  command-line usage error
  3  design errors. Plot and parking errors are reported on stderr and publish
     no programs. Milling design errors are listed in metrics.json. Outputs
     are still written, except G-code for setups with planner errors or keepout
     violations, and G-code and SVG when the sheet exceeds the machine envelope.
        """,
    )

    add_project_arg(parser)
    parser.add_argument(
        "--recipe",
        "-r",
        default=None,
        help="Recipe directory (e.g., docs/recipes/doors/shaker_door)",
    )
    parser.add_argument(
        "--input",
        "-i",
        default=None,
        help="Input file or directory (default: project dir, processes all .pml.yml files)",
    )
    parser.add_argument(
        "--out",
        "-o",
        default=None,
        help="Output directory (default: <project>/output/ or current dir)",
    )
    parser.add_argument(
        "--kerf",
        "-k",
        type=float,
        default=None,
        help="Exact profile diameter constraint (default: selected machine preset)",
    )
    parser.add_argument(
        "--theme",
        "-t",
        default=None,
        choices=["dark", "light", "print"],
        help="Blueprint theme (default: dark)",
    )
    parser.add_argument(
        "--no-svg",
        action="store_true",
        help="Skip SVG blueprint generation",
    )
    parser.add_argument("--park", action="store_true", help="Retract and return to work X0 Y0 at program end")
    parser.add_argument("--park-z", type=float, help="Work Z park height in mm (default: selected machine profile)")
    parser.add_argument(
        "--work-offset",
        nargs=3,
        metavar=("X", "Y", "Z"),
        type=float,
        help="Machine coordinates of the setup work zero in mm, required with --park",
    )
    parser.add_argument("--plot", action="store_true", help="Compile surface marks at G54 Z0 with raised transfers")
    parser.add_argument("--plot-hatch", action="store_true", help="Hatch selected flat-bottom recesses by depth")
    parser.add_argument("--pen", metavar="ID", help="Select a pen from machines/pens.yml (default: whiteboard-medium)")
    parser.add_argument(
        "--plot-clearance",
        type=float,
        metavar="MM",
        help=f"Work Z for pen lifts (minimum {MIN_PEN_CLEARANCE_MM:.3f} mm, default: sheet or machine safe Z)",
    )
    parser.add_argument(
        "--plot-feature", action="append", default=[], metavar="ID", help="Plot only the specified resolved feature IDs"
    )
    parser.add_argument(
        "--plot-guide",
        action="append",
        default=[],
        metavar="ID",
        help="Include a zero-depth pocket as a perimeter guide",
    )
    parser.add_argument("--plot-svg-stroke", help="Select a closed path by its ID from a mill_ui blueprint SVG")
    parser.add_argument(
        "--no-clean",
        action="store_true",
        help="Don't clean output directory before writing",
    )
    parser.add_argument(
        "--y-origin",
        default="back",
        choices=["front", "back"],
        help="Y=0 reference: back (lower-left origin) or front (default: back)",
    )
    parser.add_argument(
        "--preset", default=None, help="Explicit cutting preset YAML input (default: selected machine reference)"
    )
    parser.add_argument(
        "--machine",
        default=None,
        help="Machine configuration name (default: machines/defaults.yml)",
    )
    parser.add_argument(
        "--endmills",
        default=None,
        help="Path to endmills YAML (default: machines/endmills.yml)",
    )
    parser.add_argument(
        "--feeds",
        default=None,
        help="Explicit cutter/material feeds YAML; requires --endmills (default: machine cutting preset)",
    )

    init_group = parser.add_argument_group("project initialization")
    init_group.add_argument(
        "--init_project",
        choices=["layout", "assembly"],
        metavar="TYPE",
        help="Generate a starter PML file (TYPE: layout, assembly)",
    )
    init_group.add_argument(
        "--sheet",
        default=None,
        help="Physical sheet dimensions as WxH in mm (e.g., 1220x1220)",
    )
    init_group.add_argument(
        "--thickness",
        type=float,
        default=None,
        help="Material thickness in mm",
    )
    init_group.add_argument(
        "--margin",
        type=float,
        default=None,
        help=f"Margin/clamp zone in mm (default: {DEFAULT_MARGIN_MM})",
    )

    args = parser.parse_args()
    _validate_plot_args(parser, args)
    _validate_parking_args(parser, args)

    try:
        if args.init_project:
            init_project(args)
            return

        if args.recipe:
            recipe_dir = Path(args.recipe)
            if not recipe_dir.is_dir():
                print(f"Error: Recipe directory not found: {recipe_dir}", file=sys.stderr)
                sys.exit(1)
            process_recipe(recipe_dir, args)
            return

        input_files = collect_input_files(args.project, args.input)
        if not input_files:
            print("Error: No input files found", file=sys.stderr)
            sys.exit(1)

        output_dir = resolve_output_dir(args.project, args.out)
        if args.plot:
            _write_plot(input_files, output_dir, args)
            return

        if not args.no_clean and output_dir.exists():
            resolved = output_dir.resolve()
            cwd = Path.cwd().resolve()
            dangerous = (
                resolved == cwd
                or cwd.is_relative_to(resolved)
                or resolved.name in (".", "..")
                or str(resolved) in ("/", "/home", "/tmp")
            )
            if dangerous:
                print(f"Error: Refusing to clean dangerous directory: {output_dir}", file=sys.stderr)
                sys.exit(1)
            shutil.rmtree(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)

        machine_config = _load_machine(args.machine or default_machine_name())
        endmills_list, feeds_list = _load_tool_library(args)
        kerf_mm = args.kerf
        theme = args.theme if args.theme is not None else "dark"

        runs: list[SheetRun] = []
        for input_path in input_files:
            runs.extend(
                process_file(
                    input_path,
                    args,
                    kerf_mm=kerf_mm,
                    theme=theme,
                    machine_config=machine_config,
                    endmills=endmills_list,
                    feeds=feeds_list,
                )
            )
        build_params: dict[str, object] = {"kerf_mm": kerf_mm, "theme": theme, "y_origin": args.y_origin}
        _finish_run(runs, output_dir, build_params, build_provenance())

    except ParseError as e:
        print(f"PML Parse Error: {e}", file=sys.stderr)
        sys.exit(1)
    except (GcodeNameCollisionError, PlotInputError) as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
    except ParkingError as e:
        print(f"Parking error: {e}", file=sys.stderr)
        sys.exit(DESIGN_ERROR_EXIT_CODE)
    except PlotError as e:
        print(f"Plot error: {e}", file=sys.stderr)
        sys.exit(DESIGN_ERROR_EXIT_CODE)
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        import traceback

        traceback.print_exc(file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
