# Mill UI architecture

Mill UI compiles authored PML layouts and nest jobs into machine programs and review artifacts. It selects machining settings, resolves the layout, validates intent, plans motion, and writes files. The operator reviews the output and authorizes machine execution. Sentinel Live can coordinate that review and handoff. SentinelSender owns admission against live controller state, execution, and the observed result.

```mermaid
flowchart LR
    Source["PML or nest source"] --> Input["Parse and resolve"]
    Setup["Machine, material, tools and preset"] --> Input
    Input --> AST["LayoutAST per sheet"]
    AST --> Intent["RemovalIntent"]
    Intent --> Checks["Semantic validation"]
    Checks --> Plan["CAM or pen planning"]
    Plan --> Program["G-code"]
    AST --> Preview["Review SVG"]
    Plan --> Preview
    Program --> Outputs["Canonical artifact writers"]
    Preview --> Outputs
    Outputs --> Review["Operator review and execution handoff"]
```

## Where do I change…?

| Behavior | Start here |
| --- | --- |
| CLI input selection, project, or recipe behavior | [Entry points](#entry-points) |
| PML keys, defaults, or round-tripping | [Authored input](#authored-input) |
| Part geometry, assemblies, nesting, or cutter-aware packing | [Layout and machining context](#layout-and-machining-context) |
| Feature meaning, bounds, depth, or overlaps | [Removal intent and validation](#removal-intent-and-validation) |
| Tool selection, pass ordering, cut motion, or pen strokes | [Planning and the C++ CAM engine](#planning-and-the-c-cam-engine) |
| G-code, SVG, reports, or the review handoff | [Artifacts and execution handoff](#artifacts-and-execution-handoff) |
| Recipe discovery, reproducibility, or output verification | [Recipe output contract](recipe_outputs.md) |

## Entry points

[`src/python/cli/mill.py`](../../src/python/cli/mill.py) handles authored layouts, recipes, and pen plots. `write_recipe_outputs` routes each recipe source through its PML or nesting entry point and then the shared artifact writer. [`src/python/cli/nest.py`](../../src/python/cli/nest.py) packs and compiles a nest job. [`src/python/cli/recipes.py`](../../src/python/cli/recipes.py) verifies and regenerates the checked-in recipe artifacts. [CLI reference](../../README.md#cli) · [Recipe contract](recipe_outputs.md)

## Product discovery

[`cli.catalog`](../../src/python/cli/catalog.py) lists styles and builds a local preview index. [Catalog](../../src/python/product_catalog/library.py) owns library identity, revision lookup and dependency locations. [configure](../../src/python/product_catalog/parts.py) binds the selected [PML template](../../src/python/templates/loader.py) and components, resolves one finished part to a local LayoutAST and checks required features via RemovalIntent. Previews use the shared blueprint writer. [Product contract](product_catalog.md)

## Authored input

`parse_pml_yaml` and `format_pml_yaml` own PML parsing and formatting. `parse_nest_yaml` reads parts, stock, and packing options for nesting. PML describes part geometry and machining features. A nest job describes how to pack parts and references templates for part content. [PML and nest entry points](../../src/python/pml/yaml_parser.py) · [PML formatter](../../src/python/pml/yaml_formatter.py) · [PML spec](pml_syntax.md) · [Nest spec](nest_syntax.md)

## Layout and machining context

`resolve_pml_for_machining` selects the machine, material, cutting preset, and applicable cutter context, then resolves the design. `resolve_layout_multi` expands the authored structure, resolves features and joinery, and partitions assemblies when necessary. `nest_machining_job` uses the selected profile cutter's clearance before packing and expanding part templates. Each sheet continues as a `LayoutAST`. [Compilation context](../../src/python/cam/compilation.py) · [Layout resolver](../../src/python/resolution/layout_resolver.py) · [Nesting](../../src/python/nesting/) · [Assembly invariants](../invariants/assembly.md) · [Packing invariants](../invariants/nesting.md)

The measurement grid and edge generators share [ruler generation](../../src/python/generators/measurement_helpers.py). The grid requests all four edges. The edge generator selects the authored subset.

[Arch resolution](../../src/python/resolution/arch.py) builds a single centered
domain from the [PML arch](pml_syntax.md#arch) and its opening. The layout
resolver gives that outline to features and children before nesting places
the resulting polygons.

For [catalog orders](nest_syntax.md#catalog-products), [`cli.nest`](../../src/python/cli/nest.py) resolves each product line once. The packer receives finished dimensions and allowed rotations. [Template placement](../../src/python/nesting/template_expander.py) rotates and translates the local items and applies job holding to product profiles. [Order review](../../src/python/cli/product_order.py) checks planned operations, placement identities and replay pins. The nesting layout generator supplies the blueprint adapter with the placed instance inventory. The shared run writer adds the output hashes and writes `order.json`. Reports never supply machining settings or geometry.

## Removal intent and validation

`ast_to_removal_intents` converts resolved features into semantic machining regions and constraints. `run_pipeline` checks them before planning, including overlap and cross-face web. A cross-face web breach blocks both setups before planning. Machine and toolpath checks cover later boundaries that require an actual setup or planned motion. Preserve feature and part identity across these handoffs. [AST adapter](../../src/python/adapters/ast_to_removal.py) · [Pipeline](../../src/python/cam/pipeline.py) · [Removal checks](../../src/python/validation/removal_checks.py) · [Validation invariants](../invariants/validation.md)

## Planning and the C++ CAM engine

`removal_intents_to_hints` adapts semantic intent for planning. `plan_passes` dispatches operations and accumulates moves. The C++ CAM engine provides geometry calculations, the C++ toolpath planner and the G-code emitter. Python calls these functions through the pybind11 bindings. Pen mode uses `compile_plot` and `plan_pen` to select and validate strokes before producing a shared plan for motion and preview. [Planner adapter](../../src/python/adapters/removal_to_planner.py) · [Planner](../../src/python/cam/planner/passes/__init__.py) · [Python interface to the C++ CAM engine](native-boundary.md) · [Pen compiler](../../src/python/cam/plot.py) · [Planner invariants](../invariants/planner.md)

## Artifacts and execution handoff

`write_gcode` posts the planned moves. Blueprint rendering uses the diagram adapter and renderer with the applicable machining context. `write_run_outputs` owns the standard job files and report names. Pen mode writes matching NC, SVG, and review JSON with its entry position and clearance. Compilation and preview generation are offline. Live and Sender remain responsible for review coordination and live execution checks when they are used. [G-code post](../../src/python/cam/post/gcode.py) · [Diagram adapter](../../src/python/adapters/layoutast_to_ir.py) · [Renderer](../../src/python/diagram_render/render_svg.py) · [G-code and pen contract](../invariants/gcode.md) · [Artifact checks](../tasks.md#task-5-validate-cam-artifacts)

## Maintain this map

Update this map when ownership or a handoff changes. Update the owning specification or invariant when its guarantee changes, and use the [verification workflow](../workflows/implement.md#verify-a-change) to check the affected paths.
