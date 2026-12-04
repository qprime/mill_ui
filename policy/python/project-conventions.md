# Project Conventions

Mill_ui-specific deltas and concrete instantiations of the universal standard. Curated patterns that name *real* layers, modules, and contracts in this codebase.

The universal Python standard lives in [policy/python/standard.md](standard.md) — frozen-dataclass field ordering, naming verbs, error-message format, type-system mechanisms, nullable-numeric `or`-trap, etc. This file documents only what's specific to mill_ui: the layer names, the named protocols, the concrete dispatch registries, the coordinate-transform timing.

Invariants say "don't violate this." This file says "when you need X in mill_ui, this is the pattern we use."

---

## Error Semantics by Layer

The [Python standard](standard.md) names the general categories. Mill UI uses these layer-specific mechanisms:

| Layer | On Failure | Mechanism |
|-------|-----------|-----------|
| PML Parser | Fail | Raise `PMLParseError`; caught at parse entry point |
| Layout Resolver | Skip | Catch `GeneratorSkipError` from generators; continue with remaining items |
| Generators | Skip or Fail | Raise `GeneratorSkipError` (non-fatal) when domain too small or constraints violated; raise `ValueError` for truly invalid params. `allow_empty=True` returns `[]` instead of raising. |
| Adapters (AST→IR) | Warn + Skip | `try/except ValueError` around each item; log warning, append to `warnings` list, continue |
| Adapters (IR→Planner) | Warn + Skip | Same pattern — catch, log, append to warnings |
| Planner Passes | Warn + Skip | Log to `accumulator.add_warning()`; skip individual feature, continue job |
| Pipeline (`run_pipeline`) | Collect + Gate | Accumulates `errors`/`warnings` lists; halts on safety-critical constraint failures |

## GeneratorSkipError Protocol

`GeneratorSkipError` (subclass of `ValueError`) signals "domain too small or constraints unsatisfiable" — a normal condition, not a bug. Mill_ui's instantiation of the §18 expected-failure pattern.

The full protocol:
- Generators raise `GeneratorSkipError` when `allow_empty=False` and work is impossible
- Generators return `[]` when `allow_empty=True` and work is impossible
- Resolver handlers always call generators with `allow_empty=True` and silently catch `GeneratorSkipError`
- When a generator calls another generator internally, it conditionally re-raises based on its own `allow_empty` flag

The error-semantics table covers where this is caught. The key convention is: resolver handlers never let `GeneratorSkipError` propagate — they swallow it.

Required RaisedPanel requests are an explicit exception: the resolver uses
`allow_empty=False` and propagates an impossible field, rather than silently
omitting requested milling. The programmatic generator keeps the opt-in empty
result for callers that explicitly allow it.

## Dispatch Patterns

- **Feature-type dispatch in adapters**: `@register_feature` decorator populates `FEATURE_HANDLERS` dict; handler looked up via `FEATURE_HANDLERS.get(feature_type)`. Layer routing uses `FEATURE_LAYER` dict (feature_type → layer name), with `WASTE_LAYER` override for waste items. Both registries live in `src/python/adapters/layoutast_to_ir.py`. New feature types can pass `layer=` to `@register_feature` to register both handler and layer in one call.
- **PML node-type dispatch**: Currently a large if/elif chain in `parse_node()`. Not registry-based, known debt, deferred.
- **Generator dispatch**: No central registry. Layout resolver imports generators individually and dispatches by AST node type.
- **Shape-type dispatch in planner**: Currently if/elif chains with `.lower()` comparison. Not registry-based, known debt, deferred.
- When adding new dispatch, prefer the `@register_feature` dict pattern over if/elif chains.

## Shape Names

- Canonical form is PascalCase, defined in `core.constants.ShapeType`: `"Rect"`, `"Circle"`, `"Polygon"`, `"RoundedRect"`
- All comparison code calls `.lower()` at function entry before dispatching
- Planner passes work with lowercase; adapters receive PascalCase from AST
- When adding shape dispatch, always normalize with `.lower()` first

## Data Flow Through Adapters

Adapter functions follow a consistent sequence:
1. Validate preconditions — raise `ValueError` if required fields missing
2. Build intermediate representation (hint dict or typed input)
3. Dispatch to specialized converter by feature type
4. Post-process via `replace()` for optional overrides
5. Return a single typed dataclass (never a tuple with mixed types)

## Generator Function Signature

All generators follow: `generator_fn(domain: Domain, params: FrozenParams, *, allow_empty=False)`
- `params` is always a frozen dataclass
- `allow_empty` is keyword-only (after `*`)
- No generator takes more than 3 positional parameters; everything else in the params object

## Deterministic Randomness

Generators that draw pseudo-random values (seed points, jitter, sampling) follow GN-18:

```python
@dataclass(frozen=True)
class VoronoiParams(BaseParams):
    seed_count: int | None = None
    seed: int = 0


def voronoi_generator(domain: Domain, params: VoronoiParams, *, allow_empty: bool = False) -> GeneratorResult:
    rng = np.random.default_rng(params.seed)
    ...
```

- `seed: int = 0` is the params field. The PML key is `seed`. The formatter emits it only when non-default.
- Construct `numpy.random.default_rng(seed)` inside the generator call. Never call `random.*` or `np.random.*` module functions.
- Draw order is part of the contract. Two calls with the same seed must consume the RNG in the same sequence, so reordering the sampling of an existing generator is a golden-output change.
- Reference implementation: `_sample_seeds` in `src/python/generators/area/voronoi.py`.

## Import Layering

No backward imports across layer boundaries:
- Generators import from `generators.core` and `core.*` — never from `src/python/resolution`
- Adapters import from both sides of the boundary they bridge (e.g., `src/python/layout_ast` and `src/python/ir`)
- Planner passes import from `cam.ops.*` and sibling modules — never from adapters
- Layout resolver imports generators — generators never import from resolver

## Pipeline Structured Output

`run_pipeline()` returns a result with `errors: list[str]` and `warnings: list[str]`. All layers should contribute to these lists rather than logging independently. This is the contract between layers and the pipeline orchestrator.

## DiagramIR Metadata

- `DiagramIR.metadata` is `dict[str, Any]` with JSON-serializable values
- Adapter collects raw data; renderer (`src/python/diagram_render/render_svg.py`) builds presentation chrome
- Metadata keys are descriptive strings: `"sheet_width"`, `"feature_counts"`, `"depth_info"`

## Coordinate Transform Timing

Two pipelines apply margin and y-flip at different points. Never mix.

**Diagram pipeline** — transforms early, in the adapter (`src/python/adapters/layoutast_to_ir.py`):
- X: `sx = margin + cx`
- Y: `sy = margin + working_height - y` (back origin, the default)
- Renderer receives `ViewportSpec(y_flip=False)` — no second flip

**CAM pipeline** — transforms late, at G-code export (`src/python/cam/post/gcode.py`):
- `_move_to_dict()` folds margin and optional Y-flip into the native-call dict in a single pass
- X: `x + margin_mm`
- Y: `sheet_height - (y + margin_mm)` when `y_origin="front"`, else `y + margin_mm`

The rule: diagram path bakes transforms into shape coordinates during IR generation. CAM path preserves working-area coordinates through the entire pipeline and transforms at the output boundary.

## PML Round-Trip Convention

Every field must survive `parse → format → parse` with an equal AST. `test_recipe_round_trips_to_identical_ast` in `tests/test_compositional_pml.py` enforces this for every recipe; a formatter that drops a field fails it even when formatting twice is stable.

- Formatter emits only non-default fields (e.g., dogbone omitted when all defaults)
- Parser accepts both detailed and simplified forms; formatter emits simplest valid form
- Idempotency: `format(parse(x))` is stable — formatting twice produces identical output

When adding a new Feature field: add it to the source parser, formatter, and round-trip tests. Incomplete coverage will silently drop the field.

## Planner Pass Accumulation

`PassAccumulator` deduplicates by `pass_key = (operation, diameter, kind, rotation, v_angle_deg, roundover_radius_mm)`. Multiple features with identical tool + operation share one `PassRecord` — moves are appended to the same record.

Each `plan_X_passes()` function: pick tool → call ops function → append moves to accumulator record. Ops functions (`src/python/cam/ops/`) are pure: `(geometry, setup, **params) → list[Move]`.

`PassAccumulator` collects warnings and errors separately. `plan_passes()` returns
`(passes, summary, warnings, errors)`. Callers must inspect errors before emitting
G-code. Required edge features that cannot be planned contribute errors and block
the affected setup's programs; valid planned passes remain diagnostic evidence.

Profile allowance/holding scheduling is shared across supported shape types.
Held allowance contours finish in deferred `profile_finish` passes; onion-skin
removal is deferred further into `release` passes. Output grouping may combine
normal operations per tool, but keeps release programs separate and last.

`build_edge_cut_plan()` returns the immutable contour/tool/depth plan shared by
edge G-code generation and blueprint adaptation. Blueprint drawing passes through
RemovalIntent, honors the caller's intents/tool set, and marks failed requests as
unplanned references. Keep planner geometry out of semantic Feature/RemovalIntent
fields; the computed plan belongs to the planner and drawing context.

RaisedPanel extends this shared plan with typed `PocketCutPlan` entries for its
gutter/field. `RaisedPanelSpec` lives in the dependency-light `src/python/layout_ast` package
and stores only profile dimensions and included angle. Computed Shapely regions
remain in the planner. Reuse offset-pocket and closed-profile operations for the
actual moves; do not introduce a second relief/surface implementation.

## Test Organization

- No shared pytest fixtures — all test state built via `_make_*()` factory functions inline in each test file
- Golden file pattern: generate → normalize → compare; auto-create if missing locally, fail in CI
- Use inline PML or files under `tests/fixtures/` for focused checks. Use `recipes/` when an integration test exercises a shipped example. `python -m cli.recipes` checks the full recipe collection separately.
- Parametrize with descriptive IDs: `pytest.param(..., id="profile_outside_through")`
- Property-based tests use Hypothesis `@st.composite` strategies for domain geometry

## Mode-Specific Fields on `DepthProfile`

When a new depth mode adds fields, enforce cross-field invariants in `__post_init__`:
- Field REQUIRED when mode matches (raise if absent)
- Field FORBIDDEN when mode doesn't match (raise if present)

Example from `DepthProfile.heightfield`:

```python
if self.mode == "heightfield" and self.image_path is None:
    raise ValueError("image_path required for heightfield mode")
if self.mode != "heightfield" and self.image_path is not None:
    raise ValueError(f"image_path only valid for heightfield mode, got mode={self.mode!r}")
```

This preserves PL-8 spirit (DepthProfile is semantic, not computed geometry) while keeping mode-specific parameters on the single dataclass rather than forking `RemovalIntent`. Matching serializers (`to_dict` / `from_dict`) must emit/require the field only when mode matches.

## Deferred maintenance

- Reordering fields on `RemovalIntent`, `Constraints`, or `Feature` can change positional constructor calls. Review call sites if changing field order.
- `Domain` splitting methods repeat some child-domain construction. Any shared implementation must preserve each child's geometry and local coordinate frame.
- Native move conversion repeats dictionary lookups, and `check_overlap()` compares pairs of intents. Measure each stage on representative jobs before changing it. See [Diagnose and measure](../../docs/workflows/diagnose-and-measure.md).
