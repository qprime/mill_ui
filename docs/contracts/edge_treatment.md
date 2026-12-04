<!-- spec-style -->
# Edge Treatment and Edge Features

As-Of Date: 2026-02-24
Document Type: Feature Specification

---

## Two Distinct Systems

The codebase has two separate mechanisms for edge work. This split is intentional and must be preserved.

### 1. Edge Features (standalone machining operations)

Generators (`src/python/generators/loop/chamfer.py`, `src/python/generators/area/raised_panel.py`) and the PML resolver (`src/python/resolution/layout_resolver.py`) produce items with `feature.type == "bevel"`, `"chamfer"`, or `"roundover"`. The adapter converts these to `RemovalIntent` with `EdgeFeatureSpec` (a `BevelSpec | ChamferSpec | RoundoverSpec` union on `RemovalIntent.edge_feature`). These are **standalone machining operations** — boundary-following passes with computed offset and depth.

| Layer | Location |
|-------|----------|
| IR type | `src/python/ir/removal_intent.py` — `EdgeFeatureSpec = BevelSpec \| ChamferSpec \| RoundoverSpec` |
| Adapter | `src/python/adapters/ast_to_removal.py` — `_build_edge_feature_intent()` |
| Planner routing | `src/python/adapters/removal_to_planner.py` — routes to `edge_features` bucket |
| Planner input | `src/python/cam/planner/planner_input.py` — `EdgeFeatureInput` |
| Planner pass | `src/python/cam/planner/passes/edge.py` — `plan_edge_feature_passes()` |
| Tool selection | `src/python/cam/planner/passes/tools.py` — `pick_tool_for_edge()`, `pick_tool_for_roundover()` |
| Validation | `src/python/validation/removal_checks.py` — `check_edge_feature()` |

**Dispatch path:**
```
RemovalIntent.edge_feature (BevelSpec | ChamferSpec | RoundoverSpec)
  → _classify_feature() → "edge_features"
  → PlannerInput.edge_features (EdgeFeatureInput objects)
  → plan_edge_feature_passes() → V-bit or roundover bit toolpath in edge-*.nc
```

### 2. Edge Treatment Constraints (per-feature modifiers)

The PML `Edge` node attaches to shapes (pockets, profiles) as a child. It flows through resolution into `Constraints.edge_treatment` on the parent feature's `RemovalIntent`. These are **modifiers to existing operations** — they change how a pocket or profile is machined.

| Layer | Location |
|-------|----------|
| PML syntax | `src/python/pml/yaml_parser.py` — `Edge` node with `treatment`, `radius`, `distance`, `rough_allowance`, `finish_allowance` |
| AST node | `src/python/layout_ast/compositional.py` — `Edge` dataclass |
| Resolution | `src/python/resolution/layout_resolver.py` — extracts `Edge` → `Item.geometry.data["edge_treatment"]` |
| Adapter | `src/python/adapters/hints_to_removal.py` → `RemovalIntent.constraints.edge_treatment` |
| IR type | `src/python/ir/removal_intent.py` — `EdgeTreatment` on `Constraints` |
| Planner (allowance) | `src/python/cam/planner/passes/pocket.py`, `src/python/cam/planner/passes/__init__.py` — rough/finish splitting |

**Dispatch path (allowance):**
```
Constraints.edge_treatment (type: "allowance")
  → FeatureInput.edge_treatment
  → Pocket: rough raster + rough profile + finish profile (separate .nc)
  → Profile: rough offset + finish offset (separate .nc)
```

---

## Edge Types

### Edge features (on RemovalIntent.edge_feature)

| Type | Spec | Description |
|------|------|-------------|
| bevel | `BevelSpec(width_mm, angle_deg, inner_depth_mm)` | Angled cut on panel edge |
| chamfer | `ChamferSpec(width_mm, angle_deg)` | Angled cut on panel edge |
| roundover | `RoundoverSpec(radius_mm)` | Quarter-circle rounded edge |

### Edge treatments (on Constraints.edge_treatment)

| Type | Description | PML Syntax |
|------|-------------|------------|
| allowance | Multi-pass rough/finish operations | `edge allowance <rough_mm> <finish_mm>` |
| fillet | Decorative rounded edge | `edge fillet <radius_mm>` |
| chamfer | Decorative beveled edge | `edge chamfer <distance_mm>` |

---

## Allowance Semantics

Edge allowances enable multi-pass operations with different tools/strategies.

| Parameter | Description |
|-----------|-------------|
| rough_allowance_mm | Stock left after rough pass |
| finish_allowance_mm | Stock left after finish pass |

Multi-tool workflow:
1. Rough pass: Cut to boundary + rough_allowance (larger, faster tool)
2. Finish pass: Cut to boundary + finish_allowance (smaller, precision tool)

Edge allowances are per-edge intent, distinct from global kerf compensation.

---

## Kerf Compatibility

| Concept | Scope | Purpose |
|---------|-------|---------|
| Kerf compensation | Global, tool-dependent | Compensates for tool radius |
| Edge allowances | Per-edge, tool-independent | Multi-pass strategy intent |

Total offset = kerf_offset + edge_allowance

---

## V-bit Geometry

For a V-bit with included angle `V` cutting a feature of width `W` at face angle `A`:

| Parameter | Formula |
|-----------|---------|
| Half-angle of bit | `α = V / 2` |
| Cut depth from surface | `d = W × tan(A)` |
| Effective cutting radius | `r_eff = d × tan(α)` |
| Toolpath offset from boundary | `r_eff` (positive for outside, negative for inside) |

Implemented in `src/python/cam/planner/passes/edge.py`: `vbit_cut_depth()` and `vbit_effective_radius()`.

---

## Validation

`check_edge_feature()` in `src/python/validation/removal_checks.py` validates:

| Check | Severity | Condition |
|-------|----------|-----------|
| Positive width | Error | `width_mm <= 0` |
| Valid angle range | Warning | `angle_deg <= 0` or `angle_deg >= 90` |
| Non-negative inner depth (bevel) | Error | `inner_depth_mm < 0` |
| Depth within sheet (bevel) | Error | `inner_depth_mm > sheet_thickness_mm` |
| Cut depth within sheet (chamfer) | Error | Computed cut depth > sheet_thickness_mm |
| Positive radius (roundover) | Error | `radius_mm <= 0` |
| Radius within sheet (roundover) | Error | `radius_mm > sheet_thickness_mm` |
| V-bit availability | Warning | No V-bit with matching included angle |
| Tool clearance | Warning | Edge width > half the feature size |

---

## Resolution Behavior

1. Edge nodes extracted from shape children during resolution
2. Edge treatment stored in Item geometry data as `edge_treatment` dict
3. Edge nodes NOT emitted as separate items (metadata only)

---

## Implementation Status

| Capability | Status |
|------------|--------|
| Edge feature (bevel/chamfer) V-bit toolpath | Honored |
| Edge feature (roundover) roundover bit toolpath | Honored |
| Edge treatment allowance (rough/finish splitting) | Honored |
| Edge treatment fillet | Not implemented |
| Edge feature validation | Honored |

---

## Files

| File | Purpose |
|------|---------|
| `src/python/layout_ast/compositional.py` | Edge node definition |
| `src/python/ir/removal_intent.py` | `BevelSpec`, `ChamferSpec`, `RoundoverSpec`, `EdgeFeatureSpec`, `EdgeTreatment` |
| `src/python/pml/yaml_parser.py` | Edge parsing |
| `src/python/resolution/layout_resolver.py` | Edge extraction logic |
| `src/python/adapters/ast_to_removal.py` | AST → RemovalIntent with edge_feature |
| `src/python/adapters/hints_to_removal.py` | Item → RemovalIntent with edge treatment |
| `src/python/adapters/removal_to_planner.py` | Routes edge features to planner |
| `src/python/cam/planner/planner_input.py` | `EdgeFeatureInput` dataclass |
| `src/python/cam/planner/passes/edge.py` | V-bit and roundover toolpath generation |
| `src/python/cam/planner/passes/tools.py` | `pick_tool_for_edge()`, `pick_tool_for_roundover()` |
| `src/python/cam/planner/capabilities.py` | Capability audit |
| `src/python/validation/removal_checks.py` | `check_edge_feature()` validation |

---

## Roundover Bit Geometry

A simple bearingless roundover has a concave quarter-circle cutting profile.
For rounding radius `R` and full cutting diameter `D`:

| Parameter | Value |
|-----------|-------|
| Cut depth | `R` |
| Nose radius | `D/2 - R`, nonnegative |
| Toolpath offset from boundary | Nose radius (positive for outside, negative for inside) |

Implemented by `build_edge_cut_plan()` and `_roundover_cut_parameters()` in
`src/python/cam/planner/passes/edge.py`. A point-cutting bit (`D = 2R`) follows the nominal
edge. A nearby tool radius is not equivalent: the selected rounding radius must
match within 0.001mm. Invalid radius/diameter geometry is a planning error.
The simple model does not describe bearing hardware or a nose extending below
the modeled quarter-circle; those cutters need explicit geometry support.

The distinction between large diameter, small diameter and profile radius is
also explicit in the [Whiteside plunge-roundover dimensions](https://www.whitesiderouterbits.com/products/2052).
The axis-offset relationship here is derived from that quarter-circle geometry;
it does not treat the rounding radius as the nose radius.

`src/python/config/machine_loader.py` preserves `type: roundover` and
`roundover_radius_mm` from `machines/endmills.yml` into the planner tool model.
The radius is required for roundover tools and forbidden for other types. A
matching material/role/tool entry in the selected machine's cutting preset supplies
ordinary feeds/stepdown.
`Example 6mm point roundover` is an owner-authorized demonstration tool, not
verified shop inventory or manufacturer-recommended feeds. It models `R=6mm`,
`D=12mm`, no nose extension/bearing, and a zero axis offset.

---

## Adding New Edge Feature Types

To add a new edge feature type:

1. Define spec dataclass in `src/python/ir/removal_intent.py`
2. Add to `EdgeFeatureSpec` union
3. Add `FeatureType` constant in `src/python/core/constants.py`
4. Add `Feature` field in `src/python/layout_ast/layout.py`
5. Add AST gen node in `src/python/layout_ast/compositional.py`
6. Add PML parser support in `src/python/pml/yaml_parser.py`
7. Add resolver handler in `src/python/resolution/layout_resolver.py`
8. Add adapter branch in `src/python/adapters/ast_to_removal.py`
9. Add routing in `src/python/adapters/removal_to_planner.py`
10. Add planner_input parsing in `src/python/cam/planner/planner_input.py`
11. Add generator in `src/python/generators/loop/`
12. Add tool selection in `src/python/cam/planner/passes/tools.py`
13. Add planner handler in `src/python/cam/planner/passes/edge.py`
14. Add validation branch in `src/python/validation/removal_checks.py`
15. Add tool to `machines/endmills.yml` and its role/parameters to the selected machine's cutting preset
