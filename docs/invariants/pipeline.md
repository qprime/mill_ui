# Pipeline & Layer Invariants

**Applies to:** AST, IR, CAM layers, data flow

---

## Invariants

| ID | Type | Invariant | Description |
|----|------|-----------|-------------|
| PL-1 | HARD | PIPELINE_ORDER | PML/nest → LayoutAST → RemovalIntent IR → CAM Planner → G-code |
| PL-2 | HARD | IR_LAYER_REQUIRED | All AST-to-CAM conversion MUST pass through RemovalIntent IR layer |
| PL-3 | HARD | SEMANTIC_NOT_SYNTAX | Round-trip preserves semantics, not surface syntax |
| PL-4 | HARD | TEST_AT_IR | Choose the nearest boundary that proves the behavior. See [TS-1](testing.md#test-at-ir-level-ts-1). |
| PL-5 | HARD | DETERMINISTIC | Pipeline is deterministic |
| PL-6 | STRUCTURAL | LAYOUT_TOPDOWN | Layout managers subdivide regions top-down |
| PL-7 | STRUCTURAL | SHAPES_EMIT_ABSOLUTE | Shapes emit items with absolute coordinates |
| PL-8 | HARD | NO_PASSTHROUGH_GEOMETRY | Do not add computed planner-geometry fields to Feature or RemovalIntent. See "Known Exception" below. |
| PL-9 | STRUCTURAL | DOMAIN_VIA_PARAMS | Shape handlers pass true geometry to children via `params["domain"]` (Domain) and `params["domain_center"]` (Point2D). Domain-aware child handlers consume these when present, falling back to ResolvedRegion (Rect) when absent. Geometry must not depend on milling child type or component packaging. Structural nodes reset domain; an Arch's immediate Frame retains its existing true-arch inset and dispatches all children uniformly on it. |
| PL-10 | HARD | SINGLE_WRITER | Each serialized artifact type has exactly one canonical writer function. All code paths — CLI, tests, regen, batch — must call it. The writer owns filename and layout; callers pass data only. Any other path that writes this artifact type is a defect. |
| PL-11 | HARD | BACK_SETUP_FIRST | Back-face programs machine before front; through-cuts exist only in the front setup |

---

## Always Go Through RemovalIntent IR

Pen plots use the ordinary PML layout resolver and `RemovalIntent` adapter. Selected SVG outlines enter at LayoutAST after SVG selection and coordinate mapping. At the planning boundary, selected feature identities and authored depths accompany their ordered work-coordinate strokes. A zero-depth pocket becomes a perimeter guide when explicitly requested. If island subtraction removes an entire selected pocket, the resolver retains its identity and the plot fails with a diagnostic. Pen-specific tool selection supplies mark width and feeds, and any layout packing uses the milling cutter clearance. The same validated, rounded plan supplies the scale preview and the shared engraving motion and G-code writer. [Pen plot output](gcode.md#pen-plot-output)

**Wrong:**
```python
hints = convert_ast_to_hints_directly(ast)
```

**Correct:**
```python
intents = ast_to_removal_intents(ast)
planner_input = removal_intents_to_planner_input(intents)
```

**Why:** RemovalIntent is the semantic validation layer. Bypassing it means no validation, no extensibility.

---

## Test at IR Level

Follow [TS-1](testing.md#test-at-ir-level-ts-1) when selecting a test boundary. Test the compiled artifacts when the behavior depends on planning, posting, or rendering.

---

## Semantic Equivalence

Compare the compositional AST before and after formatting. Formatting may change whitespace, key order, and comments.

```python
from pml import format_pml_yaml, parse_pml_yaml

ast = parse_pml_yaml(pml_input)
assert parse_pml_yaml(format_pml_yaml(ast)) == ast
```

See the [PML round-trip test corpus](../../tests/fixtures/pml_round_trip/) and the [formatter convention](../../policy/python/project-conventions.md#pml-round-trip-convention) for field coverage.

---

## Cutter Context Before Packing

Canonical PML machining entry points select the actual flat profile tool before
resolving assembly and beam layouts. A frozen, dependency-light
`MachiningClearance` carries only its positive finite diameter into resolution.
The resolved LayoutAST retains that contract, only during the current invocation;
Feature and RemovalIntent carry no tool objects or computed paths. The planner
rejects a different selected diameter and uses the actual diameter for clearance
checks. A changed library requires resolution again.

Manufacturing resolves the selected machine's material-specific cutting preset
before packing. Recipes explicitly select the machine in `machines/defaults.yml`.
A CLI/nest kerf is an exact cutter constraint; it never selects a nearest diameter.
Authored PML `kerf` retains its geometry-generation meaning. Numeric gaps preserve
nominal dimensions and reject insufficient clearance; automatic gaps use the
actual cutter and bounded sweep preflight/repacking.

## Part Ownership and Sweep Preflight

Items and RemovalIntent carry optional semantic `part_id` metadata. Resolvers
preserve it across assembly, beam, shape-child and template expansion in memory. No cutter paths or computed regions enter semantic records.
Planner move ranges retain contributing feature IDs, including shared groups and
deferred finishing/release, so sweep checks distinguish a feature's own part from
neighboring retained geometry. A legacy single-workpiece layout remains usable
without ownership. With multiple parts, a sibling feature wholly contained in exactly
one actual retained region may inherit that owner; ambiguous or boundary-crossing
features require explicit `part_id` or shape-child ownership. Bounding boxes alone
do not establish containment. Explicit sheet Surface operations may cross retained
parts, but remain subject to fixture keepout checks.

Every setup checks actual planned cutter segments and radii before emission,
including pockets, relief and edge tools. Neighbor material and holding stock,
working-area margins and keepouts are protected. Explicit full-bed surface
operations keep their authorized margin exception. Failed setups emit no NC. Check semantic errors in authored face coordinates before mirroring. A setup error blocks that face even if the planner returns passes for diagnostic use. A cross-face web breach blocks both faces.
Automatic resolution runs these checks before returning any packed sheets.

## Source-based Compilation

`cam.compilation` resolves current authored PML/nest, referenced templates/assets,
machine, cutting preset and tool library on each invocation. `CompilationContext`
is an immutable in-memory handoff passed alongside the AST to compilation and
planning. LayoutAST contains no CAM context. No context, layout, flattened PML, library
snapshot, fingerprint or resumable checkpoint is persisted or replayed.

`cli.mill` and `cli.nest` pack and machine in one invocation through the existing
AST → RemovalIntent → planner layers. Legacy resolved-layout JSON is rejected
with instructions to rebuild from the original source. Source formatting remains
available without resolving/flattening the layout.

Final NC, blueprint and setup/timing/validation reports are outputs, never build
inputs. `build.machining` identifies machine/preset/material and actual profile
diameter per source. Setup summaries report each effective pass's tool identity,
geometry and parameters, including overrides, without a complete tool library.
Validation resolves expected geometry from source/current explicit configuration,
or receives the same invocation's AST. Historical reports are comparison evidence.

## Layer Separation

Keep pipeline layers separate. Don't mix concerns.

**Wrong:**
```python
def build_layout(parts):
    ast = LayoutAST(...)
    gcode = generate_gcode(ast)  # <-- mixing layers
    return ast
```

**Correct:**
```python
ast = build_layout(...)
intents = ast_to_removal_intents(ast)
planner_input = removal_intents_to_planner_input(intents)
gcode = plan_and_generate(planner_input)
```

---

## No Pass-Through Geometry on Semantic Dataclasses (PL-8)

`Feature` and `RemovalIntent` are semantic dataclasses. They describe *what* to machine, not *how*. Do not add fields that carry computed planner-level geometry (absolute corner coordinates, tool-specific offsets, reference points) through these layers.

**Known exceptions:**

1. `dogbone_corners` and `dogbone_reference_point` on `Feature` and `RemovalIntent` exist because the resolver has geometric context (panel placement, notch edge, cursor position) that the adapter lacks. These fields are consumed by exactly one path in `removal_to_planner.py` to build `DogboneInput` for 2-corner assembly notch dogbones.

2. `RestSpec.tool_diameter_mm` on `Feature` and `RemovalIntent` constrains the removal geometry — it determines which corner regions get machined (areas the rough tool can't reach are defined by the rough/rest tool diameter relationship). This is analogous to `corner_cleanup_tool_diameter_mm`, which exists on Feature/RemovalIntent because the tool diameter defines the bore geometry at each corner.

These are contained exceptions — do not use them as a pattern for new fields.

**Wrong:**
```python
@dataclass(frozen=True)
class Feature:
    my_computed_corners: tuple[tuple[float, float], ...] | None = None
```

**Right:** Compute planner geometry in the adapter from bounds, shape, and semantic metadata already on RemovalIntent. If the adapter lacks sufficient context, raise the design question rather than threading geometry through semantic layers.

---

## Domain Propagation (PL-9)

Shape handlers (`_handle_rect`, `_handle_circle`, `_handle_polygon`, etc.) construct a `Domain`
from their true geometry and pass it to children via `params["domain"]`. Children that need
shape geometry pull the domain from params rather than being special-cased inside the parent handler.

**Convention:**
- `params["domain"]`: `Domain` — the parent shape's true geometry
- `params["domain_center"]`: `Point2D` — the center used for computing relative points and placement

**Contract:**
- Shape handlers MUST set both keys before dispatching children
- Domain-aware handlers (ProfileGen, PocketGen, ChamferGen, RoundoverGen, etc.) MUST check for
  `params.get("domain")` and emit Polygon Items with true geometry when present
- When `params["domain"]` is absent (structural parent like Frame, Inset, Grid), handlers
  fall back to ResolvedRegion and emit Rect Items — preserving backward compatibility
- Shape handlers MUST NOT use isinstance checks on children to pass geometry.
  All children receive the same params; each child decides whether to consume the domain.
- Structural nodes (Frame, Inset, Grid, Split, SplitHorizontal, SplitVertical, SplitGrid,
  SplitHorizontalGaps, AtPosition) MUST strip `domain` and `domain_center` from params
  before dispatching children, since they change the region.
- An immediate Frame under Arch is the established geometry-aware exception:
  inset the true arch once, require one connected region, and dispatch every child
  on that domain through the ordinary handler map. Do not select geometry by
  milling child type. Components and grouping Panels are transparent to this
  relationship. Other Frame placements retain their rectangular layout behavior.

**Wrong:**
Shape handler special-cases a child type:
```python
for child in node.children:
    if isinstance(child, PocketGen):
        ...  # hand-build polygon Item from shape geometry
    else:
        self._resolve_node(child, region, items, params)
```

**Right:**
Shape handler passes domain, all children dispatched uniformly:
```python
domain = Domain.from_polygon(abs_points)
child_params = {**params, "domain": domain, "domain_center": bounds_center}
for child in node.children:
    self._resolve_node(child, region, items, child_params)
```

---

## Back Setup First (PL-11)

A job with any `face: back` feature machines in two setups. The back programs
(`back-*.nc`) run first with the back face up. The operator then flips the
sheet about the X axis and runs the front programs.

Through-profiles are rejected on the back face, so every cut that frees a part
from the sheet lives in the front setup. Parts stay captive through the whole
back setup and through every front operation but the last.

Both setups run the full plan-and-emit sequence against their own AST and
intent set. `PipelineResult.intents` carries the authored-frame set for the
whole job — the validation artifact. The mirrored back intents are internal to
planning and feed the back blueprint view only; mixing the two frames renders
toolpath overlays flipped relative to geometry.

---

## Invariant Types

| Type | Meaning |
|------|---------|
| HARD | Violation breaks the system |
| STRUCTURAL | Requires coordinated migration to change |
