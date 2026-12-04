# mill_ui

Most CAM systems begin with a drawing and a series of toolpath decisions made in a GUI. `mill_ui` begins with a description of what you want to build.

It is a compiler-style CAM system that turns declarative panel layouts into validated G-code and blueprints. You describe the profiles, pockets, joinery, and assemblies you want; the pipeline handles layout resolution, toolpath generation, and validation.

## Why

mill_ui is a CAM system architected from the ground up for AI-driven workflows. You describe what you want to build in natural language, an AI assistant generates PML, you review the SVG blueprint, iterate, then cut. The compiler-style pipeline and IR-level validation exist specifically to make AI-generated layouts safe to trust — every design is validated *before* any toolpath is generated, so errors surface as design problems rather than wrecked stock.

Most CAM software is built around a GUI for a human operator clicking through toolpath setup for every job. That workflow doesn't compose with AI assistants. mill_ui inverts the model: declarative input, explicit IRs, and validation at each layer. The architecture is what makes it suitable as a platform — extensible in a way GUI-based CAM isn't.

## Architecture

These are the design decisions that distinguish mill_ui from conventional CAM software:

- **Declarative input** — PML (YAML) describes shapes, features, and layout. No manual toolpath editing, no GUI clickthrough, no per-job procedural setup.
- **Compiler pipeline** — `PML → LayoutAST → RemovalIntent IR → CAM Planner → G-code`. Explicit intermediate representations let each stage be validated and tested in isolation. Each build derives them in memory from authored source and current configuration.
- **Validation before toolpaths** — IR-level checks (overlap, depth feasibility, toolability) catch errors against the *semantic* description of what to machine, before any G-code is generated. CAM artifact validation compares outputs against golden metrics for regression detection.
- **Domain/Generator composition** — Machining features are built from two composable primitives: a *domain* (a bounded 2D region, with algebraic operations like inset, offset, subtract, intersect) and a *generator* (what to produce inside that region). New features arise from new combinations, not new special cases — which is what keeps the system extensible as the feature surface grows.

## Capabilities

- **Machining features** — profile (with tabs), pocket, surface facing, hole, engrave, bevel, chamfer, roundover, wave texture.
- **Layout managers** — Frame, Grid, Split, Inset, Place, and Panel for relative positioning. Island preserves pocket material; Keepout declares fixture zones.
- **Assembly system** — Boxes, cabinets, cubbies, and beam structures. Joinery (finger, half-lap, captured, butt) resolved automatically from panel interfaces. Multi-sheet partitioning when parts exceed a single sheet.
- **Nesting** — Bin-pack parts across sheets with guillotine (~62% utilization) or maxrects (~83%) algorithms. Holding strategies (onion skin, tabs) and non-rectangular shapes supported.
- **Blueprint export** — SVG and PDF blueprints with dimensions, generated alongside G-code.
- **Machine configuration** — YAML-based endmill library, feed rates, and per-machine profiles.
- **Recipe test discipline** — 70+ worked examples with golden-metric validation provide regression coverage across the full feature surface.

## Quick Start

Requires Python 3.12+, CMake, and a C++20 compiler.

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

cmake -S cam/native/cpp -B build/native_cam -Dpybind11_DIR=$(python -m pybind11 --cmakedir)
cmake --build build/native_cam
cp build/native_cam/python/_native.*.so cam/native/

python -c "import cam.native._native"
```

This generates G-code and an SVG blueprint in the recipe's `output/` directory.

### Example PML

```yaml
Sheet:
  width: 450mm
  height: 650mm
  thickness: 19mm
children:
- Rect:
    id: door
    feature:
      type: profile
      depth: through
      side: outside
    at:
      x: 225mm
      y: 325mm
      width: 400mm
      height: 600mm
```

### Compositional PML

PML also supports relative positioning with layout managers — frames, grids, splits — so you describe structure, not coordinates:

```yaml
Sheet:
  width: 400mm
  height: 600mm
  thickness: 19mm
children:
- Frame:
    width: 50mm
    children:
    - Rect:
        id: inner
        feature:
          type: pocket
          depth: 6mm
```

## Pipeline

```
PML/nest → LayoutAST → RemovalIntent IR → CAM Planner → G-code + SVG
```

| Stage | Entry Point |
|-------|-------------|
| Parse PML | `pml/yaml_parser.py:parse_pml_yaml()` |
| Resolve Layout | `resolution/layout_resolver.py:resolve_layout()` |
| AST → IR | `adapters/ast_to_removal.py:ast_to_removal_intents()` |
| IR → Planner | `adapters/removal_to_planner.py:removal_intents_to_hints()` |
| Plan Passes | `cam/planner/passes/__init__.py:plan_passes()` |
| Generate G-code | `cam/post/gcode.py:write_gcode()` |

## Feature Reference

### Shapes

Rectangle, Circle, RoundedRect, Polygon, Polyline, Triangle, Arch, Line, SplinePath.

### Machining Features

| Feature | Description |
|---------|-------------|
| profile | Through-cut or partial depth. Side: inside, outside, on. |
| pocket | Partial-depth depression. |
| surface | Full-sheet surface facing with cooling pauses. |
| hole | Through-hole (subtractive). |
| engrave | Surface carving. |
| bevel | Angled edge cut with width, angle, and inner depth. |
| chamfer | Angled edge break with width and angle. |
| roundover | Quarter-circle edge profile using roundover bit. |
| wave | Repeating wave texture pattern. |

Profiles support **tabs** (holding bridges) to keep parts attached during through-cuts.

### Layout Managers

| Manager | Description |
|---------|-------------|
| Frame | Inset border, auto-generates outer profile. |
| Grid | Grid-based component placement with gap control. |
| Split | Window-style splits with rail/mullion widths. |
| Inset | Uniform inset on all sides. |
| Place | Positioned children with explicit mapping. |
| Panel | Basic panel container. |
| Keepout | Exclusion zone (no machining). |
| Island | Material preserved inside a Rect pocket. |

### Assembly System

Define multi-panel projects (box, carcass, cubby, beam) with interface-first joinery. The system resolves panel interfaces into machining features automatically:

- **Joinery strategies:** Butt, Finger, HalfLap, Captured
- **Multi-sheet partitioning:** When panels exceed a single sheet, `assembly/partitioner.py` distributes them across multiple sheets

### Nesting

Bin-pack parts onto sheets using `.nest.yml` files:

```yaml
Nest:
  algorithm: maxrects
  Sheet:
    width: 1232mm
    height: 1245mm
    thickness: 19mm
  kerf: 6.35mm
  holding:
    onion_skin: 0.3mm
  parts:
    - name: door
      width: 457mm
      height: 597mm
      quantity: 20
    - name: coaster
      width: 100mm
      height: 100mm
      quantity: 10
      shape:
        type: RoundedRect
        radius: 10mm
      holding:
        tab_count: 4
        tab_height: 3mm
```

Algorithms: **guillotine** (~62% utilization) and **maxrects** (~83% utilization). Supports RoundedRect, Polygon, Circle, and Triangle shape primitives.

### Domain/Generator System

Domains define *where* to machine (bounded 2D regions with inset/offset/subtract/intersect operations). Generators define *what* to produce from those regions:

| Type | Examples |
|------|----------|
| Area | flat_pocket_generator, wave_generator, grid_generator |
| Loop | profile_generator, bead_generator |
| SVG | svg_stamp_generator |

## CLI

| Command | Description |
|---------|-------------|
| `python -m cli.mill --project my_project` | Generate G-code and SVG blueprint |
| `python -m cli.mill --input part.pml.yml --out plot-output --plot --pen whiteboard-fine` | Generate a pen plot, scale preview, and review record |
| `python -m cli.mill --recipe docs/recipes/doors/shaker_door` | Run a recipe example |
| `python -m cli.mill --init_project layout --sheet 1220x1220 --thickness 19` | Generate starter PML |
| `python -m cli.nest job.nest.yml -o output/` | Run nesting |
| `python -m cli.validate_cam --recipe docs/recipes/doors/shaker_door --summary` | Validate CAM outputs |
| `python -m cli.convert_layout --from pml --to json input.pml.yml output.json` | Convert geometry between formats |
| `python -m cli.convert_layout input.pml.yml --output formatted.pml.yml` | Validate and format authored PML |
| `python -m cli.recipes` | Check every recipe's committed outputs against current code (`--regen` rewrites them) |

Milling exports end with the toolpath's normal retract, spindle stop, and program end. Use
`--park --work-offset X Y Z` to add parking to a standalone file, including one for
gSender. The park height comes from the selected profile's `defaults.park_z_mm`.
Add `--park-z MM` to override it for this job. The file retracts vertically to that work
Z, then returns to work X0 Y0 before shutdown.

Pass the machine coordinates of work zero as `--work-offset`, in millimeters. The
selected profile must supply signed `envelope.z_min` and `envelope.z_max`, as well as
its XY envelope. The offset must match the homed machine and active work coordinate
system used to run each exported file. A missing setup value, unsafe height, or
return outside the machine envelope prevents the export. See the
[machine configuration guide](machines/README.md#parking).

### Pen plots

Use `--plot` with an authored PML design and a new output directory. The planner traces finished profile edges, pocket perimeters and island boundaries, and ordered engraving strokes at design scale. Layouts consisting of outlines without machining features plot those outlines. Repeat `--plot-feature ID` to restrict output to specific resolved features. Zero-depth pockets are omitted by default. Add `--plot-guide ID` to include one as a perimeter guide. Unsupported selected features stop compilation.

Select `--pen whiteboard-fine` or `--pen whiteboard-medium` (the default). The selected profile supplies the mark width and feeds. To migrate from `--plot-stroke-width`, select or configure a pen with the desired width. Set the work clearance with `--plot-clearance MM` or use the sheet's `safe_z`, then the selected machine's default. [Pen library](machines/pens.yml)

Add `--plot-hatch` to mark selected flat-bottom recesses with 45° lines. Authored depths up to 2, 4, and 6 mm use base spacings of 6, 4, and 3 mm, respectively. Deeper recesses use a base spacing of 2 mm. If three times the pen's mark width exceeds 2 mm, all spacings increase by the same amount to reach that minimum. Hatch marks stay inside each recess and clear of islands and holes. If the sheet-wide row grid misses a recess that can fit a mark, the planner shifts the grid for that recess and keeps its angle and spacing. Zero-depth guides and through pockets keep their perimeter strokes.

To plot a generated blueprint, use `--input blueprint.svg --out plot-output --plot --plot-svg-stroke <path-id>`. Select a unique, untransformed closed path in a blueprint with uniform millimeter scale. The selected outline keeps its scale and uses its lower-left bounds as the work origin by default.

The output directory contains matching `.plot.nc`, `.plot.svg`, and `.plot.json` files. The review record gives the selected pen, width, G54 entry XY, required start Z, and clearance. Check the installed pen, material, fixture clearance, and work zero before running. For an attended gSender run, position the pen at the declared G54 entry XY and touch off at work Z0 before starting with the spindle off. The file marks from that position, lifts for each transfer, and finishes raised at the last stroke. For Sender, pass the entry and clearance to a managed marker run. Sender checks the live envelope, moves to the entry, and returns raised to work X0 Y0 after completion. Recompile and approve previous fixed-height jobs under the new contract. [Run and review contract](docs/invariants/gcode.md#pen-plot-output)

## Project Structure

```
mill_ui/
├── adapters/           # AST ↔ IR ↔ planner adapters, AST → DiagramIR
├── assembly/           # Assembly system (box, carcass, cubby, beams, joinery)
├── cam/                # CAM planner, passes, post-processor, G-code ops
├── cli/                # Command-line tools (mill, nest, recipes, validate_cam)
├── config/             # Machine configuration loader
├── core/               # Shared geometry utilities and constants
├── diagram_ir/         # DiagramIR intermediate representation for visualization
├── diagram_render/     # SVG renderer for DiagramIR
├── domains/            # Domain type and algebraic operations
├── export/             # Blueprint SVG/PDF export, dimensions
├── generators/         # Pattern generators (area/loop) producing Items from Domains
├── ir/                 # RemovalIntent IR
├── layout_ast/         # LayoutAST and CompositionalLayoutAST dataclasses
├── machines/           # Machine configs, endmill library, feed rates (YAML)
├── nesting/            # Bin-packing algorithms (guillotine, maxrects)
├── pml/                # PML YAML parser and source formatting
├── resolution/         # Compositional → Flat layout resolution
├── templates/          # Parametric component templates
├── tools/              # Utility scripts (visualization, code cleanup)
├── validation/         # IR and CAM artifact validation
└── tests/              # Test suite
```

## Recipes

Recipes are worked examples in `docs/recipes/<category>/<recipe>/`, each with its PML input, G-code and SVG blueprint. [docs/recipes/README.md](docs/recipes/README.md) indexes them, and [docs/feature_guide.md](docs/feature_guide.md) lists every PML capability with the recipes that use it. Both are generated from the recipes and `docs/recipes/catalog.yml`.

Each recipe's `output/` holds exactly the files current code generates for it, byte for byte, and git tracks all of them. The recipe gate checks this, and checks that the generated documents are current. It writes nothing, and it also runs as the `recipe-outputs` pre-commit hook:

```bash
python -m cli.recipes
```

When a change alters recipe output, regenerate every recipe, review every changed file, and commit all of them with the change. An unintended change is a regression to fix in code; outputs are never reverted to make the gate pass:

```bash
python -m cli.recipes --regen
```

Tests never read `docs/recipes/`. See [docs/recipe_outputs.md](docs/recipe_outputs.md).

## Tests

Use the repository wrappers for tests, lint, and type checks. The recipe gate runs through the CLI.

```bash
.venv/bin/python tools/run_tests.py                          # full suite
.venv/bin/python tools/run_tests.py tests/test_compositional_pml.py  # compositional PML
.venv/bin/python tools/run_tests.py -k finger_joint          # keyword filter
.venv/bin/python tools/run_ruff.py                           # lint
.venv/bin/python tools/run_mypy.py                           # type check
python -m cli.recipes                                        # recipe gate
```

## Building the Native Backend

`cli.mill` requires the native C++ backend: profile, pocket, drill, and bore toolpaths and G-code output run through it. IR-level tests work without it. The Quick Start builds it; rebuild after changing `cam/native/cpp`:

```bash
cmake -S cam/native/cpp -B build/native_cam -Dpybind11_DIR=$(python -m pybind11 --cmakedir)
cmake --build build/native_cam
cp build/native_cam/python/_native.*.so cam/native/
```

See [cam/native/README.md](cam/native/README.md) for native tests and sanitizer builds.

## Further Reading

| Topic | Document |
|-------|----------|
| Repository instructions and development workflows | [AGENTS.md](AGENTS.md) |
| Project context & methodology | [ABOUT.md](ABOUT.md) |
| System invariants | [docs/invariants/README.md](docs/invariants/README.md) |
| Coordinate system | [docs/invariants/coordinates.md](docs/invariants/coordinates.md) |
| PML syntax | [pml/syntax_spec.md](pml/syntax_spec.md) |
| Nest syntax | [pml/nest_syntax_spec.md](pml/nest_syntax_spec.md) |
| Domain/Generator API | [docs/domain_generator.md](docs/domain_generator.md) |
| Validation plan | [docs/cam_validation_plan.md](docs/cam_validation_plan.md) |
| Planner hint schema | [docs/dev_docs/planner_hint_schema.md](docs/dev_docs/planner_hint_schema.md) |
| Common tasks | [docs/tasks.md](docs/tasks.md) |

## License

Copyright © 2026 Stephen S. Quinlan. All rights reserved.

This repository is published for portfolio and review purposes. No license is granted to use, copy, modify, or distribute this code or its contents. If you're interested in using any part of this work, please get in touch.

## Machine cutting presets

Manufacturing builds start from authored `.pml.yml` or `.nest.yml` and current
configuration on every invocation. `machines/defaults.yml` selects the unattended
production machine and the reproducible recipe machine. `--machine` selects
another machine and its cutting preset. `cli.nest` packs and machines in one run.
Resolved JSON layouts and flattened-layout exports have been removed; rebuild
legacy jobs from their original source.

See [machine configuration](machines/README.md) for role assignments and parameter
precedence. Final setup summaries identify the actual machine, preset, material,
tools and effective pass parameters; reports never supply later build settings.

General tests use fresh synthetic machining configuration through an explicit
configuration root without production fallback. Run shipped-configuration checks separately with
`tools/run_tests.py -m shipped_configuration`; the recipe gate continues to use
the actual production configuration. See [testing invariants](docs/invariants/testing.md#production-independent-machining-tests).
