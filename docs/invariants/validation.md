# Validation Invariants

**Applies to:** Removal checks, constraint validation

---

## Invariants

| ID | Type | Invariant | Description |
|----|------|-----------|-------------|
| VL-1 | HARD | GRADIENT_DEPTH_CHECK | Gradient depth <= sheet thickness |
| VL-2 | HARD | VCARVE_ANGLE_MATCH | V-carve angle must match tooling (within 1°) |
| VL-3 | HARD | 3D_OVERLAP_CHECK | Overlap requires x, y, AND z overlap, and the same `face` |
| VL-4 | HARD | Z_TOP_GTE_Z_BOTTOM | z_top >= z_bottom |
| VL-5 | HARD | MARGIN_ZONE_INVIOLABLE | Nothing extends into margin zone |
| VL-6 | HARD | OUTSIDE_PROFILE_OFFSET | Outside profiles add tool_diameter |
| VL-7 | HARD | TOOL_DIAMETER_FITS | Tool diameter <= min feature dimension |
| VL-8 | HARD | CROSS_FACE_WEB | Overlapping front/back area features leave >= `min_web` of material |

---

## Multi-sheet CAM Artifacts

Recipe CAM validation resolves every sheet before checking artifacts. Each
sheet uses its own AST, blueprint, optional back blueprint and sheet_N NC files.
Missing sheet artifacts error explicitly. Results retain each sheet and aggregate
all invariant/assertion checks; any sheet failure fails the job. Multi-sheet
goldens use a `sheets` mapping keyed by `sheet_1`, `sheet_2`, and so on.

Recipe and explicit-source validation resolve authored PML/nest with the current
machine, preset and tool configuration. Recipe validation uses `recipe_machine`
from `machines/defaults.yml` unless a machine is explicitly supplied, matching
recipe generation. Custom build inputs must be supplied
explicitly (`--machine`, `--preset`, `--endmills`, optional explicit `--feeds`), or
validation receives the invocation's in-memory AST. Metrics/manifests never select
tools or feeds. Stale, altered or absent reports cannot change expected geometry.
A mismatch requires a fresh source build, never recovery of old settings.

Explicit `--pml` with `--recipe` overrides the source for that recipe's artifacts.
Standalone explicit-source validation supports one sheet; use `--recipe` for
per-sheet matching. Source overrides retain their source directory for assets.

## Depth Validation

- Gradient depth must not exceed sheet thickness
- V-carve angle must match available tooling (±1° tolerance)

---

## Overlap Detection

True overlap requires intersection in all three dimensions:
- X ranges overlap AND
- Y ranges overlap AND
- Z ranges overlap

Two features at different Z depths do not overlap even if their XY projections intersect.

Overlap is also face-scoped: a front feature and a back feature never conflict,
because they are machined in separate setups from opposite surfaces.
`check_overlap` skips any pair whose `face` differs.

Bounding boxes are a conservative first check. For two engravings,
the pipeline supplies the diameter selected by the engraving planner. The check
may discard a bounding-box overlap only when the distance between their shared
planner paths exceeds that full diameter plus numerical tolerance. This uses
the cutter's full cylindrical width, including for ball and V bits, rather than
assuming a narrower cut at a particular depth. Crossing, touching and closely
spaced cuts retain the existing conflict policy. Missing tool diameter
and unsupported geometry retain the bounding-box check. Ramped engraving follows
the same XY path; its varying Z does not widen the conservative cutter envelope.

For two pockets, use the shared planner region for polygons with holes and
rectangles with islands. A pocket occupies the material it removes, excluding
those preserved regions. Unknown shapes retain their bounding box as a
conservative envelope. Discard a bounding-box overlap only when the two regions
have a positive separation greater than numerical tolerance; touching or
intersecting regions retain the existing conflict policy. Pockets with edge
treatments or dogbone relief keep the prior bounding-box check because their
boundary modifications are not represented by the plain pocket region.

Perpendicular elongated pockets are an existing allowed crossing pattern.
Retain the horizontal/vertical rule and recognize rotated plain convex pockets
using the long axes of their minimum rotated bounds. The bounds must have a
long-to-short ratio greater than 1.5, and normalized axes must be perpendicular
within numerical tolerance. This includes straight grooves clipped at the
parent boundary. Squares, nonconvex or modified pockets, parallel paths and
oblique crossings do not gain this rotated-pattern exemption. Face and depth
checks still apply before the crossing rule.

An inside profile may be nested within an outside profile when its entire
outline lies strictly inside the outer outline, leaving a positive wall greater
than numerical tolerance. These compensated cuts remove material on opposite
sides of the retained wall. Use exact Rect/Polygon outer regions and an inner
Rect/Polygon region or conservative Circle bounding box. Profile polygons use
only their outer loop, matching machining. Crossing or touching boundaries,
other side combinations, missing/unsupported outer geometry and boundary
modifiers retain the existing overlap checks. Containment in a bounding box
alone does not establish containment in a concave part.

A shallower chamfer or roundover on the same nominal outline as an inside or
outside profile is a compatible finishing operation. Roundovers must agree on
the retained side. For a chamfer on a distinct inner outline, its expanded
width envelope must remain strictly inside the containing outside profile.
Use actual Rect/Polygon geometry and leave missing-tool errors to the required
edge planner. Nonzero starting surfaces, full-depth edges, modified boundaries,
unproven containment and Bevel features retain existing checks.

A compound RaisedPanel can coexist with a deeper outside profile only when
its whole actual cell is strictly contained in the profile's valid Rect/Polygon
outline, with positive boundary clearance. Its planner separately proves that
cutting stays inside the cell. Inside profiles, touching/crossing outlines,
full-depth cuts, nonzero starts and modified boundaries retain overlap reports.
This is a geometry rule, not a recipe-name or region-ID waiver.
RaisedPanel border depth must remain below stock thickness; a through recess
is a hard error.

A circular hole may continue through a pocket floor when both features have
constant depth, start at the original surface and the hole ends strictly below
the floor. Its entire bounding envelope must lie inside the actual Rect/Polygon
pocket region, with
positive clearance from every wall, polygon hole and preserved island. Boundary
modifiers, rest pocketing, missing polygon geometry and unsupported pocket shapes
retain the existing checks. A pocket's fallback bounding box cannot establish
containment. Hole depths remain measured from the original sheet surface;
`through` resolves to the sheet thickness, not additional depth below the floor.

A shallow rectangular groove may meet a two-corner, relief-only notch operation
when an outside Polygon profile proves their shared part context. The profile
must be valid and end at the same depth as the relief. The reference point may
lie in retained material or in the proven notch cutout; it orients the bores
rather than identifying retained stock. Both feature envelopes must remain within its blank bounds. The
relief rectangle must open onto the blank edge, lie outside retained material,
and have its complete inner corner edge on the actual profile boundary. This
recognizes a back groove meeting existing perimeter finger notches without
treating every dogbone as a compatible pocket. Missing or invalid outlines,
unproven cutouts, other faces, wrong depths, nonzero starts, islands, rest
pocketing and edge treatments retain the overlap report. Normal groove dogbones
remain part of the requested groove; no region-name or recipe exception applies.

---

## Cross-Face Web (VL-8)

Front and back features that overlap in XY share the same material. Their
combined depth may not exceed `thickness − min_web`, or the two cuts break
through into each other. `check_cross_face_web` enforces this, erroring
strictly beyond the budget — equality passes.

Only area features participate (pocket, hole, engrave, raised_panel). Raised-panel
cells conservatively use their maximum border depth over the cell bounds.
Profiles are excluded:
their bounds cover the whole part and would flag every job that has any back
feature at all. `min_web: 0` on the Sheet disables the check.

---

## Margin Zone

The margin zone is inviolable:
- No cutting operations may enter it
- No part geometry may extend into it
- Outside profile tool paths must account for tool radius

---

## Tool Clearance

For outside profiles:
- Part edge + tool_diameter must fit within working area
- Tool centerline follows part edge, so actual cut extends by radius

For inside features:
- Tool diameter must be <= minimum feature dimension
- Otherwise feature cannot be machined

---

## Invariant Types

| Type | Meaning |
|------|---------|
| HARD | Violation breaks the system |

SVG path dimension assertions use the shared SVG path parser, including arc
commands, with 0.001mm curve flattening tolerance. Arc radii, flags and angles
are parameters, never XY coordinates in a path bounding box.

## Regression metrics

For each compared metric, a non-finite numeric value in the current result or reference fails the comparison before applying tolerance or set rules. Report the source and metric path, including the index for a numeric list.
