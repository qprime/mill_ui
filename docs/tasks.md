# Common Tasks

<!-- spec-style -->

**As-Of:** 2026-01-22

Load this document when you need code examples for standard operations.

---

## Author and review a job

1. Confirm the intended part, material, dimensions, and machining features. Use the [feature guide and recipes](feature_guide.md) to find an authored example.
2. Write a [PML layout](../pml/syntax_spec.md) for the design. For a multi-part job, use a [nest file](../pml/nest_syntax_spec.md) for packing and PML for the part geometry and features. Put shop jobs in the configured projects workspace and [repository examples](recipe_outputs.md#adding-a-recipe) under `docs/recipes/`.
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

**Key point:** Building AST directly gives maximum control. Serialize with `LayoutAST.to_json()` / `LayoutAST.from_json()`.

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

**Key point:** `resolve_layout` converts CompositionalLayoutAST to flat LayoutAST.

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

**Key point:** Templates are PML files with parameter substitution. See `templates/*.pml.yml` for available templates and `pml/syntax_spec.md` for template syntax.

---

## Task 4: Validate at IR Level

**Use case:** Check layout validity before expensive CAM execution.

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

**Use case:** Validate generated SVG and G-code against invariants.

```python
from validation.runner import validate_recipe, ValidationOptions

options = ValidationOptions(
    extract_metrics=True,
    check_invariants=True,
    check_assertions=True,
    check_regressions=True,
)

result = validate_recipe(
    "docs/recipes/doors/shaker_door",
    golden_metrics=golden_metrics,
    options=options,
)

print(f"Verdict: {result.verdict}")
print(f"Invariants: {result.invariants.passed}/{result.invariants.total}")
```

**CLI alternative:**
```bash
python -m cli.validate_cam --recipe docs/recipes/doors/shaker_door --summary
```

**Key point:** See `docs/cam_validation_plan.md` for full validation architecture.

---

## Task 6: Extract Metrics

**Use case:** Get stable metrics for deterministic comparison.

```python
from validation.metrics import extract_svg_metrics, extract_gcode_metrics

svg_metrics = extract_svg_metrics("output/drawing.svg")
gcode_metrics = extract_gcode_metrics("output/toolpath.nc")

print(f"SVG layers: {svg_metrics.to_dict()['layers']['count']}")
print(f"G-code depth: {gcode_metrics.to_dict()['z_profile']['max_plunge_z_mm']}")
```

**Key point:** Metrics enable regression testing without byte-level comparison.

---

## Task 7: Create Design with Domains

**Use case:** Build complex designs using domain algebra and generators.

```python
from domains import Domain
from generators import (
    flat_pocket_generator,
    profile_generator,
    FlatPocketParams,
    ProfileParams,
)
from layout_ast.layout import LayoutAST, Sheet

outer_domain = Domain.from_rectangle(
    width_mm=400.0,
    height_mm=600.0,
    center=(200.0, 300.0),
)

panel_result = outer_domain.inset(50.0)
panel_domain = panel_result.domains[0]

profile_items = profile_generator(
    outer_domain,
    ProfileParams(side="outside", depth="through"),
)

pocket_items = flat_pocket_generator(
    panel_domain,
    FlatPocketParams(depth_mm=6.0),
)

ast = LayoutAST(
    sheet=Sheet(width_mm=450, height_mm=650, thickness_mm=19.0),
    items=tuple(profile_items + pocket_items),
)
```

**Key point:** Domains define *where*, generators define *what*. See `docs/domain_generator.md`.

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

**Key point:** See [pml/nest_syntax_spec.md](../pml/nest_syntax_spec.md) for the full syntax.

---

## Task 9: Run Tests

**Use case:** Verify changes with appropriate test level.

**Activate venv first:** `source .venv/bin/activate`

```bash
# Full test suite
python tools/run_tests.py -x

# Recipe validation
python -m cli.recipes

# Validate specific recipe
python -m cli.validate_cam --recipe docs/recipes/doors/shaker_door --summary
```

Prefer tests at the IR level when the behavior is visible there. Use the applicable CLI and artifact checks when behavior depends on those boundaries. See [Verify a change](workflows/implement.md#verify-a-change) for the full set of checks.

---

## Task 10: Generate G-code

**Use case:** Export CNC-ready G-code from PML layouts.

**CLI (unified command - generates G-code and SVG):**
```bash
source .venv/bin/activate

# Projects (user workspaces in $MILL_UI_PROJECTS)
python -m cli.mill --project my_table
python -m cli.mill --project my_table --input layout.pml

# Recipes (examples in docs/recipes/<category>/<recipe>/)
python -m cli.mill --recipe docs/recipes/doors/shaker_door
```

**Projects vs Recipes:**
- `--project`: User workspace for real manufacturing (looks in `$MILL_UI_PROJECTS`)
- `--recipe`: Recipe directory for examples/documentation (outputs to `{recipe}/output/`)

Recipe inputs may be PML layouts or nesting jobs. Both run with
`python -m cli.mill --recipe <directory>` and keep their generated machining
artifacts in `output/`. The recipe gate checks both input types through the
machining pipeline and compares their saved outputs. Nesting-only layout export
with `cli.nest` remains available separately.

Recipes should demonstrate production PML layouts. Preserve the declared sheet
size and place parts toward the working area's lower-left corner with clearance
for the full selected cutter sweep. Extra space for a fixture or machining
operation should have an explicit purpose. Distinguish the sheet margin (a
no-cut zone) from unused working stock in review visuals. Move related features
together in the front authoring frame; back setups retain the registered
whole-sheet mirror. Do not shrink sheets solely to improve presentation.

Manually positioned recipe groups use lower-left placement with the complete
selected cutter sweep inside the margin. Automatic assembly/nesting layouts
retain their packer's cutter padding. Full-bed surfacing and the production
sheet's sheet-wide waste-cut workflow retain their intentional sheet alignment.
The [placement audit](recipes/placement-audit.json) records subsequent layout
translations and current artifact hashes. Keep temporary diagnostic and review
drawings outside recipe directories and out of commits. Recipe blueprints in
`output/` are generated through the normal CLI workflow.

Part-cutting recipes explicitly declare a 10mm sheet margin and show its
translucent red no-cut border, matching fixture keepouts in color and opacity.
This shared no-cut treatment is the blueprint standard in dark and print themes;
the physical sheet outline remains distinct. Blueprints name the configured
margin in their notes. Full-bed
spoilboard surfacing is the explicit exception: its zero margin and edge overrun
are intentional and labeled, rather than presented as a clamped part-cutting job.

**Options:**
- `--kerf 6.35` — Exact profile diameter constraint; omitted uses the configured production role
- `--theme dark` — Blueprint theme (dark/light/print)
- `--no-svg` — Skip SVG generation
- `--no-clean` — Don't clean output directory before writing

**Regenerate all recipe outputs:**
```bash
python -m cli.recipes --regen
```

**Programmatic (using shared pipeline):**
```python
from pml import parse_pml
from cam.pipeline import run_pipeline, write_pipeline_outputs
from pathlib import Path

pml = """
Sheet:
  width: 300mm
  height: 200mm
  thickness: 19mm

children:
  - RoundedRect:
      id: table_top
      radius: 20mm
      corners: [tl, tr]
      children:
        - Profile:
            side: outside
            depth: through
"""

ast = parse_pml(pml)

result = run_pipeline(ast, kerf_mm=3.175)

outputs = write_pipeline_outputs(
    result,
    output_dir=Path("output"),
    job_name="table_top",
)
```

**Supported shapes:** Rect, Circle, Polygon, RoundedRect (including selective corner rounding).

**Key point:** The unified pipeline handles tool compensation automatically and generates all outputs (G-code and SVG) in one step.

---

## Task 11: Control Dimension Label Placement

**Use case:** Change where dimension labels appear in SVG blueprints.

```python
from diagram_ir.dimensions import place_on_rails, DimensionPlacement

placed = place_on_rails(
    requests,
    sheet_width_mm=ast.sheet.width_mm,
    offset_x=offset_x,
    offset_y=offset_y,
    placement_mode="shape_relative",  # or "sheet_edge"
)
```

**Placement modes:**
- `"shape_relative"` (default) — Dimension labels appear near each shape, with rails positioned relative to the shape's anchor point
- `"sheet_edge"` — All dimension labels appear at the sheet edges (top for horizontal dimensions, right for vertical dimensions)

**Key point:** Use `"shape_relative"` for layouts with shapes spread across the sheet. Use `"sheet_edge"` for simpler layouts or when you prefer all dimensions grouped at the edges.

---

## Task 12: Multi-Sheet Assembly

**Use case:** Generate G-code and SVG when an assembly's panels exceed a single sheet.

**CLI:**
```bash
source .venv/bin/activate

# Automatic — if panels overflow, multiple sheet outputs are generated
python -m cli.mill --input big_box.pml.yml --out output/
```

Output for a 3-sheet assembly:
```
output/
  sheet_1.rough.nc
  74_multi_sheet_assembly_sheet_1.svg
  sheet_2.rough.nc
  74_multi_sheet_assembly_sheet_2.svg
  sheet_3.rough.nc
  74_multi_sheet_assembly_sheet_3.svg
  manifest.json
```

**Programmatic:**
```python
from pml.yaml_parser import parse_pml_yaml
from resolution.layout_resolver import resolve_layout_multi
from cam.pipeline import run_pipeline, write_pipeline_outputs
from pathlib import Path

pml = """
Sheet:
  width: 500mm
  height: 500mm
  thickness: 6mm
  margin: 10mm
  material: mdf
children:
- Assembly:
    type: box
    width: 400mm
    depth: 300mm
    height: 200mm
    thickness: 6mm
    joinery: finger
    bottom: captured
    top: none
    show_labels: true
"""

comp_ast = parse_pml_yaml(pml)
asts = resolve_layout_multi(comp_ast)

for i, ast in enumerate(asts):
    suffix = f"_sheet_{i + 1}" if len(asts) > 1 else ""
    result = run_pipeline(ast, kerf_mm=3.175)
    write_pipeline_outputs(result, output_dir=Path("output"), job_name=f"box{suffix}")
```

**Key point:** Use `resolve_layout_multi()` instead of `resolve_layout()`. The latter raises `ValueError` when the assembly requires multiple sheets. Partitioning is automatic — no PML syntax change needed. Mixed content (shapes + overflowing assembly) is an error.

### Production source builds

Use `python -m cli.mill --input part.pml.yml` or
`python -m cli.nest job.nest.yml`. Machine selection applies to the whole job:
`--machine genmitsu_4040_pro` uses its independent preset and travel limits.
Configure supported cutting combinations before using that machine. Recipes use
`machines/defaults.yml:recipe_machine`. `--preset path.yml` and `--endmills path.yml`
are explicit current build inputs. To validate custom outputs, supply the same
inputs to `cli.validate_cam`; no old metrics/manifest settings are recovered.

Use `machining.tools` for a deliberate job-level role replacement and `tool` on
an operation for an exact operation cutter. Parameters follow operation `feeds`
> job `machining.feeds` > preset. A tool change re-resolves its own base settings.
`--kerf` must match the configured profile tool exactly. No intermediate export
or replay step is part of the manufacturing workflow.
