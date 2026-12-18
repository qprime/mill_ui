# mill_ui

[Explore 11 recipes and their blueprints](https://qprime.github.io/mill_ui/) · [Engineering decisions and techniques](https://qprime.github.io/mill_ui/#engineering)

Most CAM systems begin with a drawing and a series of toolpath decisions made in a GUI. `mill_ui` begins with a description of what you want to build.

The compiler turns declarative panel layouts into validated G-code and blueprints. Python coordinates machining operations and generates the blueprints. The [C++ CAM engine](docs/cpp-build.md) performs geometry calculations, plans toolpaths and generates G-code.

For a small example, compare the [box recipe](recipes/assemblies/finger_jointed_box/finger_jointed_box.pml.yml) with its [five-panel blueprint](recipes/assemblies/finger_jointed_box/output/finger_jointed_box.svg). The `.nc` files in the [output directory](recipes/assemblies/finger_jointed_box/output/) are generated G-code.

## Why

mill_ui is a CAM system designed for AI-driven workflows. You describe what you want to build, an AI assistant generates PML, and you review the SVG blueprint and iterate. The compiler checks machining intent before planning and checks the planned motion before export. The operator reviews the output and authorizes machine execution. [Architecture and handoff](docs/contracts/architecture.md#artifacts-and-execution-handoff)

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
- **Nesting** — Bin-pack parts across sheets with guillotine or MaxRects. Supports onion skin, tabs, and non-rectangular shapes. [Nest syntax](docs/contracts/nest_syntax.md)
- **Blueprint export** — SVG and PDF blueprints with dimensions, generated alongside G-code.
- **Machine configuration** — YAML-based endmill library, feed rates, and per-machine profiles.
- **Recipe test discipline** — The worked examples give the recipe gate real layouts and nest jobs to compile and compare against checked-in artifacts. [Recipe index](recipes/README.md)

## Quick Start

Requires Python 3.12+, CMake 3.21 or newer and a C++20 compiler. For development, start with the [verification setup](docs/workflows/testing.md#verify-a-checkout).

```bash
python3 -m venv .venv && source .venv/bin/activate
python -m pip install -e '.[native]'

cmake -S src/cpp -B build/cpp -Dpybind11_DIR="$(python -m pybind11 --cmakedir)"
cmake --build build/cpp
cmake --install build/cpp --prefix "$PWD/src/python"

python -c "import cam.native._native"
python -m cli.mill --recipe recipes/doors/shaker_door
```

This generates G-code and an SVG blueprint in the recipe's `output/` directory.

The editable install lets commands such as `python -m cli.mill` find the packages under `src/python/`. The `native` extra supplies pybind11 for the CMake build.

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

See the [architecture map](docs/contracts/architecture.md) for code ownership, entry points, and the contracts at each handoff.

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
- **Multi-sheet partitioning:** When panels exceed a single sheet, `src/python/assembly/partitioner.py` distributes them across multiple sheets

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
  gap_margin: 6.35mm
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

See the [nest syntax specification](docs/contracts/nest_syntax.md#algorithms) for choosing a packing algorithm and authoring part shapes.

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
| `python -m cli.mill --recipe recipes/doors/shaker_door` | Run a recipe example |
| `python -m cli.mill --init_project layout --sheet 1220x1220 --thickness 19` | Generate starter PML |
| `python -m cli.catalog list` | Discover [configurable fronts and previews](docs/contracts/product_catalog.md) |
| `python -m cli.nest job.nest.yml -o output/` | Run nesting |
| `python -m cli.validate_cam --recipe recipes/doors/shaker_door --summary` | Validate CAM outputs |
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
├── docs/               # Contracts, invariants, and workflows
├── src/
│   ├── python/         # CLI, layout compiler, CAM planning, and validation
│   └── cpp/            # C++ CAM engine, pybind11 bindings and C++ tests
├── tests/              # Python tests and fixtures
├── recipes/            # Authored examples and generated artifacts
├── machines/           # Machine profiles and tool libraries
├── policy/             # Python and C++ development policy
└── tools/              # Build, test, and development commands
```

See the [architecture map](docs/contracts/architecture.md) for individual source entry points.

## Recipes

Recipes are worked examples with authored PML or nest input and generated review and machining artifacts. Browse the [recipe index](recipes/README.md) or find an example by capability in the [feature guide](recipes/feature_guide.md).

Check the saved outputs and generated indexes with the same command used by the `recipe-outputs` pre-commit hook:

```bash
python -m cli.recipes
```

The [recipe output contract](docs/contracts/recipe_outputs.md) covers regeneration, review, and what to commit.

## Tests

For documentation-only changes, follow the [documentation checks](docs/workflows/implement.md#documentation-checks). For changes that require [full verification](AGENTS.md#required-verification), follow the [Linux setup](docs/workflows/testing.md#verify-a-checkout). It installs the constrained development dependencies and builds the Python extension for the C++ CAM engine. From the root of the activated checkout run the same command as GitHub Actions.

```bash
python tools/verify.py
```

Inspect the new decision under `build/verification/`. The command runs the default and shipped Python test selections separately. It also runs C++ tests, recipe checks, static analysis and sanitizers. Use [focused commands](docs/workflows/implement.md#verify-a-change) during diagnosis. Keep the [area plans and reviewed case selections](docs/workflows/testing.md) current when changing behavior.

## Building the C++ CAM engine

[Python](src/python/cam/native/core.py) passes geometry and tool settings through [pybind11](src/cpp/bindings/py/cam_native_pybind.cpp) to the [C++ toolpath planner](src/cpp/algo/plan_2d.cpp) for profiling, pocketing, drilling and boring. The [G-code emitter](src/cpp/algo/post_gcode.cpp) converts the planned moves into machine instructions.

Rebuild the Python extension after changing `src/cpp/`. The [C++ build guide](docs/cpp-build.md#3-how-to-build) covers installation, tests, and sanitizer builds.

## Further Reading

| Topic | Document |
|-------|----------|
| Documentation map | [docs/README.md](docs/README.md) |
| Repository instructions and development workflows | [AGENTS.md](AGENTS.md) |
| Project context & methodology | [ABOUT.md](ABOUT.md) |
| Architecture and contracts | [docs/contracts/](docs/contracts/README.md) |
| System invariants | [docs/invariants/README.md](docs/invariants/README.md) |
| Coordinate system | [docs/invariants/coordinates.md](docs/invariants/coordinates.md) |
| PML syntax | [PML syntax specification](docs/contracts/pml_syntax.md) |
| Nest syntax | [Nest syntax specification](docs/contracts/nest_syntax.md) |
| Domain/Generator API | [docs/contracts/domain_generator.md](docs/contracts/domain_generator.md) |
| Recipe formats and output gate | [Recipe output contract](docs/contracts/recipe_outputs.md) |
| Python and C++ development policy | [Python policy](policy/python/index.md) · [C++ build and policy](docs/cpp-build.md) |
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
