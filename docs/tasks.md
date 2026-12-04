# Common Tasks

Load this document when you need code examples for standard operations.

---

## Author and review a job

1. Confirm the intended part, material, dimensions, and machining features. Use the [feature guide and recipes](../recipes/feature_guide.md) to find an authored example.
2. Write a [PML layout](contracts/pml_syntax.md) for the design. For a multi-part job, use a [nest file](contracts/nest_syntax.md) for packing and PML for the part geometry and features. Put shop jobs in the configured projects workspace and [repository examples](contracts/recipe_outputs.md#adding-a-recipe) under `recipes/`.
3. Compile with the [normal layout or recipe command](#task-10-generate-g-code) or the [nesting command](#task-8-run-nesting). Resolve validation errors and inspect the SVG blueprint at the intended dimensions. Review the material, setup, and feature placement with the operator and recompile revised sources before reviewing them again.

## Task Index

| Task | Use case |
|------|----------|
| [Generate Layout Programmatically](#task-1-generate-layout-programmatically) | AI generates panel layout from requirements |
| [Parse Human-Authored PML](#task-2-parse-human-authored-pml) | Process user-provided PML text |
| [Use a Template](#task-3-use-a-template) | Generate standard components (Shaker door, etc.) |
| [Validate at IR Level](#task-4-validate-at-ir-level) | Check layout validity before CAM execution |
| [Validate CAM Artifacts](#task-5-validate-cam-artifacts) | Check generated SVG/G-code |
| [Extract Metrics](#task-6-extract-metrics) | Get stable metrics for comparison |
| [Create Design with Domains](#task-7-create-design-with-domains) | Build complex designs using domain algebra |
| [Run Nesting](#task-8-run-nesting) | Optimize part placement on sheets |
| [Run Tests](#task-9-run-tests) | Verify changes with IR and CAM tests |
| [Generate G-code](#task-10-generate-g-code) | Export CNC-ready G-code from PML |
| [Control Dimension Placement](#task-11-control-dimension-label-placement) | Configure dimension label positioning in SVG |
| [Multi-Sheet Assembly](#task-12-multi-sheet-assembly) | Generate output when assembly exceeds one sheet |

---

## Task 1: Generate Layout Programmatically

**Use case:** AI generates a panel layout from user requirements.

```python
from layout_ast.layout import (
    LayoutAST, Sheet, Item, Geometry, Placement, Feature
)

ast = LayoutAST(
    sheet=Sheet(width_mm=450, height_mm=650, thickness_mm=19),
    items=(
        Item(
            kind="shape",
            type="Rect",
            geometry=Geometry(data={"w_mm": 400, "h_mm": 600}),
            placement=Placement(center_xy_mm=(225, 325)),
            feature=Feature(type="profile", side="outside", depth_mm=0.0, is_through=True),
            shape_id="door_outer"
        ),
    )
)

from adapters.ast_to_removal import ast_to_removal_intents
intents = ast_to_removal_intents(ast)
```

This example builds a layout for IR inspection. Use authored PML or a nest job for a [machining build](#task-10-generate-g-code).

---

## Task 2: Parse Human-Authored PML

**Use case:** Process user-provided PML text.

```python
from pml import parse_pml

pml_source = """
Sheet:
  width: 450mm
  height: 650mm
  thickness: 19mm

children:
  - Rect:
      id: door
      children:
        - Frame:
            width: 50mm
            children:
              - Rect:
                  id: panel
                  children:
                    - Pocket:
                        depth: 6mm
"""

ast = parse_pml(pml_source)
```

`parse_pml()` parses and resolves a single sheet. Use `parse_pml_yaml()` to inspect the authored tree or pass it to the [machining resolver](contracts/architecture.md#layout-and-machining-context).

---

## Task 3: Use a Template

**Use case:** Generate standard components using PML templates.

```python
from templates import expand_template

items = expand_template(
    template_name="shaker",
    params={
        "stile_w": 50.0,
        "panel_recess": 6.0,
    },
    region_width=400.0,
    region_height=600.0,
    sheet_thickness=19.0,
)
```

Templates are PML files with parameter substitution. See the [built-in templates](../src/python/templates/) and [template syntax](contracts/pml_syntax.md#closed-key-sets).

---

## Task 4: Validate at IR Level

Check individual constraints on the `ast` from [Task 1](#task-1-generate-layout-programmatically). Use the [normal compile command](#task-10-generate-g-code) to run the complete validation pipeline.

```python
from adapters.ast_to_removal import ast_to_removal_intents
from validation.removal_checks import (
    check_overlap,
    check_depth_feasibility,
    check_toolability,
)

intents = ast_to_removal_intents(ast)

overlap = check_overlap(intents)
depth_results = [check_depth_feasibility(i, sheet_thickness_mm=19.0) for i in intents]
toolability_results = [check_toolability(i) for i in intents]

if overlap.has_issues() or any(r.has_issues() for r in depth_results + toolability_results):
    print(overlap.summary())
```

**Key point:** IR validation is fast. Catch errors before CAM execution.

---

## Task 5: Validate CAM Artifacts

Check a built recipe or pass the artifacts directly.

```bash
python -m cli.validate_cam --recipe recipes/doors/shaker_door --summary
python -m cli.validate_cam \
  --svg recipes/doors/shaker_door/output/shaker_door.svg \
  --gcode recipes/doors/shaker_door/output/profile-9.53mm.nc
```

Use `--pml` to supply the source for intent checks, `--golden` to compare against saved metrics, or `--metrics-only` to extract metrics. Exit codes are `0` for pass, `1` for warnings, and `2` for failure. See the [validation invariants](invariants/validation.md) and [verification workflow](workflows/implement.md#verify-a-change) for related checks.

---

## Task 6: Extract Metrics

Read an existing recipe's artifacts from the repository root:

```python
from validation.metrics import extract_gcode_metrics
from validation.metrics.svg_metrics import extract_svg_metrics_from_file

output = "recipes/doors/shaker_door/output"
svg_metrics = extract_svg_metrics_from_file(f"{output}/shaker_door.svg")
gcode_metrics = extract_gcode_metrics(f"{output}/profile-9.53mm.nc")

print(f"SVG layers: {svg_metrics.layer_count}")
print(f"Deepest plunge Z: {gcode_metrics.z_profile.max_plunge_z_mm} mm")
```

Use `cli.validate_cam --metrics-only` to extract metrics from the command line.

---

## Task 7: Create Design with Domains

Use domain algebra to define a machining region, then pass it to a generator. The [domain and generator quick start](contracts/domain_generator.md#quick-start) shows how to build a frame and recessed panel and inspect the resulting removal intents.

---

## Task 8: Run Nesting

**Use case:** Optimize part placement on sheet material.

```bash
python -m cli.nest job.nest.yml -o output/
```

The command validates packing and machines the original source in one invocation,
writing final G-code, SVG blueprints and reports. Existing files are preserved;
use a dedicated output directory and the current run's output list to identify
current artifacts. Use `--no-svg` when blueprints are not needed.

**Key point:** See the [nest syntax specification](contracts/nest_syntax.md) for the full syntax.

---

## Task 9: Run Tests

Follow [Verify a change](workflows/implement.md#verify-a-change) for the test commands and selection of checks. The [testing invariants](invariants/testing.md) define when to use IR, CLI, and artifact tests.

---

## Task 10: Generate G-code

Compile an authored PML file or a project from the repository root with the [Quick Start environment](../README.md#quick-start). Use a dedicated output directory for a standalone job.

```bash
python -m cli.mill --input part.pml.yml --out output/
python -m cli.mill --project my_table --input layout.pml.yml
```

`--input` accepts PML and `.nest.yml` sources. `--project` finds files in the configured projects workspace. A recipe can also be compiled with `--recipe <directory>` and writes to that recipe's `output/`. See the [recipe output contract](contracts/recipe_outputs.md) for authoring, review, and regeneration.

`--machine` selects the machine and its preset. Use the [machine configuration guide](../machines/README.md) for tool selection, feed precedence, and explicit overrides. Use `--theme dark` to choose a blueprint theme or `--no-svg` to omit the blueprint. See the [CLI reference](../README.md#cli) for the other entry points.

---

## Task 11: Control Dimension Label Placement

Choose where [the dimension layout code](../src/python/diagram_ir/dimensions.py) places labels in SVG blueprints.

```python
from diagram_ir.dimensions import DimensionRequest, place_on_rails

placed = place_on_rails(
    [DimensionRequest(orientation="horizontal", a=25, b=425, anchor=50, text="400 mm")],
    sheet_width_mm=450,
    offset_x=0,
    offset_y=0,
    placement_mode="shape_relative",
)
```

**Placement modes:**
- `"shape_relative"` (default) — Dimension labels appear near each shape, with rails positioned relative to the shape's anchor point
- `"sheet_edge"` — All dimension labels appear at the sheet edges (top for horizontal dimensions, right for vertical dimensions)

**Key point:** Use `"shape_relative"` for layouts with shapes spread across the sheet. Use `"sheet_edge"` for simpler layouts or when you prefer all dimensions grouped at the edges.

---

## Task 12: Multi-Sheet Assembly

Compile the authored assembly into a dedicated output directory. This example partitions the [base cabinet](../recipes/assemblies/base_cabinet/) into two sheets using the configured production machine.

```bash
python -m cli.mill --input recipes/assemblies/base_cabinet/base_cabinet.pml.yml --out output/base-cabinet/
```

Each sheet receives its own SVG and `sheet_N.`-prefixed programs. `manifest.json` lists the sheets, and the machining summary and metrics cover the entire build. [Multi-sheet output contract](contracts/recipe_outputs.md#output-structure)

For programmatic layout inspection, [the machining resolver](contracts/architecture.md#layout-and-machining-context) selects cutter clearance before partitioning. A panel that exceeds one sheet or unrelated shapes mixed with an overflowing assembly cause a build error. [Assembly syntax](contracts/pml_syntax.md#multi-sheet-partitioning)
