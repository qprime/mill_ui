# PML (Panel Machining Language) Syntax Specification

PML is a YAML-based declarative language for defining CNC machining layouts. It compiles to LayoutAST.

## Design Principles

- **Declarative**: No control flow, no execution, pure data
- **Standard format**: Valid YAML with [parser validation](#closed-key-sets)
- **Dimension-explicit**: All dimensions use `mm` suffix for clarity (e.g., `100mm`)
- **Type-safe**: Shape types, feature types, and parameters are explicit

## Coordinate System

PML uses a **working-area coordinate system**:

- **Physical sheet dimensions** (`physical_width`, `physical_height` or `width`, `height`): The actual size of the material
- **Margin**: The clamp zone around the perimeter that cannot be machined (default 0mm)
- **Working area**: The cuttable zone, derived as `physical - 2*margin`

**All part coordinates are relative to the working area origin (0,0)**. The margin is applied automatically during G-code/SVG export.

This design makes it **impossible** to accidentally cut in the margin zone—that coordinate space doesn't exist internally.

### Tool Clearance for Outside Profiles

For outside profile cuts, don't place parts at the very edge of the working area. The validation will catch parts that are too close to the boundary and report an error.

**Simple rule:** Keep part edges ~10mm or more from working area boundaries. Use round numbers for coordinates.

```yaml
# Good - parts well within working area, simple coordinates
- Rect:
    at:
      x: 100mm
      y: 100mm
      width: 200mm
      height: 150mm
    children:
      - Profile: {side: outside, depth: through}
```

**Note:** `at.x` and `at.y` specify the part **center**, not the edge. A 200mm wide part at x=100mm has edges at x=0mm and x=200mm.

## Quick Example

```yaml
Sheet:
  physical_width: 420mm   # actual sheet size
  physical_height: 620mm
  thickness: 19mm
  margin: 10mm            # working area = 400x600mm

children:
  - Rect:
      id: door
      children:
        - Profile:
            side: outside
            depth: through
        - Frame:
            width: 50mm
            children:
              - Pocket:
                  depth: 6mm
```

## Closed Key Sets

`parse_pml_yaml` in `src/python/pml/yaml_parser.py` validates PML documents, including
required fields, supported value shapes and node structure. The parser is the
validation authority; see [PM-18](../invariants/pml.md#closed-key-sets-pm-18)
for the shared PML, nest and template contract. Tool and preset resolution happens
during compilation.

Every parsed mapping has a closed set of allowed keys (PM-18). Allowed values
reach the AST, `NestJob` or `TemplateDef`, following the syntax's default and
override rules. Unknown or misplaced keys raise `PMLParseError`; the error
identifies the context and lists the unknown and allowed keys. Checks run before
required-key and value checks. There are no implicit aliases: `depht` does not
mean `depth` and `w` does not mean `width`.

PM-18 validates parser retention, structure and supported option keys for the
selected assembly type. Unsupported Assembly options and non-Grid
`Place.layout` configurations raise before resolution.

Node wrappers contain only their type key. All options, including `id`,
`feature`, `children` and `at`, belong inside the node's mapping and are accepted
only by nodes that retain them. A shape accepts at most one feature, supplied
as `feature:` or one Feature child. Line, Polyline and Spline `children` may
contain only that Feature child. Standalone Features at the document root, in
component/template bodies, as `AtPosition.child` or as `Place.layout` are invalid;
attach the Feature to a shape. Parameterized component bodies are checked when
instantiated. `feature: {}` is invalid.

Rect, RoundedRect and Ellipse placement and size use
`at: {x, y, width, height}`. Circle and Polygon `at` mappings accept only `x`
and `y`; set circle size with `diameter` or `radius`, and polygon size with
`points`. Every supplied `at` requires both `x` and `y`.

Template documents contain only `Template:`, whose keys are `name`, `params`
and `body`. Nest callers may override only declared parameters and cannot
supply the reserved `outer_w` or `outer_h` values. A default like
`rail_h: ${stile_w}` takes the effective numeric value of another dimension
after caller overrides. Explicit values win. References cannot be chained.

## Document Structure

A PML document has the following top-level keys:

```yaml
project: "optional project name"    # Optional
kerf: 3.175mm                       # Optional geometry-generation kerf (not cutter identity)
Sheet:                              # Required
  physical_width: 1220mm            # or 'width' for backward compat
  physical_height: 2420mm           # or 'height' for backward compat
  thickness: 19mm
  margin: 10mm                      # Optional, default 0mm (working area = 1200x2400)
  material: mdf                     # Optional, default "mdf" — validated by the selected machine cutting preset at build time
  gcode_output: per-tool            # Optional, default "per-operation"
  safe_z: 15mm                      # Optional retract height above the stock top (see below)
Surface:                              # Optional — full-sheet facing passes
  depth: 0.5mm
  passes: 2
  stepover: 70%
  direction: x
  cool_every: 5
  cool_dwell: 3s
  margin: 5mm
components:                         # Optional reusable components
  my_component:
    params: {width: 100mm}
    body: {Rect: {children: [...]}}
children:                           # Required - list of child nodes
  - Rect: {...}
  - Circle: {...}
```

### Sheet safety dimensions

Use finite numbers or millimeter dimensions for `safe_z` and `min_web`. The parser rejects booleans, explicit nulls and non-finite values. Omit a field to use its default. Minimum web thickness can be zero. Retract height must be strictly positive.

### Retract Height (`safe_z`)

`safe_z` is the height above the stock top (Z0) that the tool lifts to between cuts. Rapids run at this height, and each cut entry feeds down from it. Set it when something taller than the stock sits in the cut area, such as a clamp or fixture inside the margin. It must be > 0.

When `safe_z` is absent, the selected machine's `defaults.safe_z_mm` applies. Recipe builds select the recipe machine from `machines/defaults.yml`. [Retract height defaults](../invariants/defaults.md#safety-defaults)

### Working-Area Dimensions

As an alternative to specifying physical sheet dimensions, you can specify the working area directly using `working_width` and `working_height`. The parser derives physical dimensions as `working + 2*margin`:

```yaml
Sheet:
  working_width: 1200mm     # cuttable area width
  working_height: 1200mm    # cuttable area height
  thickness: 19mm
  margin: 10mm              # physical sheet = 1220x1220mm
```

If multiple size forms are supplied for one axis, they must imply the same
physical size. For example, `width: 1220mm`, `physical_width: 1220mm` and
`working_width: 1200mm` agree with `margin: 10mm`. Conflicting declarations raise
instead of selecting one silently. Width and height are checked independently.

This is useful when you want to work in a coordinate system where (0,0) is the corner of the cuttable zone without thinking about physical sheet size.

Generate a starter file with working-area dimensions using:

```bash
python -m cli.mill --init_project layout --sheet 1220x1220 --thickness 19 --margin 10
```

For assembly projects (finger-jointed boxes, etc.), use:

```bash
python -m cli.mill --init_project assembly --sheet 800x600 --thickness 6
```

For nesting projects, use:

```bash
python -m cli.nest --init_project --sheet 1220x2440 --thickness 19
```

## Dimensions

All dimensions use the `mm` suffix:

```yaml
width: 100mm      # Integer
height: 50.5mm    # Float
depth: 6mm
```

The formatter can use scientific notation for small dimensions. For example,
`1e-05mm` means `0.00001mm`. Bare numbers without `mm` are also accepted.

```yaml
width: 100        # Interpreted as 100mm
```

## Surface (Full-Sheet Facing)

The `Surface` top-level key adds full-width raster facing passes — for spoilboard surfacing, stock prep, or face milling. The resolver desugars it into full-sheet pocket items.

```yaml
Surface:
  depth-per-pass: 0.5mm # Required — depth per pass
  passes: 2             # Optional, default 1 — number of stacked passes
  stepover: 70%         # Optional, default 70% — tool diameter percentage
  direction: x          # Optional, default "x" — raster direction ("x" or "y")
  cool_every: 5         # Optional, default 0 — retract every N rows (0 = disabled)
  cool_dwell: 3s        # Optional, default 0s — dwell time at safe-z per cooling retract
  margin-overrun: 5mm   # Optional, default 0mm — overscan beyond working area
```

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `depth-per-pass` | dimension | *required* | Material removal per pass |
| `passes` | integer | 1 | Number of stacked passes (each removes `depth-per-pass` more) |
| `stepover` | percentage | 70% | Tool diameter overlap between rows |
| `direction` | `x` or `y` | `x` | Raster sweep direction |
| `cool_every` | integer | 0 | Insert cooling retract every N rows (0 = disabled) |
| `cool_dwell` | duration | 0s | Dwell time at safe-z during cooling retracts |
| `margin-overrun` | dimension | 0mm | Overscan beyond working area edges |

Multi-pass example: with `depth-per-pass: 0.5mm` and `passes: 3`, pass 0 cuts 0→0.5mm, pass 1 cuts 0.5→1.0mm, pass 2 cuts 1.0→1.5mm. Surface items are exempt from working-area bounds validation (overscan is intentional).

## G-code Output Modes

Controls how G-code files are grouped. Set on the Sheet block:

```yaml
Sheet:
  width: 600mm
  height: 400mm
  thickness: 19mm
  gcode_output: per-tool    # or per-operation (default)
```

| Mode | Behavior | Use Case |
|------|----------|----------|
| `per-operation` | One file per operation+tool (e.g. `pocket-9.53mm.nc`, `profile-3.18mm.nc`) | Production runs, maximum control between operations |
| `per-tool` | One file per tool (e.g. `9.53mm.nc`, `3.18mm.nc`) | One-offs, fewer files, fewer operator mistakes |

In `per-tool` mode, all operations sharing the same tool are concatenated into a single G-code file. The planner's internal operation ordering (pockets before profiles) is preserved within each file.

File names carry the tool diameter. When two different tools of the same diameter would share a name, each file gets a suffix from the attributes that differ, in this order: kind (`flat`, `ball`, `vbit`, `roundover`), V-angle (`60deg`), roundover radius (`r6mm`), rotation (`upcut`). A 90° and a 60° chamfer V-bit, both 12.7mm, write `edge-12.70mm-90deg.nc` and `edge-12.70mm-60deg.nc` (`12.70mm-90deg.nc` and `12.70mm-60deg.nc` in `per-tool` mode).

## Node Types

Each node is a single-key object where the key is the node type:

```yaml
- Rect:
    id: my_rect
    children: [...]

- Circle:
    diameter: 50mm
    feature:
      type: hole
      depth: 10mm
```

### Shapes

#### Rect

Rectangle filling parent region or positioned explicitly.

```yaml
- Rect:
    id: panel              # Optional identifier
    label: "Door Panel"    # Optional display label (defaults to id)
    feature:               # Optional inline feature
      type: profile
      side: outside
      depth: through
    children:              # Optional nested nodes
      - Pocket: {depth: 6mm}
```

With explicit position:

```yaml
- Rect:
    id: cutout
    at:
      x: 100mm
      y: 50mm
      width: 200mm
      height: 150mm
    feature:
      type: pocket
      depth: 6mm
```

#### Circle

```yaml
- Circle:
    diameter: 50mm         # Either diameter or radius
    # radius: 25mm
    label: "Dowel Hole"    # Optional display label
    feature:
      type: hole
      depth: through
```

#### RoundedRect

```yaml
- RoundedRect:
    radius: 10mm
    corners: [tl, tr]      # Optional: only round these corners
    feature:
      type: profile
      depth: through
```

#### Polygon

```yaml
- Polygon:
    id: custom_shape
    label: "Bracket"       # Optional display label (defaults to id)
    points:
      - [0mm, 0mm]
      - [100mm, 0mm]
      - [100mm, 50mm]
      - [50mm, 100mm]
      - [0mm, 50mm]
    feature:
      type: profile
      depth: through
```

#### Triangle

```yaml
- Triangle:
    base: 100mm
    height: 80mm
    label: "Gusset"        # Optional display label
    feature:
      type: pocket
      depth: 5mm
```

#### Ellipse

```yaml
- Ellipse:
    rx: 50mm
    ry: 30mm
    feature:
      type: pocket
      depth: 6mm
```

With positioning (rx/ry omitted → fills region):

```yaml
- AtPosition:
    x: 100mm
    y: 150mm
    width: 100mm
    height: 60mm
    child:
      Ellipse:
        feature:
          type: profile
          side: outside
          depth: through
```

#### Arch

Use `shape`, `span` and `rise` together to give a rectangular opening a curved
top. Put the [Frame](#frame) **outside** the Arch to size the opening first.
For example, this standalone layout pockets a soft cathedral in a door blank.

```yaml
Sheet: {width: 381mm, height: 609.6mm, thickness: 19mm}
children:
  - Frame:
      width: 50.8mm
      children:
        - Arch:
            shape: cathedral
            span: "85%"
            rise: 22.225mm
            children:
              - Pocket: {depth: 5mm}
```

Choose `eyebrow` for a low circular segment. In both modes the arch fills its
parent region. Optional positive `width` and `height` override the corresponding
dimensions about the same center. Use `AtPosition` to choose another center.

- `span` requires a percentage greater than 0% and at most 100%. For an opening
  of width `W`, the curved width is `W × span / 100` with span in percentage
  points. Each side gets half the unused width as a flat shoulder. At 100% the
  curve meets the sides directly.
- `rise` is a positive length in millimeters, strictly less than the opening
  height. The peak stays at the top center. Increasing rise lowers the
  shoulders and leaves their widths unchanged. The sides and bottom are straight.
  An eyebrow's rise cannot exceed half the curved width. All dimensions and
  percentages must be finite.

In this example the opening is 279.4 mm wide. The 237.49 mm curve leaves
20.955 mm on each side, even if the rise increases to 38.1 mm. When the
door is resized, the percentage scales with the opening and the rise stays
fixed. Use a percentage such as `"85%"` for a component or template argument
too. See the [two-door recipe](../../recipes/doors/arched_panel_doors/)
and the [nest template](nest_syntax.md#arched-panel).

**Curve geometry.** Measure `x` from the center and `y` upward from the
shoulder line. For half-span `a`, rise `h` and `|x| ≤ a` the curves are

| Shape | Height above the shoulder |
| --- | --- |
| `cathedral` | `y = h × (1 + cos(πx/a)) / 2`, with horizontal tangents at both ends |
| `eyebrow` | `y = sqrt(R² − x²) − (R − h)`, where `R = (a² + h²) / (2h)` |

Layout resolution samples each curve symmetrically, including the peak and both
ends. The maximum distance between the mathematical curve and the polygon
chords is 0.01 mm before output rounding. Blueprint and removal intent use
that same polygon. Nesting rotates the completed outline with the door.

**Semicircular arch.** The existing form requires `width`, `height` and
`radius`. The radius sets both half-span and rise. Keep `shape`, `span` and
`rise` out of this form. An immediate Frame **inside** either kind of Arch
insets the actual outline once for all its children.

```yaml
- Arch:
    width: 500mm
    height: 800mm
    radius: 250mm
    children:
      - Profile: {side: outside, depth: through}
      - Frame:
          width: 60mm
          children:
            - RaisedPanel: {border_width: 25mm, border_depth: 6mm, field_depth: 2mm}
```

#### Line / Polyline / Spline

```yaml
- Line:
    orientation: horizontal  # or vertical
    feature: {type: engrave, depth: 0.5mm}

- Polyline:
    points: [[0.0, 0.0], [0.5, 0.0], [0.5, 0.5], [1.0, 0.5]]
    feature: {type: engrave, depth: 0.3mm}

- Spline:
    points: [[0.0, 0.5], [0.25, 0.6], [0.5, 0.4], [0.75, 0.6], [1.0, 0.5]]
    tolerance: 0.1mm
    feature: {type: engrave, depth: 0.3mm}
```

### Layout Containers

#### Inset

Shrink all sides by specified amount:

```yaml
- Inset:
    distance: 25mm
    children:
      - Pocket: {depth: 6mm}
```

#### Frame

Create a frame border around content:

```yaml
- Frame:
    width: 50mm
    children:
      - Pocket: {depth: 6mm}
```

The required `width` sets the left and right insets. The optional
`rail_height` sets the top and bottom insets and defaults to `width`.
Insets must be nonnegative and leave a positive inner width and height.
An immediate Frame inside Arch applies one uniform inset to the actual arch boundary. Every milling
child, including a reusable component, receives that same inset outline.
The inset must leave one connected region. Frames in other placements retain
their rectangular layout behavior.

#### Grid

Divide region into rows × cols cells:

```yaml
- Grid:
    rows: 4
    cols: 2
    gap: 10mm
    children:
      - Cell:
          children:
            - Circle: {diameter: 20mm}
```

#### Split

Window-pane style division:

```yaml
- Split:
    rows: 2
    cols: 3
    rail: 40mm      # Horizontal dividers
    mullion: 30mm   # Vertical dividers
    children: [...]
```

### Generators

#### Profile

A `Profile` generator requires `side`. An attached `feature` with `type: profile` may omit it and defaults to outside compensation at machining intent. Both forms accept only `outside`, `inside` or `on` when the key is present. Parsing fails at the side field for any other value, including null. Use `on` explicitly for an uncompensated path.

Cut around shape boundary:

```yaml
- Profile:
    side: outside       # outside | inside | on
    depth: through      # or specific depth like 10mm
    tab_count: 4        # Optional holding tabs (mutually exclusive with onion_skin_mm)
    tab_height: 3mm
    tab_width: 10mm     # Optional, auto-calculated if omitted
    onion_skin_mm: 0.3  # Optional onion skin holding (mutually exclusive with tabs)
```

#### Pocket

Clear material from enclosed area:

```yaml
- Pocket:
    depth: 6mm
```

#### RaisedPanel

Carves a decorative field in one board. The surrounding frame stays at the
original face. The field is raised **relative to the bottom of the recess**;
`field_depth: 2mm` still places its flat top 2mm below the original face.
All depths are measured from that face.

```yaml
- RaisedPanel:
    profile: gutter
    border_width: 25mm
    border_depth: 6mm
    field_depth: 2mm
    v_angle: 90
```

`gutter` (the default) clears a flat-bottom recess with an endmill, then uses a
V-bit to cut the slope up to the field. `border_width` is the complete distance
from the cell boundary to the field. This example has a vertical outer wall,
21mm of flat floor at 6mm depth, and a 4mm-wide, 45° slope up to the 2mm field.
The 25mm border is not a continuous shallow slope.

`v_groove` cuts a V-shaped recess and optionally pockets the field:

```yaml
- RaisedPanel:
    profile: v_groove
    border_depth: 6mm
    field_depth: 2mm
    v_angle: 60
```

Omit `border_width` in this mode: the included bit angle and depths determine it.
The example's transition is 5.774mm wide. Use `field_depth: 0mm` for a plain V
with the center untouched; a 90° bit at 6mm depth produces a 12mm-wide groove.
No field-pocket pass is emitted at zero field depth.

| Parameter | Contract |
|-----------|----------|
| `profile` | `gutter` (default) or `v_groove` |
| `border_depth` | Required, positive, less than stock thickness |
| `field_depth` | Required, `0 <= field_depth < border_depth` |
| `border_width` | Required for `gutter`; forbidden for `v_groove` |
| `v_angle` | Included V-bit angle in degrees, default 90; must match an available tool |

For depth `D`, field depth `F`, and included angle `A`, the inner slope's run is
`(D - F) * tan(A/2)`. The V-tip contour lies this distance outside the field.
The minimum total border width is `(2D - F) * tan(A/2)`; a gutter must be at least
this wide, and a V-groove uses exactly this width. A wider included angle makes
a wider, shallower-sided groove: 30° is narrower than 60°, 90°, or 120°.
The bit diameter must be at least `2D * tan(A/2)`. A 120° bit at 6mm depth would
need at least 20.785mm cutting diameter; the recipe's 12.7mm tools cannot do it.

The planner uses offset-contour pocket clearing and layered V-bit contours,
with exact angle matching. It never substitutes a nearby angle, surface raster,
or ball-nose strategy. Required tools, connected insets, and complete cutting
footprints inside the cell are checked; an impossible request errors instead
of silently disappearing. Rectangular and arched outlines are demonstrated in
[raised-panel doors](../../recipes/doors/raised_panel_doors/README.md).
Domains with holes and nonzero starting surfaces are unsupported.

Flat cutters leave rounded inside corners and retained corner stock. Sharp
internal corners, arbitrary broad shallow ramps, and shaped molding profiles
are outside this operation. See the recipe's actual-G-code cross-sections and
corner proof before treating a blueprint fill as a fully cleared sharp corner.

#### Chamfer

Beveled edge treatment:

```yaml
- Chamfer:
    width: 5mm
    depth: 5mm
```

Width and depth describe the finished bevel; its slope is measured from the
stock surface. The tip follows the nominal edge. Equal width and depth require
a 90° V-bit. Other slopes require the complementary included angle
`180 - 2 * atan(depth / width)`. A nearest available bit that cannot reproduce
the dimensions within 0.001mm, or whose radius is smaller than the width, is an
error. The same nominal-edge path applies to outer edges and opening rims.

#### Roundover

Rounded (fillet) edge using a roundover bit:

```yaml
- Roundover:
    radius: 6mm
```

The selected bearingless quarter-circle tool must match the specified radius
within 0.001mm. The axis offset is its nose radius,
`cutting_diameter / 2 - roundover_radius`, with the sign chosen for the retained
side. A point cutter whose diameter is twice the rounding radius follows the
nominal edge. The deepest pass reaches the rounding radius below the surface.
An impossible diameter or mismatched tool radius errors instead of cutting an
approximation.

The machine-library entry uses `type: roundover` and `roundover_radius_mm`, plus
the normal cutting diameter, flute/shank dimensions and material feeds. The
checked-in `Example 6mm point roundover` is an owner-authorized recipe tool with
12mm cutting diameter and example MDF feeds; its presence is not a claim of
shop ownership. Bearing-guided or extended-nose tools are outside this simple
geometry model.

#### SplitGrid

Divide region into grid, apply children to all cells:

```yaml
- SplitGrid:
    rows: 2
    cols: 2
    gap: 35mm
    children:
      - RaisedPanel: {...}
```

#### SplitHorizontal / SplitVertical

Divide into strips:

```yaml
- SplitHorizontal:
    count: 3
    gap: 20mm
    children:
      - Pocket: {depth: 6mm}
```

#### SplitHorizontalGaps

Apply children to gaps (louver/dado patterns):

```yaml
- SplitHorizontalGaps:
    count: 12
    gap: 12mm
    children:
      - Pocket: {depth: 8mm}
      - Chamfer: {width: 4mm, depth: 2mm}
```

#### Lines

Parallel line pattern:

```yaml
- Lines:
    angle: 45
    spacing: 25mm
    width: 4mm
    depth: 3mm
```

#### ConcentricBorder

Rings inset from the parent outline, either pocketed as grooves or engraved as single lines.

List form, one ring per inset:

```yaml
- ConcentricBorder:
    insets: [15mm, 30mm, 45mm]
    groove: 4mm
    depth: 2mm
```

Count form, evenly spaced rings:

```yaml
- ConcentricBorder:
    count: 6            # number of rings
    step: 10mm          # distance between consecutive rings
    start: 15mm         # first inset; default: step
    join: round         # mitre (default) | round | bevel
    mode: pocket        # pocket (default) | engrave
    groove: 4mm         # pocket mode only
    depth: 2mm
```

`count`, `step` and `start` expand to insets `start + i·step` for `i` in `0 .. count-1`.

| Key | Required | Notes |
|---|---|---|
| `insets` | one form | List of positive, distinct insets. Not combined with `count`/`step`/`start`. |
| `count` | one form | At least 1. Requires `step`. |
| `step` | with `count` | Positive. In pocket mode, at least `groove`. |
| `start` | no | Positive. Only valid with `count`. |
| `join` | no | Corner style of each inset. See below. |
| `mode` | no | `pocket` cuts each ring as a groove `groove` wide, starting at the inset. `engrave` cuts each ring boundary as a closed line with the engrave tool. |
| `groove` | pocket mode | Groove width. Rejected in engrave mode. |
| `depth` | yes | Cut depth. |

In pocket mode, rings must not overlap: sorted insets must be at least `groove` apart. Rings exactly `groove` apart touch.

`join` only changes concave corners and holes. An inward offset of a convex corner is always sharp, so `join: round` has no effect on a plain `Rect`. For rounded rings on a convex panel, use a `RoundedRect`, `Circle` or `Ellipse` parent; the rings follow its outline.

Rings that do not fit are skipped. An inset that splits the parent into several regions gives each region its own ring. A pocket ring that no flat tool in the tool library fits is skipped with a warning naming the smallest flat tool.

**Rings around a hole.** Under a parent whose region has a hole, each inset also grows the hole, so rings ripple outward from the island as well as inward from the edge. Use `Subtract`:

```yaml
- Rect:
    children:
    - Subtract:
        inner_inset: 60mm
        children:
        - ConcentricBorder:
            count: 3
            step: 8mm
            join: round
            groove: 4mm
            depth: 2mm
```

In engrave mode, each inset on a holed region cuts two lines: the shrunken outer boundary and the grown hole. Along the sides, rings stop once the inset reaches half the width of the `Subtract` ring. With `join: round` the corners can still leave small separate regions, and these are cut too; engrave mode skips regions under 1 mm². Keep the last inset below half the ring width.

#### XPanel

X-pattern decoration:

```yaml
- XPanel:
    bar_width: 50mm
    depth: 6mm
```

#### Fluting

Parallel decorative grooves with ramped Z entry/exit:

```yaml
- Fluting:
    spacing: 20mm             # center-to-center distance between grooves
    depth: 3mm                # max depth at center of groove
    ramp: 15mm                # horizontal distance for Z entry/exit taper (default: 10mm)
    angle: 0                  # groove direction in degrees, 0 = horizontal (default: 0)
    inset: 10mm               # margin from domain edge before first groove (default: 0mm)
```

Parameters:
- `spacing` (required): Center-to-center distance between grooves
- `depth` (required): Maximum groove depth
- `ramp`: XY distance along the groove for each Z entry/exit taper, clamped to half the path length. 0 = flat-bottom (default: 10mm)
- `angle`: Groove direction in degrees, counter-clockwise from the X axis. 0 = horizontal (along X), 90 = vertical (default: 0)
- `inset`: Margin from domain edge before first groove (default: 0mm)

Best results with a ball-nose endmill for classical rounded groove cross-section.

#### Radial

Angular pattern placement around a center point. A single `Radial` key with an `element` sub-object that determines what gets placed.

**Shared placement parameters (all element types):**

| Parameter | Required | Default | Description |
|-----------|----------|---------|-------------|
| `rays` | Yes | — | Number of major angular divisions |
| `minor_subdivisions` | No | 0 | Minor divisions per major interval |
| `start_angle` | No | 0 | Starting angle in degrees |
| `end_angle` | No | 360 | Ending angle (for arcs) |
| `radius` | No | domain-derived | Distance from center |
| `depth` | Yes | — | Engrave/pocket depth |

Angles are absolute, counter-clockwise from +X. `end_angle` defaults to 360°,
independently of `start_angle`. For a full circle starting at 45°, set
`start_angle: 45` and `end_angle: 405`; for clock labels starting at the top,
use 90°–450°. A 360° span omits the repeated endpoint. A partial arc includes
both endpoints, so 45°–360° is a 315° arc rather than a rotated full circle.

**Element: pocket** — pocketed wedge regions between rays:

```yaml
- Radial:
    rays: 12
    depth: 4mm
    element:
      type: pocket
      shape: arc           # triangle (default) or arc
      bar_width: 10mm      # raised bar width between pockets (default: 0mm)
      center_shape: circle # circle, square, diamond, hexagon (optional)
      center_size: 50mm    # size of central island (required if center_shape set)
```

**Element: tick** — radial tick marks for dials, gauges:

```yaml
- Radial:
    rays: 12
    minor_subdivisions: 4
    depth: 0.3mm
    element:
      type: tick
      tick_length: 15mm       # major tick length (default: auto)
      minor_tick_length: 8mm  # minor tick length (default: auto)
      inward: false           # ticks point toward center (default: false)
      labels: true            # add numeric labels (default: false)
      label_list: [12, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11]  # custom labels
      label_height: 3mm       # text height (default: 3mm)
```

**Element: label** — text labels at angular positions:

```yaml
- Radial:
    rays: 12
    depth: 0.3mm
    element:
      type: label
      values: [12, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11]
      height: 4mm            # text height (default: 3mm)
```

**Element: svg** — SVG stamp placed at each angular position:

```yaml
- Radial:
    rays: 8
    depth: 0.3mm
    element:
      type: svg
      path: "M 0 0 L 20 10 L 0 20 Z"  # inline path data or .svg file
      scale: fit           # fit (default), fill, none
      rotate: true         # rotate to face outward (default: true)
      size: 30mm           # stamp bounding box size (optional, auto-derived)
```

#### Phyllotaxis

Motifs placed on a golden-angle spiral centered on the parent shape. Point `i` sits at radius `spacing·√i` and polar angle `i·angle`. Points whose motif leaves the parent are dropped. A single `Phyllotaxis` key with an `element` sub-object that selects the motif.

**Shared parameters (all element types):**

| Parameter | Required | Default | Description |
|-----------|----------|---------|-------------|
| `count` | Yes | — | Points attempted; points whose motif leaves the parent are dropped |
| `spacing` | Yes | — | `c` in `r = c·√i`; at the golden angle this is the closest distance between any two points |
| `angle` | No | 137.5077640500 | Degrees between consecutive points; default is the golden angle `180·(3 − √5)` |
| `depth` | hole: No; pocket, svg: Yes | hole: `through` | `through` or a dimension for `hole`; a dimension for `pocket` and `svg` |
| `scale_with_radius` | No | false | `pocket` and `svg` only: motif `i` is scaled by `√((i+1)/count)` |
| `min_size` | With `scale_with_radius` | — | Motifs scaled below this size are dropped; required with `scale_with_radius` and rejected without it |

`Phyllotaxis` is a leaf node; `children` and `feature` are rejected.

**Spacing rule.** Let `d_min` be the closest distance between any two of the `count` spiral points. A hole or pocket requires `diameter < d_min`. An SVG motif requires `size·√2 < d_min`: the diagonal of its square bounds the motif under any rotation. At the golden angle `d_min = spacing`. At other angles `d_min` is computed from the points and can be much smaller, because points on the same arm converge as `i` grows (200 points at `spacing: 7mm, angle: 90` give `d_min` = 0.997mm). `count: 1` has no pair and no spacing limit.

**Pocket size and tools.** A circular pocket must be larger than the flat tool that cuts it; a pocket at or below the tool diameter produces no toolpath. With `scale_with_radius`, choose `min_size` above the smallest flat tool on the machine so the inner motifs that remain can be cut.

**Element: hole** — drilled or helix-bored holes (sunflower):

```yaml
- Phyllotaxis:
    count: 200
    spacing: 7mm
    depth: through
    element:
      type: hole
      diameter: 5mm
```

`scale_with_radius` and `min_size` are rejected for holes: each scaled diameter would need a different tool.

**Element: pocket** — circular pockets:

```yaml
- Phyllotaxis:
    count: 150
    spacing: 8mm
    angle: 137.5077640500
    depth: 3mm
    scale_with_radius: true
    min_size: 4mm
    element:
      type: pocket
      diameter: 6mm        # must be less than the closest-pair distance of the points
```

**Element: svg** — an SVG motif at each point:

```yaml
- Phyllotaxis:
    count: 120
    spacing: 10mm
    depth: 0.3mm
    element:
      type: svg
      path: "M 0 0 L 20 10 L 0 20 Z"   # inline path data or a .svg file, as Radial svg
      size: 6mm            # stamp bounding square; the motif is always fitted inside it
      feature: engrave     # engrave (default) | pocket
      rotate: true         # turn each motif to face outward (default: true)
```

The motif is always fitted (`fit`) into the `size` square. `scale` and `svg_unit` are rejected, because `fill` and `none` let the motif exceed `size` and void the spacing rule.

#### Curve

Analytic curve engraved as a polyline, centered on the parent shape and clipped to it. A single `Curve` key with a `type` that selects the curve family.

**Shared parameters (all curve types):**

| Parameter | Required | Default | Description |
|-----------|----------|---------|-------------|
| `type` | Yes | — | Curve family: `rose`, `spirograph`, `lissajous`, `superformula`, `harmonograph` |
| `depth` | Yes | — | Engrave depth |
| `size` | No | per type | Overall size of the figure; each type below states how it applies and whether it defaults |
| `rotation` | No | 0 | Rotation in degrees, counter-clockwise |
| `tolerance` | No | 0.05mm | Maximum chord deviation when sampling the curve |
| `min_length` | No | 0mm | Drop clipped pieces shorter than this |

`Curve` is a leaf node; `children` and `feature` are rejected. A key that neither the shared table nor the curve's type lists is rejected with the type's known keys. Wrap it in `AtPosition` or `Frame` to place it off-center, or in [`Repeat`](#repeat) to transform copies of the curve.

**Type: rose** — `r = cos(k·θ)`. Odd `lobes` draws that many petals; even `lobes` draws twice as many. `size` is the diameter of the curve's bounding circle and defaults to 90% of the smaller parent dimension.

```yaml
- Curve:
    type: rose
    lobes: 5
    depth: 0.3mm
```

```yaml
- Curve:
    type: rose
    lobes: 4
    depth: 0.3mm
    size: 120mm
    rotation: 22.5
    tolerance: 0.05mm
    min_length: 3mm
```

**Type: spirograph** — stacks of closed trochoids around one unit ring, grouped in `layers`. Each layer is drawn from integer `points` and `step` and a dimensionless `pen`. With `p = points`, `q = step`, `r = q / p`, `d = pen · r` and `k = c / r`:

| `mode` | `c` | Curve, `t ∈ [0, 2πq]` |
|---|---|---|
| `inside` (hypotrochoid) | `1 − r` | `x = c·cos t + d·cos(k·t)`, `y = c·sin t − d·sin(k·t)` |
| `outside` (epitrochoid) | `1 + r` | `x = c·cos t − d·cos(k·t)`, `y = c·sin t − d·sin(k·t)` |

- The curve has exactly `points` outer lobes. Consecutive lobes along the path are `step · 360 / points` degrees apart, so the path visits every `step`-th lobe, like the star polygon {p/q}.
- It closes exactly after `step` turns.
- Its largest radius is `c + d`.
- `pen: 0` draws a circle of radius `c`. `pen < 1` draws rounded lobes, `pen: 1` cusps, `pen > 1` loops.

```yaml
- Curve:
    type: spirograph
    depth: 0.3mm
    layers:
      - points: 5
        step: 2
        pen: 0.8
```

```yaml
- Curve:
    type: spirograph
    depth: 0.3mm                 # default depth for every layer
    size: 180mm                  # outer diameter of the whole stack (default: 90% of the smaller parent dimension)
    rotation: 0                  # degrees, added to every strand
    tolerance: 0.05mm
    min_length: 0mm
    max_cut_length: 50000mm      # total engraved length allowed for this node
    layers:
      - points: 5                # outer lobes; integer >= 1
        step: 2                  # lobe step and turns to close; integer >= 1, coprime with points, < points for inside
        mode: inside             # inside (default) | outside
        pen: {from: 1.2, to: 0.4, count: 9}   # number | list of numbers | from/to/count sweep; each value >= 0
        rotation: 0              # degrees added to this layer's strands
        rotation_step: 4         # degrees added per strand; needs 2+ pen values
      - points: 12
        step: 5
        pen: [1.0, 0.8]
        depth: 0.5mm             # overrides the node depth for this layer
```

Node keys: `type`, `depth` and `layers` are required; `size`, `rotation`, `tolerance`, `min_length` and `max_cut_length` are optional. Layer keys: `points`, `step` and `pen` are required; `mode`, `rotation`, `rotation_step` and `depth` are optional.

- **Pen forms.** `pen` takes exactly one of: a number, a list of numbers, or a `{from, to, count}` mapping with all three keys. Each pen value draws one strand. A sweep expands to `from + (to − from) · i / (count − 1)` for `i = 0 … count − 1`; it needs `count >= 2` and `from ≠ to`. Repeated pen values in one layer are rejected unless `rotation_step` is set, because the strands would coincide.
- **Points and step.** `points` and `step` must share no common factor; `points: 6, step: 4` is rejected and names the same figure as `points: 3, step: 2`. `mode: inside` needs `step < points`.
- **Strand rotation.** Strand `i` of a layer (0-based within the layer) is rotated by `rotation + layer rotation + i · rotation_step` degrees.
- **Shared scale.** Every strand in the node uses one scale, set so the largest `c + d` over all strands of all layers reaches `size / 2`. `size` is the outer diameter of the whole stack and defaults to 90% of the smaller parent dimension.
- **Depth.** A strand engraves at its layer's `depth` when set, else at the node's `depth`.
- **`pen: 0`.** The circle is sampled over one turn, so it is cut once at any `step`.
- **Point budget.** A strand with a nonzero pen starts from `32 · step · ⌈k + 1⌉` segments: about `32 · points` inside and `32 · (points + 2 · step)` outside. When that reaches the sampler's 20,000-point budget, generation fails before sampling with an error naming `points`, `step` and the layer; inside, this rejects every `points >= 625`. A strand that exceeds the budget while sampling fails with an error naming `points`, `step`, the layer and `tolerance`.
- **`max_cut_length`.** After all strands are emitted and clipped to the parent, their total length is compared with `max_cut_length` (default `50000mm`, about 2 h at 400 mm/min). A longer stack fails with an error giving the engraved length.
- **Clipping.** Each strand is clipped to the parent on its own. Strands that land nothing are dropped; the node emits nothing only when no strand lands.

**Type: lissajous** — `x = A·sin(fx·t + φ)`, `y = B·sin(fy·t)` with integer frequencies. A common factor in the frequencies is reduced away, so `6:4` draws the same figure as `3:2` once.

```yaml
- Curve:
    type: lissajous
    frequency_x: 3
    frequency_y: 2
    depth: 0.3mm
```

```yaml
- Curve:
    type: lissajous
    frequency_x: 3           # integer >= 1
    frequency_y: 2           # integer >= 1
    phase: 90                # degrees added to the x term (default: 90)
    width: 160mm             # 2A (default: size if given, else 90% of the parent's width)
    height: 100mm            # 2B (default: size if given, else 90% of the parent's height)
    depth: 0.3mm
    size: 120mm              # optional; fills whichever of width and height is omitted
```

Equal frequencies draw an ellipse at `phase: 90` and a diagonal line traced twice at `phase: 0` or `180`.

**Type: superformula** — Gielis's polar superformula, `r(φ) = (|cos(mφ/4) / a|^n2 + |sin(mφ/4) / b|^n3)^(-1/n1)`. `m` sets the rotational symmetry; the exponents shape the lobes from rounded (`n ≈ 2`) to pinched stars (small `n1`). `size` is the diameter through the farthest point and defaults to 90% of the smaller parent dimension.

```yaml
- Curve:
    type: superformula
    m: 5
    n1: 2
    n2: 7
    n3: 7
    depth: 0.3mm
```

```yaml
- Curve:
    type: superformula
    m: 6            # integer >= 1: rotational symmetry
    n1: 0.3         # > 0
    n2: 0.3         # > 0
    n3: 0.3         # > 0
    a: 1            # > 0 (default 1)
    b: 1            # > 0 (default 1)
    size: 150mm     # diameter through the farthest point (default: 90% of the smaller parent dimension)
    rotation: 15
    tolerance: 0.05mm
    min_length: 2mm
    depth: 0.3mm
```

`m` must be a whole number; `m: 2.5` is rejected. `a = b` with `n1 = n2 = n3 = 2` draws a circle for every `m`. `m: 4` with all exponents 1 draws a square standing on a corner. An odd `m` with `a ≠ b` or `n2 ≠ n3` repeats only after two revolutions, so it is traced over two revolutions to draw the full m-fold figure; every other combination is traced over one. Extreme exponents such as `n1: 0.01, n2: 100, n3: 100` are evaluated in log space and do not overflow. A large `m` exceeds the sampler's 20,000-point budget, because the curve starts from `32·m` segments per revolution traced: figures traced over two revolutions fail from `m: 313`, all others from `m: 625`. The error names `m` and `tolerance`.

**Type: harmonograph** — a sum of damped sinusoids on each axis, as drawn by a pendulum harmonograph. For `t` from 0 to `cycles`, `x(t)` sums `A·sin(2π·f·t + φ)·e^(-d·t)` over the x pendulums and `y(t)` over the y pendulums. At least one pendulum per axis is required.

```yaml
- Curve:
    type: harmonograph
    cycles: 40
    pendulums:
      - {axis: x, amplitude: 60mm, frequency: 2, phase: 90, damping: 0.02}
      - {axis: y, amplitude: 60mm, frequency: 3, damping: 0.02}
    depth: 0.3mm
```

```yaml
- Curve:
    type: harmonograph
    cycles: 60                 # > 0: trace length in units of t
    pendulums:
      - axis: x                # x | y
        amplitude: 60mm        # > 0
        frequency: 2           # > 0: oscillations per unit t
        phase: 90              # degrees (default 0)
        damping: 0.02          # >= 0: exponential decay per unit t (default 0)
      - {axis: x, amplitude: 25mm, frequency: 3.01, damping: 0.01}
      - {axis: y, amplitude: 60mm, frequency: 3, phase: 45, damping: 0.02}
      - {axis: y, amplitude: 25mm, frequency: 2, damping: 0.015}
    size: 160mm                # optional: scales so the larger side of the bounding box equals size
    depth: 0.3mm
```

Pendulum keys other than `axis`, `amplitude`, `frequency`, `phase` and `damping` are rejected. The figure is centered on the parent's origin and is not re-centered on its bounding box. `size` has no default: amplitudes are drawn in millimeters unless `size` is given.

Zero damping with rational frequency ratios and a whole number of periods closes the figure; any damping leaves it open. Long traces pack their late sweeps tightly near the center; `cycles` and `damping` control where the trace stops. A trace longer than the sampler's 20,000-point budget fails with an error naming `cycles` and `tolerance`; at the default tolerance two undamped 60mm pendulums at frequencies 2 and 3 fit at `cycles: 80` and exceed the budget by `cycles: 120`.

#### Voronoi

Partitions the parent shape into Voronoi cells around seed points. `mode: engrave` engraves the edges shared between cells, each once; the parent's outline and hole boundaries are not engraved. `mode: pocket` pockets each cell, inset so a web of `line_width` stands between neighboring pockets. Seeds come from a seeded random sampler (`seed_count`) or from an explicit list (`points`).

| Parameter | Required | Default | Description |
|-----------|----------|---------|-------------|
| `seed_count` | One of `seed_count`, `points` | — | Number of random seeds, at least 2 |
| `points` | One of `seed_count`, `points` | — | `[x, y]` pairs in mm from the parent's origin; at least 2 distinct points, each inside the parent and outside its holes |
| `seed` | No | 0 | `seed_count` only: RNG seed, a non-negative integer. The same seed always gives the same cells |
| `min_spacing` | No | — | `seed_count` only: accepted seeds keep at least this distance. Must be positive; omit it for plain uniform sampling |
| `margin` | No | 0mm | `seed_count` only: seeds stay this far inside the outline and holes |
| `mode` | No | `engrave` | `engrave` or `pocket` |
| `line_width` | `pocket`: Yes | — | `pocket` only: the web left between neighboring pockets. Each cell is inset by half of it |
| `cell_inset` | No | 0mm | `pocket` only: extra inset per cell, so the web is `line_width + 2·cell_inset` |
| `min_length` | No | 0mm | `engrave` only: drop edge pieces shorter than this |
| `rest_tool` / `rest` | No | — | `pocket` only: rest machining for each cell, as for a pocket feature (see [Rest Pocketing](#rest-pocketing)). A small tool cleans the corners the pocketing tool leaves round |
| `depth` | Yes | — | Engrave or pocket depth |

`Voronoi` is a leaf node; `children` and `feature` are rejected. `seed`, `min_spacing` and `margin` are rejected with `points`, because they would be ignored.

The origin for `points` is the parent's local origin: the center of a `Rect` or `Circle`, and the area centroid of a `Polygon`, `Triangle` or `Ellipse`. Repeated points merge into one cell.

Random seeds, engraved edges:

```yaml
- Voronoi:
    seed_count: 40
    seed: 7
    min_spacing: 12mm
    depth: 0.5mm
```

Pocketed cells:

```yaml
- Voronoi:
    seed_count: 30
    seed: 0
    min_spacing: 15mm
    margin: 8mm
    mode: pocket
    line_width: 4mm
    cell_inset: 1mm
    rest_tool: 3.175mm
    depth: 3mm
```

Explicit seeds:

```yaml
- Voronoi:
    points: [[-40, -30], [35, -20], [0, 45]]
    depth: 0.5mm
```

**Sampling.** Each attempt draws a point uniformly over the bounds of the seed region (the parent inset by `margin`) and keeps it if it lies in the region and at least `min_spacing` from every kept seed. Sampling stops after `50·seed_count` attempts. If fewer than `seed_count` seeds fit, generation fails with an error naming how many were placed; lower `seed_count` or `min_spacing`. A `margin` that leaves no room for seeds, or an explicit point outside the parent, also fails with an error rather than producing an empty panel.

**Cells in concave parents.** A cell clipped to a concave parent can split into several pieces. Pocket mode cuts one pocket per piece. Cells narrower than the web collapse under the inset and are dropped.

#### StringArt

Places `anchors` evenly spaced points along the parent's outline and engraves a straight chord from each anchor to a partner chosen by `rule`. The chords' envelope draws cardioids, star polygons and parabola-like curves.

| Parameter | Required | Default | Description |
|-----------|----------|---------|-------------|
| `anchors` | Yes | — | Number of anchors along the outline, at least 3 |
| `rule` | Yes | — | `multiply`, `skip` or `mirror` |
| `factor` | `multiply`: Yes | — | `multiply` only: an integer, at least 2 |
| `step` | `skip`: Yes | — | `skip` only: an integer, `1 ≤ step < anchors` |
| `phase` | No | 0 | Shift of every anchor along the outline, in degrees of arc length (360 = one full outline) |
| `min_length` | No | 0mm | Drop chord pieces shorter than this |
| `depth` | Yes | — | Engrave depth |

`StringArt` is a leaf node; `children` and `feature` are rejected. `factor` and `step` are rejected under the other rules.

With `n` anchors indexed from 0, the partner of anchor `i` is:

| Rule | Partner | Typical result |
|------|---------|----------------|
| `multiply` | `(i · factor) mod n` | Circle: cardioid (`factor: 2`), nephroid (`factor: 3`) |
| `skip` | `(i + step) mod n` | Star polygons; on a rectangle, parabola envelopes near the corners |
| `mirror` | `n − 1 − i` | Parallel chords across the outline's start |

An anchor that is its own partner draws nothing, and each pair of anchors is engraved once.

Cardioid:

```yaml
- StringArt:
    anchors: 72
    rule: multiply
    factor: 2
    depth: 0.3mm
```

Star pattern:

```yaml
- StringArt:
    anchors: 96
    rule: skip
    step: 37
    phase: 15
    min_length: 2mm
    depth: 0.3mm
```

**Anchors and phase.** Anchor `k` sits at arc length `(k / n + phase / 360) · perimeter` from the start of the parent's outline, which runs counter-clockwise. A `Rect` outline starts at its bottom-left corner; a `Circle` starts at its rightmost point. `phase` is a fraction of the outline's length written in degrees, not a rotation. On a `Circle`, `phase: 90` is a 90° rotation. On a 200 × 100 mm `Rect` (perimeter 600 mm), `phase: 90` moves every anchor 150 mm along the outline. Holes carry no anchors.

**Chords on the outline.** Any part of a chord that lies on the parent's outline or a hole boundary is not engraved. A chord between two anchors on the same straight edge disappears. On a concave parent, a chord that runs along an edge keeps only its interior part, and a chord that passes through an inward corner is split there. Chords that leave the shape or cross a hole are cut at the boundary; `min_length` drops the short stubs.

**`skip` on straight edges.** `step: k` and `step: n − k` draw the same chords. On a straight-edged parent, `skip` keeps every chord only when both `step` and `n − step` are greater than the number of anchors on the longest edge. A 200 × 200 mm `Rect` with 80 anchors has 20 per edge: `step: 23` keeps all 80 chords, `step: 60` keeps 76 and `step: 79` keeps none.

#### Wave

Wavy engraving pattern. `spacing` is the vertical offset between adjacent wave
centerlines before rotation; engraving width comes from the selected tool and
cutting depth. The former `groove` key is rejected with a migration message.

```yaml
- Wave:
    count: 5
    amplitude: 10mm
    spacing: 3mm
    depth: 2mm
```

Exactly one of `count` (cycles across the pattern X span) or `wavelength`
(distance per cycle, mm) is required. `direction` and `phase` are degrees,
defaulting to 0. Both survive formatting and affect geometry. A rotated pattern
is generated across its full parent domain and then clipped to its boundary.

For compatibility with existing engraving output, clipped fragments shorter
than `spacing` are discarded. The same value therefore controls centerline
spacing and this inherited minimum-fragment-length threshold. The threshold
is independent of the actual selected cutter width; changing `spacing` can
also change which short boundary fragments remain.

#### HoleGrid

Grid of holes:

```yaml
- HoleGrid:
    spacing: 50mm
    diameter: 6.35mm
    depth: through
    pattern: rectangular  # rectangular | hexagonal | offset
    inset: 25mm
    align: center        # center | corner
```

#### MeasurementEdge

For both `MeasurementEdge` and `MeasurementGrid`, an explicit spacing overrides the corresponding preset. Metric uses 1 and 10 mm, imperial uses 1.5875 and 25.4 mm, and custom requires both intervals. Each interval must be finite and positive. Major ticks appear independently of the minor spacing. Where both coincide, only the major mark is engraved. Setting `minor_ticks: false` leaves all major marks. Label values use millimeters, including fractional values. With imperial spacing, a label interval of two and a start of zero, successive labeled distances are 0, 50.8, 101.6 mm and so on.

Ruler marks on edges:

```yaml
- MeasurementEdge:
    edges: [top, left]
    unit: metric         # metric | imperial | custom
    minor_spacing: 1mm   # Custom minor tick spacing (overrides unit preset)
    major_spacing: 10mm  # Custom major tick spacing (overrides unit preset)
    minor_length: 3mm
    major_length: 6mm
    depth: 0.3mm
    minor_ticks: true    # Include minor tick marks
    labels: true
    label_height: 4mm
    label_offset: 8mm    # Label offset from edge
    label_interval: 5    # Label every Nth major tick
    label_start: 0       # Starting label value
```

| Parameter | Required | Default | Description |
|-----------|----------|---------|-------------|
| edges | yes | - | Edges to mark: top, bottom, left, right |
| unit | no | metric | Preset spacing (metric: 10mm major/1mm minor) |
| major_spacing | no | - | Custom major tick spacing |
| minor_spacing | no | - | Custom minor tick spacing |
| minor_length | no | 3mm | Minor tick mark length |
| major_length | no | 6mm | Major tick mark length |
| depth | no | 0.3mm | Engrave depth |
| minor_ticks | no | true | Include minor tick marks |
| labels | no | false | Include numeric labels |
| label_height | no | 3mm | Label text height |
| label_offset | no | - | Label offset from edge |
| label_interval | no | 1 | Label every Nth major tick |
| label_start | no | 0 | Starting label value |

#### MeasurementGrid

Full measurement grid with tick marks on all edges and optional labels:

```yaml
- MeasurementGrid:
    unit: metric         # metric | imperial | custom
    depth: 0.5mm
    minor_ticks: true
    labels: true
    label_height: 3mm
    label_interval: 1
```

| Parameter | Required | Default | Description |
|-----------|----------|---------|-------------|
| unit | no | metric | Preset spacing (metric: 10mm major/1mm minor) |
| major_spacing | no | - | Custom major tick spacing |
| minor_spacing | no | - | Custom minor tick spacing |
| minor_length | no | 3mm | Minor tick mark length |
| major_length | no | 6mm | Major tick mark length |
| depth | no | 0.5mm | Engrave depth |
| minor_ticks | no | true | Include minor tick marks |
| labels | no | false | Include numeric labels |
| label_height | no | 3mm | Label text height |
| label_offset | no | - | Label offset from edge |
| label_interval | no | 1 | Label every Nth major tick |
| label_start | no | 0 | Starting label value |

#### GridLines

Interior grid lines spanning edge-to-edge (graph paper / cutting mat style):

```yaml
- GridLines:
    unit: metric         # metric | imperial | custom
    depth: 0.3mm
    minor_lines: true    # include minor grid lines
```

Parameters:
- `unit`: Preset spacing (metric: 10mm major/1mm minor, imperial: 1"/1/16")
- `spacing`: Custom major line spacing (alternative to unit)
- `minor_spacing`: Custom minor line spacing
- `depth`: Engrave depth
- `minor_lines`: Include minor grid lines between major lines

For labeled grids, combine with MeasurementEdge:

```yaml
- GridLines:
    unit: metric
    depth: 0.3mm
- MeasurementEdge:
    edges: [bottom, left]
    unit: metric
    labels: true
    depth: 0.3mm
```

#### EngraveText

Text engraving:

```yaml
- EngraveText:
    text: "FRONT"
    height: 4mm         # Default: 4mm
    depth: 0.3mm        # Default: 0.3mm
    font: rowmans       # Must be a bundled HersheyFonts name (see below)
    alignment: center   # left | center | right
    orientation: horizontal
```

Valid `font` values (bundled HersheyFonts set): `astrology`, `cursive`, `cyrilc_1`, `cyrillic`, `futural`, `futuram`, `gothgbt`, `gothgrt`, `gothiceng`, `gothicger`, `gothicita`, `gothitt`, `greek`, `greekc`, `greeks`, `japanese`, `markers`, `mathlow`, `mathupp`, `meteorology`, `music`, `rowmand`, `rowmans`, `rowmant`, `scriptc`, `scripts`, `symbolic`, `timesg`, `timesi`, `timesib`, `timesr`, `timesrb`. Unknown names raise `PMLParseError` at parse time.

#### SvgStamp

Mill vector artwork from SVG files or inline path data:

```yaml
- SvgStamp:
    path: "logo.svg"          # SVG file path (relative to PML file) or inline SVG path data
    depth: 0.3mm              # Required. Machining depth, or "through"
    feature: engrave           # engrave | pocket | profile (default: engrave)
    scale: fit                 # fit | fill | none (default: fit)
    svg_unit: 1.0             # SVG-unit-to-mm factor, only used when scale: none (default: 1.0)
    center: true              # Center artwork within domain (default: true)
    invert_y: true            # Flip Y axis for SVG y-down → CNC y-up (default: true)
```

Inline path data example:

```yaml
- SvgStamp:
    path: "M 0 0 L 100 0 L 100 60 L 0 60 Z"
    depth: through
    feature: profile
    scale: fit
```

SvgStamp is a leaf node. Wrap an engraving or pocket stamp in [`Repeat`](#repeat) to place several transformed copies inside its parent.

SVG files must contain `<path>` elements. Non-path elements (`<rect>`, `<circle>`, etc.) require "Object to Path" conversion in the design tool.

#### Heightfield

Relief carving from a 16-bit grayscale PNG. Each `tools` entry with `role: rough` produces a rough pass with that tool; an entry with `role: finish` adds a single-depth finish pass (recipes 83 and 85).

```yaml
- Rect:
    id: relief_panel
    at: { x: 150mm, y: 150mm, width: 200mm, height: 200mm }
    children:
      - Heightfield:
          image: input/relief_dome.png          # Required. PNG path relative to PML file.
          size:                                  # Required. XY extent of the field.
            width: 128mm
            height: 128mm
          depth: 5mm                             # Required. Maximum carve depth.
          white_is_high: true                    # Default true; false inverts polarity.
          tools:
            - tool: "1/4 upcut spiral"
              role: rough
              stepover: 60%
              stepdown: 2mm
            - tool: "1/8 ball nose 2F"
              role: finish
              stepover: 12%
              angle: 0
```

`tools` entries:

| Key | Required | Default | Description |
|-----|----------|---------|-------------|
| `tool` | Yes | — | Endmill name; must exactly match a `name` in the machine's tool database. A `finish` entry must name a ball-nose tool (`kind: ball`) or planning fails |
| `role` | No | `rough` | `rough` or `finish` |
| `stepover` | Finish only | 60% (rough) | Percentage of tool diameter |
| `stepdown` | No | tool's `depth_per_pass`, else the larger of 0.5mm and 25% of diameter | Depth per pass; rough entries only |
| `angle` | No | 0 | Raster angle in degrees, taken modulo 180; finish entries only |

`Heightfield` is placed at the parent shape's CENTER (PM-12). It has no `at:` key — wrap in `Frame` or `AtPosition` for offset placement.

Image requirements (strict):

- Extension `.png`
- PNG IHDR bit-depth == 16
- PNG IHDR color-type == 0 (single-channel grayscale)
- Square pixels: `size.width / image_W_px` must equal `size.height / image_H_px` within ε=1e-4
- File must exist

See `docs/contracts/heightfield.md` for full ingest requirements, error messages, and external-pipeline expectations.

### Assembly Generators

#### Assembly

Multi-panel assembly with interface-first architecture. Each assembly type (box, carcass, cubby) generates panels and joinery from its supported configuration fields.

Keys are checked per assembly type. Carcass shelf/toe-kick options on a box,
cubby-only grid/back-support options on a carcass, and box/carcass cap options
on a cubby raise. The PML `interfaces` mapping is not implemented and is rejected;
use the supported joinery fields below. Assembly `children` and
`show_dimensions` are also rejected because resolution does not use them.
Blueprint dimensions are configured with `Sheet.show_dimensions`.

Named `width`, `depth` and `height` may use a `dimensions` fallback list in that
order (one to three entries). A named value overrides its corresponding entry,
including zero. Other entries still provide missing named values. Empty,
oversized or malformed lists and invalid entries raise.

When supplied together, `back_thickness` and `back.thickness` must agree. A
nonzero `back.inset` must agree with `back_inset`; zero is the neutral joinery
inset and may accompany a nonzero assembly setback. Equivalent forms round-trip
through the formatter; contradictory dimensions raise before resolution.

**Core Concept:** Assemblies are built from panels joined at interfaces. Each interface selects one joinery strategy. Edge-based joinery (butt, finger, step, rabbet) modifies panel edges. Face-based joinery (half-lap, captured, dado) modifies panel faces.

##### Box Assembly

A closed box with four sides and optional top/bottom panels:

```yaml
# Simple finger-jointed box (default)
- Assembly:
    type: box
    width: 200mm
    depth: 150mm
    height: 100mm
    thickness: 6mm
    joinery: finger           # Default for side-to-side interfaces
    finger_width: 12mm
    bottom: captured          # Default: captured in dado
    top: none                 # No top panel
```

```yaml
# Box with finger-jointed bottom
- Assembly:
    type: box
    width: 200mm
    depth: 150mm
    height: 100mm
    thickness: 6mm
    joinery: finger
    finger_width: 12mm
    bottom: finger            # Bottom uses finger joints too
    show_labels: true
```

##### Carcass Assembly

Open-sided cabinet with optional back, shelves, and partitions:

```yaml
# Simple carcass with butt joints
- Assembly:
    type: carcass
    width: 600mm
    depth: 560mm
    height: 720mm
    thickness: 18mm
    joinery: butt
    cap_style: between_sides  # Cap sits between side panels
    top: butt
    bottom: butt
```

```yaml
# Frameless cabinet with back and shelves
- Assembly:
    type: carcass
    width: 600mm
    depth: 560mm
    height: 720mm
    thickness: 18mm
    cap_style: between_sides
    back_thickness: 6mm       # Captured back panel
    back_inset: 18mm          # Setback from rear
    fixed_shelves: 2
    shelf_joinery: captured   # Shelves in dados
    show_labels: true
```

Carcass vertical partitions are not implemented. Nonzero
`vertical_partitions` still raises; use a cubby for a supported grid of dividers.

##### Cubby Assembly

Grid of cubbies with perimeter and internal joinery:

```yaml
# 3x2 cubby grid
- Assembly:
    type: cubby
    width: 900mm
    depth: 300mm
    height: 600mm
    thickness: 18mm
    grid: [3, 2]              # cols, rows
    perimeter_joinery: finger
    internal_joinery: half_lap
    finger_width: 15mm
```

```yaml
# Cubby with captured back
- Assembly:
    type: cubby
    width: 900mm
    depth: 300mm
    height: 600mm
    thickness: 18mm
    grid: [4, 3]
    perimeter_joinery: finger
    internal_joinery: half_lap
    back_thickness: 6mm
    back_inset: 18mm
    show_labels: true
```

##### Joinery Types

| Joinery | Removal | Valid Interfaces | Description |
|---------|---------|------------------|-------------|
| `butt` | None | All | Simple butt joint, no modification |
| `finger` | Edge | side_to_side, top, bottom | Alternating finger pattern |
| `step` | Edge | side_to_side, top, bottom | Half-lap step on each panel |
| `rabbet` | Edge | side_to_side, top, bottom | Shoulder cut on receiving panel |
| `captured` | Face | top, bottom | Dados in side panels for cap |
| `dado` | Face | top, bottom, internal | Groove in receiving panel |
| `half_lap` | Face | internal | Cross-lap at intersection (t/2 each) |

##### Parameters

**Common Parameters:**

| Parameter | Required | Default | Description |
|-----------|----------|---------|-------------|
| type | yes | - | Assembly type: box, carcass, cubby |
| width | yes | - | Outer width (X dimension) |
| depth | yes | - | Outer depth (Y dimension) |
| height | yes | - | Outer height (Z dimension) |
| thickness | yes | - | Material thickness |
| joinery | no | finger | Default joinery for side interfaces |
| finger_width | no | 12mm | Target finger width |
| finger_count | no | - | Explicit finger count (alternative to width) |
| clearance | no | 0.12mm | Joint fit clearance |
| layout_gap | no | 10mm | Total nominal panel separation, or `auto` for cutter-aware packing |
| show_labels | no | false | Display panel name labels |
| show_edge_colors | no | false | Display edge color visualization |

**Box Parameters:**

| Parameter | Required | Default | Description |
|-----------|----------|---------|-------------|
| top | no | none | Top joinery: none, finger, captured, dado |
| bottom | no | captured | Bottom joinery: none, finger, captured, dado |

**Carcass Parameters:**

| Parameter | Required | Default | Description |
|-----------|----------|---------|-------------|
| cap_style | no | between_sides | Cap placement: between_sides, over_sides |
| top | no | none | Top panel joinery |
| bottom | no | captured | Bottom panel joinery |
| back | no | none | Back panel joinery strategy |
| back_thickness | no | - | Back panel thickness (enables captured back) |
| back_inset | no | 0mm | Clear gap from rear outside edge to the back panel's rear face |
| fixed_shelves | no | 0 | Number of fixed shelves |
| shelf_joinery | no | captured | Shelf-to-side joinery |
| shelf_dado_depth | no | t/2 | Shelf dado depth |
| shelf_back_support | no | false | Add back panel support for shelves |
| vertical_partitions | no | 0 | Reserved for vertical dividers; nonzero values are currently rejected because carcass partition interfaces are not implemented |
| toe_kick_height | no | - | Height of toe kick cutout |
| toe_kick_depth | no | - | Depth (setback) of toe kick from front |
| toe_kick_style | no | open | Toe kick style: open, between_sides, over_sides |
| toe_kick_cover | no | false | Add a cover panel for toe kick |

A bookcase can be expressed as a carcass with `fixed_shelves`; `bookcase` is not
a separate assembly type. The bookcase recipe demonstrates full-width shelves
without vertical partitions. Use cubby for a grid of crossing dividers and
shelves. Carcass `vertical_partitions` remains unsupported.

Captured caps and shelves include their actual groove engagement in the blank
span. Shelf levels divide the space between the actual cap faces into equal
clear openings after allowing for shelf thickness. Captured cap receiving `a`
requires `cap_style: between_sides`; receiving `b` requires `over_sides`.
`shelf_dado_depth` and `partition_dado_depth` supply the groove-depth defaults;
an explicit `dado_depth` in the corresponding joinery object takes precedence.

Carcass backs use their actual `back_thickness`. Width and height include groove
engagement from the side/cap inside faces; the rear setback changes depth
placement only. The supported back joints are Butt and Captured receiving `a`.
A 560mm depth, 18mm back and 12mm setback put the back at depth 530–548mm.
Shelves end at 530mm, or extend by the specified back-support groove depth.
Support groove height is measured from the back's bottom, including a raised
toe-kick floor.

With a toe kick, the bottom's lower face stays at `toe_kick_height`; its front
starts at `toe_kick_depth`. Its side grooves cover only that contact length,
preserving the overhang above the cutout. Side blanks are mirrored because both
are machined inside-face up. Shortened toe bottoms support Butt or between-side
Captured joints; incompatible full-length finger/over-side layouts error.

The current sheet thickness must match every assembly panel, including its back.
Mixed-thickness parts require separate matching-stock jobs. Unsupported back
placement, conflicting insets and groove depth/stock mismatches are errors.

Member notches must leave one connected panel. Removing the whole blank or
splitting it into separate pieces errors with the member name; the builder does
not restore the blank or select a fragment. Declare separate members when
separate parts are intended.

**Cubby Parameters:**

| Parameter | Required | Default | Description |
|-----------|----------|---------|-------------|
| grid | yes | - | Grid dimensions: [cols, rows] |
| perimeter_joinery | no | finger | Joinery for outer box |
| internal_joinery | no | half_lap | Joinery for shelf/partition intersections |
| back_thickness | no | - | Back panel thickness (enables captured back) |
| back_inset | no | 0mm | Clear gap from rear outside edge to the back panel’s rear face |
| back | no | - | Back joinery configuration |
| back_joinery | no | - | Alternative back joinery specification when `back` is absent |
| back_rabbet_depth | no | t/2 | Default back groove depth |
| back_internal_support | no | true | Back support grooves for internal members |
| shelf_joinery | no | captured | Shelf-to-side joinery |
| shelf_dado_depth | no | t/2 | Shelf groove depth default |
| partition_joinery | no | captured | Partition-to-cap joinery |
| partition_dado_depth | no | t/2 | Partition groove depth default |

For cubby, a 300mm depth, 18mm back and `back_inset: 12mm` place the back’s
rear face at 288mm and front face at 270mm from the front. The back’s width
and height include groove engagement independently of this setback. Internal
members reach its front face plus their support-groove engagement. Grooves must
fit the receiving stock: an 18mm divider’s default 9mm support groove cannot
be cut into a 6mm back. Use a suitable back thickness or explicitly disable
`back_internal_support`; depths are never silently reduced.

##### Multi-Sheet Partitioning

When an assembly's panels exceed the sheet's working area, the system automatically partitions panels across multiple sheets. No PML syntax change is needed — partitioning is triggered by panel dimensions vs sheet size.

Each sheet produces its own G-code and SVG output with `_sheet_N` suffixed filenames plus a `manifest.json` listing all sheets. Panel labels (`show_labels: true`) are essential for identifying which panel belongs where across sheets.

```yaml
# This box's panels won't fit on a 500×500mm sheet — automatic 3-sheet output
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
    finger_width: 12mm
    bottom: captured
    top: none
    show_labels: true
```

**Constraints:**
- Assembly panels are never rotated (joinery is edge-specific)
- Mixed content (shapes + overflowing assembly) is an error — move the assembly to its own PML file
- Beam assemblies do not support multi-sheet partitioning
- Panels too large for a single sheet produce a hard error

### Utility Nodes

#### AtPosition

Explicit positioning within parent:

```yaml
- AtPosition:
    x: 100mm
    y: 50mm
    width: 200mm    # Optional
    height: 150mm   # Optional
    child:
      Pocket: {depth: 6mm}
```

#### Repeat

Repeat one `Curve` or `SvgStamp` child with a step that scales, rotates, then translates it in the parent's local frame.

```yaml
- Circle:
    diameter: 280mm
    children:
      - Repeat:
          count: 24
          rotate: 15
          child:
            Curve:
              type: spirograph
              size: 108mm
              depth: 0.3mm
              layers:
                - {points: 20, step: 7, pen: 0.7}
```

| Key | Meaning |
|-----|---------|
| `count` | Required integer of at least 2, including copy zero. |
| `rotate` | Counterclockwise degrees per step. Default 0. |
| `scale` | Positive scale factor per step. Default 1. |
| `offset` | `[x, y]` translation per step in the parent's local axes. Default `[0mm, 0mm]`. |
| `child` | One curve or one SVG stamp with `feature: engrave` or `feature: pocket` at a depth less than the sheet thickness. |

Copy zero uses the child's geometry. Every subsequent copy applies the same step to the preceding copy. The pivot is the parent's local origin. The child is sized once and its own rotation applies before the step. A transform that returns to the identity before the last copy is emitted is a design error.

Each Curve copy is clipped to its parent. Each SvgStamp copy is kept whole if every stroke or polygon fits. All copies use the closure of the untransformed stamp in sheet coordinates. For a small stamp with room to move, use `scale: none` and set `svg_unit` on the child. Each sampled curve strand or stamp has a 200,000-point budget across its copies, checked before clipping and duplicate detection. A repeated SVG stamp's posted depth must stay above the bottom of the stock after G-code rounding.

Repeated engraving keeps the first copy of each complete trace. The comparison uses work coordinates after sheet margin and Y orientation, rounded to 0.001 mm. Strokes that round to a single point are omitted. Distinct strokes, crossings, and partial overlaps are preserved. In the rosette above, twenty-four transforms produce six distinct engraving paths. For a spirograph, `max_cut_length` measures the retained paths.

#### Subtract

Ring by subtracting inner from outer:

```yaml
- Subtract:
    inner_inset: 50mm
    children:
      - Pocket: {depth: 5mm}
```

#### Shell

Contour-following hollow border on any closed shape. Insets the parent shape by `wall` and removes the interior as a profile (through-cut) or pocket. Children are applied to the resulting ring (wall face).

```yaml
- Polygon:
    points: [[0,0], [200,0], [200,150], [100,200], [0,150]]
    children:
    - Profile: {side: outside, depth: through}
    - Shell:
        wall: 15mm
        interior: profile
```

Pocket interior with wall chamfer:

```yaml
- Circle:
    diameter: 200mm
    children:
    - Shell:
        wall: 20mm
        interior: pocket
        depth: 8mm
        children:
        - Chamfer: {width: 3mm, depth: 2mm}
```

| Key | Type | Required | Default | Description |
|-----|------|----------|---------|-------------|
| `wall` | dimension | yes | — | Wall thickness |
| `interior` | string | yes | — | `"profile"` (through-cut) or `"pocket"` (flat-bottom) |
| `depth` | dimension/string | no | `through` | Depth for interior removal. Required when `interior: pocket` |
| `children` | list | no | — | Operations applied to wall ring (Chamfer, Roundover, Pocket, etc.) |

#### Place

When supplied, `layout` must be a Grid configuration without children. Put
machining content in `Place.children`. Omitting `layout` places children in the
parent region; other layout node types raise instead of being ignored.

Container with optional layout manager for positioning children:

```yaml
- Place:
    layout:
      Grid: {rows: 2, cols: 3, gap: 10mm}
    children:
      - Circle: {diameter: 20mm, feature: {type: hole, depth: through}}
```

#### Edge

Edge treatment specification for profile cross-section callouts:

```yaml
- Edge:
    treatment: chamfer
    distance: 5mm
    rough_allowance: 1mm
    finish_allowance: 0.2mm
```

| Parameter | Required | Default | Description |
|-----------|----------|---------|-------------|
| treatment | yes | - | Treatment type identifier |
| rough_allowance | no | - | Rough pass allowance |
| finish_allowance | no | - | Finish pass allowance |
| radius | no | - | Radius for rounded treatments |
| distance | no | - | Distance parameter |

For `treatment: allowance`, profiles may also specify tabs or onion skin. The rough
contour leaves a continuous bottom web; `profile_finish` cuts the final contour
with the requested holding. Tab height and skin thickness are measured from the
nominal cut depth, independently of cut-through overrun. Tabs remain after finishing;
onion skin is removed by a final `release-*.nc` program. Run release programs after
all other machining programs, including when `gcode_output: per-tool` is selected.
Tabs and onion skin on the same feature remain mutually exclusive.

#### Engrave

Shorthand for an engrave feature:

```yaml
- Engrave:
    depth: 0.5mm
```

Equivalent to `feature: {type: engrave, depth: 0.5mm}` on the parent shape.

#### Keepout

Clamp or fixture geometry that no cutting segment may enter. Zones apply to the front setup; the back setup uses independent fixturing. Bounds are conservatively expanded by tool radius. A cutting violation blocks that setup's G-code; rapid crossings warn with the zone and safe Z because clamp height is not modeled.

```yaml
- Keepout:
    id: clamp_zone
    children:
      - Rect: {at: {x: 100mm, y: 100mm, width: 50mm, height: 50mm}}
```

Both `Keepout` and `Island` require nonempty geometry-only children and may not contain either zone type. Keepout directly under a pocket shape is rejected with guidance to use Island.

#### Island

Material a pocket preserves. Island must be a direct child of a Rect with a pocket feature; unsupported placements raise an error.

Island geometry preserves the actual Rect, Circle, RoundedRect or Polygon
boundary. Multiple shapes are combined, overlaps are preserved once, and shapes
are clipped to the pocket. Circle and RoundedRect exclusions use a conservative polygon boundary
with at most 0.001mm extra stock before NC rounding. Unsupported geometry errors
instead of silently preserving its rectangular bounding box. A nonrectangular
island lowers to ordinary polygon-pocket boundaries and holes; it uses the
existing offset-pocket machining path. Fixture Keepout bounds retain their
separate conservative clearance meaning.

```yaml
- Rect:
    feature: {type: pocket, depth: 6mm}
    children:
      - Island:
          id: boss
          children:
            - Inset:
                distance: 50mm
                children:
                  - Rect: {}
```

Existing pocket layouts that used Keepout for preserved material must rename that node to Island. Fixture zones do not shape or reroute pockets or profiles.

#### WasteCuts

Decompose remaining sheet into usable pieces:

```yaml
- WasteCuts:
    min_width: 200mm    # Default: 200mm
    min_height: 200mm   # Default: 200mm
    margin: 5mm         # Optional safety margin around parts
    tab_count: 4
    tab_height: 3mm
    strategy: largest   # largest | simple
```

#### Beam

Laminated 3D member that expands to multiple panel layers. Beams enable building furniture with structural wooden members (posts, rails, legs) from plywood sheets.

```yaml
- Beam:
    name: post_left
    length: 800mm      # Total beam length (U dimension)
    width: 76mm        # Cross-section height (V dimension)
    thickness: 19mm    # Per-layer sheet thickness
    layers: 3          # Number of laminated layers
    role: POST         # Optional: POST, RAIL, LEG, APRON, STRETCHER, STILE, MUNTIN
```

##### Beam Parameters

| Parameter | Required | Default | Description |
|-----------|----------|---------|-------------|
| name | yes | - | Beam identifier |
| length | yes | - | Total beam length (U dimension) |
| width | yes | - | Cross-section height (V dimension) |
| thickness | yes | - | Per-layer sheet thickness |
| layers | yes | - | Number of layers (int) or explicit LayerSpec list |
| layout_gap | no | 10mm | Total nominal layer/segment separation, or `auto` |
| role | no | - | Beam role: POST, RAIL, LEG, APRON, STRETCHER, STILE, MUNTIN |
| show_labels | no | false | Display panel name labels on each beam segment |

##### Splicing

When beam length exceeds sheet size, layers are automatically spliced with staggered butt joints:

Automatic splicing uses a layer count. Segment lengths fit the current working region after profile clearance, including any end-tenon extensions. Tenons extend only the first or last segment of the selected layer.

```yaml
- Beam:
    name: long_rail
    length: 2000mm     # Exceeds typical sheet size
    width: 100mm
    thickness: 19mm
    layers: 3          # Stagger = sheet_size / layers
```

##### Explicit Layer Specs

For beams with varying layer lengths (e.g., integral tenons):

Explicit layers must each fit the working region; they are not automatically spliced. For a spliced beam with integral tenons, use a layer count and `Tenon` end features.

```yaml
- Beam:
    name: rail_with_tenon
    length: 500mm
    width: 100mm
    thickness: 19mm
    layers:
      - {length: 500mm}               # Outer layer
      - {length: 538mm, offset: 0mm}  # Center extends for tenon
      - {length: 500mm}               # Outer layer
```

##### Beam Features

Features can be added to faces, ends, or edges:

```yaml
- Beam:
    name: post
    length: 800mm
    width: 76mm
    thickness: 19mm
    layers: 3
    face_features:
      - SquareMortise:
          x: 200mm
          y: 38mm
          width: 38mm
          height: 50mm
          depth: 19mm
    edge_features:
      - EdgeDado:
          edge: top
          position: 400mm
          width: 19mm
          depth: 9.5mm
          layers: all      # outer (default for Rabbet) or all
    end_features:
      - Tenon:
          end: right
          extension: 38mm
          width: 100mm
          height: 19mm
          layers: center
```

Feature coordinates are beam-local: `x` runs along the beam length from the left
end, `y` across the beam width from the `bottom` edge. A tenon extension shifts
the layer panel on the sheet but not the beam-local origin, so a feature at
`x: 200mm` lands at the same place on every layer.

##### Face Features

| Feature | Parameters | Description |
|---------|------------|-------------|
| DrillHole | x, y, diameter, depth, face, stage | Drill hole on face |
| SquareMortise | x, y, width, height, depth, face | Rectangular mortise |
| CarvedDesign | — | **Unsupported** — no design-template registry exists |
| GeometricPattern | — | **Unsupported** — no pattern generator exists |

`depth` counts inward from the face named by `face` (`front`, the default, is
layer 0; `back` is the last layer). It selects how far into the lamination stack
the feature reaches: a 19mm-deep feature on 19mm stock cuts through one layer, a
30mm-deep one cuts through the first layer and 11mm into the second. Omitting
`depth` makes the feature through-cut on every layer. A `depth` greater than
`layers × thickness` is an error.

`face` here names an end of the lamination stack, not a CNC setup. It is
unrelated to the panel-level `face` used for two-sided machining.

`stage` (`segment` or `strip`) is accepted on face and edge features and has no
effect on the emitted program. On an unspliced beam each layer is a single segment,
so the segment and the layer strip are the same workpiece and the two stages are one
operation. On a spliced beam the features that would distinguish them are rejected.
The field becomes meaningful when Phase C strip programs exist.

##### End Features

| Feature | Parameters | Description |
|---------|------------|-------------|
| Tenon | end, extension, width, height, layers | Projecting tenon |
| EndCap | — | **Unsupported** — no end-cap profile registry exists |
| EndProfile | — | **Unsupported** — requires a polygon layer outline |

##### Edge Features

| Feature | Parameters | Description |
|---------|------------|-------------|
| Rabbet | edge, width, depth, start, end, layers | Step along the edge, `width` into the face, `depth` into the thickness |
| EdgeDado | edge, position, width, depth, layers | Groove starting at `position`, `width` along the length, `depth` into the face, through the thickness |
| EdgeNotch | edge, position, width, depth, layers | Same geometry as EdgeDado |
| Chamfer | — | **Unsupported** — requires per-edge ranged edge treatment |
| Fillet | — | **Unsupported** — requires per-edge ranged edge treatment |
| EdgeContour | — | **Unsupported** — requires a polygon layer outline |

`Rabbet` defaults to `layers: outer` (first and last layers only) since middle
layer edges are hidden by lamination. `EdgeDado` and `EdgeNotch` default to
`layers: all` because they are structural. `start` defaults to 0 and `end` to the
beam length.

##### Beam Feature Restrictions

Unsupported feature types are rejected at parse time with the reason named.

Beam `thickness` must equal `Sheet.thickness`. Layer panels are cut from the sheet,
so a beam laminated from other stock cannot be machined in the same program, and the
depth arithmetic above would describe a beam that does not exist.

A `Rabbet` deeper than one layer thickness, a feature whose extent leaves the beam,
and a layer cutout wider than the beam are all rejected.

Face features, edge features, and layer cutouts are rejected on a **spliced**
beam — one longer than the sheet, whose layers are cut in staggered segments.
Those features are machined on the glued-up layer strip, which is longer than the
sheet and therefore not part of the sheet program. Tenons continue to work on
spliced beams because they change layer lengths rather than adding removals.

## Features

Features can be specified inline on shapes:

```yaml
- Rect:
    feature:
      type: profile
      side: outside
      depth: through
      tab_count: 4
      tab_height: 3mm
```

Or as generator children:

```yaml
- Rect:
    children:
      - Profile:
          side: outside
          depth: through
```

### Feature Key Sets

Only these feature types and keys are accepted:

| Type | Allowed keys |
|------|--------------|
| `profile` | `type`, `depth`, `face`, `side`, `tab_count`, `tab_height`, `tab_width`, `onion_skin_mm`, `tool`, `feeds` |
| `pocket` | `type`, `depth`, `face`, `corner_cleanup`, `dogbone`, `rest`, `rest_tool`, `tool`, `feeds` |
| `hole` | `type`, `depth`, `face`, `tool`, `feeds` |
| `engrave` | `type`, `depth`, `face`, `tool`, `feeds` |

`face: back` still requires a finite depth and a pocket, hole or engrave feature
(PM-13). `dogbone` mappings accept `style`, `diameter`, `overcut`; `rest`
accepts `tool`, `rough_allowance`, `finish_allowance`; `feeds` accepts `rpm`,
`feed_xy`, `feed_z`, `depth_per_pass`, `stepover_percent`. Empty `feeds: {}`
means no override.

Radial pocket elements and Phyllotaxis hole/pocket elements accept an optional
`tool` containing the exact library cutter name. That binding override applies to
every generated cut and survives source formatting; unknown or infeasible cutters
fail instead of reverting to a preset cutter.

### Feature Types

| Type | Description |
|------|-------------|
| `profile` | Cut around boundary |
| `pocket` | Clear enclosed area |
| `hole` | Drill/bore operation |
| `engrave` | Shallow surface marking |

Rectangle profiles follow a closed, cutter-compensated boundary on the named
`side`. Compatible outside rectangles can share a cut when their facing material
edges are separated by exactly the cutter diameter. For example, two nominal
100mm parts with a 3mm cutter need a 3mm gap; touching 100mm parts cannot both
remain 100mm after cutting. Insufficient spacing between outside rectangles is an
error. Profiles with feeds, allowances, tabs, or onion skin use ordinary profile
operations instead of shared cuts.

### Two-Sided Machining (`face`)

`face` selects which surface of the panel a feature is machined from. Valid on
`pocket`, `hole`, and `engrave` features and on the `Pocket` generator.

```yaml
Sheet:
  width: 440mm
  height: 640mm
  thickness: 19mm
  min_web: 4mm              # optional, default 3mm; 0 disables the web check

children:
- Circle:
    id: hinge_cup
    diameter: 35mm
    feature:
      type: pocket
      depth: 12.5mm
      face: back            # inline form
    at: {x: 42.5mm, y: 120mm}
- Rect:
    children:
    - Pocket:
        depth: 6mm
        face: back          # generator form
```

`face` and `side` are different axes. `face` (`front` | `back`) picks the
surface the tool enters from. `side` (`inside` | `outside` | `on`) picks which
side of a profile boundary the tool offsets to.

**See-through authoring.** All coordinates are authored in the front-face frame
regardless of `face`. A back feature is placed where you see it when looking
through the panel from the front. The compiler mirrors back geometry about the
X axis (`y → working_height − y`) before planning.

**Setup order.** Back programs are named with a `back-` prefix
(`back-pocket-12.70mm.nc`) and machine first, with the back face up. The
operator then flips the sheet about the X axis — the top edge swaps with the
bottom edge, left/right registration is unchanged — and runs the front
programs. Through-profiles exist only in the front setup, so parts stay captive
in the sheet until the final operation.

**Blueprint.** A two-sided job writes a second drawing, `{job}.back.svg`, in
setup-1 machine space with a `BACK FACE — SETUP 1` banner.

**Restrictions.**

| Rule | Reason |
|------|--------|
| `face: back` rejected with `depth: through` | Through cuts belong to the front setup |
| Back `hole` requires an explicit `depth` | `depth` defaults to `through`, which the rule above rejects |
| `face` rejected on `profile`, `surface`, `bevel`, `chamfer`, `roundover`, `heightfield` | Not supported in this version |
| Gradient and heightfield depth profiles rejected on the back | Direction and image semantics under mirroring are unresolved |
| `min_web` must be >= 0 | Negative web is meaningless |

**Cross-face web.** Where a front and a back area feature overlap in XY, their
combined depth may not exceed `thickness − min_web`. With 19mm stock and the
4mm `min_web` above, a 12.5mm hinge cup may sit under a front pocket no deeper
than 2.5mm. Profiles are excluded — their bounds cover the whole part and would
flag every real job. Setting `min_web: 0` disables the check.

### Rest Pocketing

Two-stage pocket machining: a large tool clears bulk material (rough pass), then a smaller tool clears remaining unmachined corners and profiles the perimeter (rest pass). Produces better surface finish and faster cycle times for deep or wide pockets.

Simple form (default allowances: rough 0.5mm, finish 0mm):

```yaml
- Rect:
    feature:
      type: pocket
      depth: 12mm
      rest_tool: 6mm
    at:
      x: 100mm
      y: 100mm
      width: 200mm
      height: 150mm
```

Explicit form:

```yaml
- Rect:
    feature:
      type: pocket
      depth: 12mm
      rest:
        tool: 6mm
        rough_allowance: 0.5mm
        finish_allowance: 0.0mm
    at:
      x: 100mm
      y: 100mm
      width: 200mm
      height: 150mm
```

| Parameter | Required | Default | Description |
|-----------|----------|---------|-------------|
| `tool` / `rest_tool` | yes | — | Finish tool diameter |
| `rough_allowance` | no | `0.5mm` | Stock left by rough pass on all walls |
| `finish_allowance` | no | `0mm` | Final surface allowance after rest pass |

Supported on `Rect` and `Polygon` pockets, and on `Voronoi` pocket cells. A plain `Rect` is roughed with a raster, then the small tool cleans its four corners and profiles its perimeter. A `Polygon` (holes allowed) or a `Rect` with islands follows its real outline: the large tool cuts offset loops that leave `rough_allowance` on every wall, then the small tool cuts contour loops from the wall inward until every corner it can reach is clear. When no tool larger than the rest tool fits a `Polygon` pocket, the pocket is cut in one pass with the largest tool that fits and has no rest pass; its corners already come out at least as sharp as the rest tool would leave them. The rest tool diameter must match a flat tool in the library.

Cannot specify both `rest` and `rest_tool`. Mutually exclusive with `edge_treatment: {type: allowance}` — rest pocketing subsumes the allowance pattern by adding a tool change between passes.

The rough pass uses the standard `pocket` operation name. Only the rest pass introduces `pocket_rest`. Operator workflow: run `pocket-*.nc`, tool change, run `pocket_rest-*.nc`.

### Corner Cleanup

Pocket features can specify a secondary tool pass at each corner for better corner access:

```yaml
- Rect:
    feature:
      type: pocket
      depth: 6mm
      corner_cleanup: 3.175mm
```

The `corner_cleanup` value is the diameter of the cleanup tool. A circular bore pocket is cut at each rectangular corner using this smaller tool.

### Dogbone Fillets

A supplied `dogbone` must be a YAML boolean (`true` or `false`) or a mapping.
Strings such as `'true'` or `3mm`, numeric scalars, lists and explicit null raise
a parse error. Omit the key to retain the existing default behavior.

Pocket features can specify dogbone fillets to provide clearance at internal corners for mating parts. CNC routers leave tool-radius fillets at internal corners; dogbone bores at each corner allow square parts to fit.

Simple form (default style, auto tool selection):

```yaml
- Rect:
    feature:
      type: pocket
      depth: 9.5mm
      dogbone: true
```

Explicit parameters:

```yaml
- Rect:
    feature:
      type: pocket
      depth: 9.5mm
      dogbone:
        style: t-bone_x       # dogbone | t-bone_x | t-bone_y
        diameter: 3.175mm      # tool diameter (default: smallest flat tool)
        overcut: 0.5mm         # extend past corner (default: 0)
```

| Parameter | Required | Default | Description |
|-----------|----------|---------|-------------|
| `style` | no | `dogbone` | Fillet style: `dogbone` (diagonal), `t-bone_x` (X-axis), `t-bone_y` (Y-axis) |
| `diameter` | no | smallest flat tool | Tool diameter for the bore |
| `overcut` | no | `0` | Extra material removal beyond tool radius |

Only supported on rectangular pockets (including assembly dados).

#### Assembly Joinery Dogbone

All joinery strategies that produce internal corners (`Captured`, `Finger`, `HalfLap`) emit dogbone bores automatically using the default diagonal style. No PML configuration is needed for default behavior.

Three-way semantics on interface configs:

| PML | Meaning |
|-----|---------|
| *(absent)* | Use strategy default (dogbone on) |
| `dogbone: true` | Use strategy default (dogbone on) |
| `dogbone: false` | Explicitly suppress dogbone on this interface |
| `dogbone: { style: t-bone_x }` | Override style |

```yaml
- Assembly:
    type: carcass
    width: 400mm
    depth: 350mm
    height: 500mm
    thickness: 18mm
    shelf_joinery:
      joinery: captured
      dogbone:
        style: t-bone_x
    bottom:
      joinery: captured
      dogbone: false
```

The `dogbone` parameter on an interface config accepts `true` for the strategy default, `false` to suppress, or a mapping with `style`, `diameter`, and `overcut` to override.

### Feed Overrides

Features can optionally override resolved feeds/speeds. This lets operators slow down a specific cut without changing the selected cutting preset.

```yaml
- Rect:
    feature:
      type: pocket
      depth: 6mm
      feeds:
        rpm: 14000
        feed_xy: 600
        feed_z: 200
```

Or on generator children:

```yaml
- Rect:
    children:
      - Profile:
          side: outside
          depth: through
          feeds:
            rpm: 14000
```

All fields in the `feeds:` block are optional — only specified fields override the material-resolved defaults:

| Field | Description |
|-------|-------------|
| `rpm` | Spindle speed override |
| `feed_xy` | XY feed rate override (mm/min) |
| `feed_z` | Plunge feed rate override (mm/min) |
| `depth_per_pass` | Depth per pass override (mm) |
| `stepover_percent` | Stepover percentage override |

## Components

Reusable components with parameters:

```yaml
components:
  door_panel:
    params:
      stile_width: 57mm
      panel_depth: 6mm
    body:
      Rect:
        children:
          - Profile: {side: outside, depth: through}
          - Frame:
              width: ${stile_width}  # Parameter reference
              children:
                - Pocket: {depth: '${panel_depth}'}

children:
  - UseComponent:
      name: door_panel
      args:
        stile_width: 65mm
        panel_depth: 8mm
```

Each use binds its `args` over the definition's `params` before parsing the body.
The example therefore produces a 65mm frame with an 8mm-deep pocket; another use
without arguments keeps the 57mm/6mm defaults. Definitions and other uses remain
unchanged. Bodies may be a node or a list of nodes.

Components are transparent when a parent interprets its children. For example,
an Edge allowance under a shape or a Cell with an inset under Grid keeps the
same meaning when supplied by a component, including nested uses and list bodies.

References replace values, not YAML keys. A value consisting only of `${name}`
keeps the supplied scalar type: `3` stays a number for a count, `false` stays a
boolean, and `6mm` is parsed as a dimension. References inside text, such as
`label: door_${style}`, interpolate text. Quote references used inside YAML flow
maps, for example `Pocket: {depth: '${panel_depth}'}`.

Nested components have their own defaults. Forward an outer value explicitly
with `args: {panel_depth: '${panel_depth}'}`. Unknown arguments or references,
recursive component use and invalid bound values are errors. Parameter values
must be concrete strings, numbers or booleans; arithmetic and references between
default values are unsupported. Formatting preserves references and per-use
overrides, so subsequent edits can still adjust the reusable design.

The [multi-panel door recipe](../../recipes/doors/multi_panel_doors/README.md)
demonstrates a default 3mm tab height and a 4mm override on its second door,
including a comparison measured from the emitted G-code.

## Cutter-aware packing and common cuts

`Assembly.layout_gap` and `Beam.layout_gap` accept `auto` or a finite,
nonnegative dimension. Omitting the property retains the 10mm default. A numeric
value is the complete nominal edge-to-edge separation; it is never added to the
cutter diameter or silently enlarged. For example, a 3.175mm cutter and a 10mm
numeric gap leave a 6.825mm waste web between separate profile kerfs.

`layout_gap: auto` requires machining orchestration to select the actual profile
cutter before resolution. Geometry-only resolution must receive a
`MachiningClearance`; it cannot invent a cutter from an authored `kerf`. Automatic
spacing uses `SheetSpec.gap_mm = kerf_mm + gap_margin_mm`, starting with the actual
diameter. Normal machining preflight checks the planned cutter sweeps against
neighboring retained parts, their holding stock, working-area margins and fixture
keepouts. It can repack up to four times with measured conservative extra
clearance; `metrics.json` records every attempt and the resolved gaps. A failed
preflight produces no machining program. Numeric gaps fail with an actionable
error when incompatible. Perimeter clearance reserves the full cutter sweep.
Nominal panels, joinery, grain and rotation policy are unchanged.

Compatible outside Rect and Polygon profiles can share coincident straight,
opposite-facing compensated segments, including partial seams and angled edges.
The same contour constructor is used for ordinary and shared profiles. Shared
seams run before the union's closed outlines, including its holes; rejected short
seams retain their original cuts. Matching depth, cutter and starting surface are
required. Per-feature feeds, allowance, ramp settings or nonzero starting depth
exclude that profile. Any tab or onion-skin holding in a job disables sharing.
Holding profiles require two cutter diameters of separation so neighboring kerfs
cannot remove their retention bridges. Explicit layouts must retain that space.

Common slots have two opposing retained walls: one traverse cannot climb-finish
both. Sharing follows the ordinary profile operation's direction and ramp policy,
without promising two-wall climb finishing. Explicit allowance/finishing or
per-feature direction-related feed/ramp requirements keep ordinary operations.
Unsupported Profile/profile-feature keys, including explicit cutting-direction
requests, error at parsing rather than silently accepting a two-wall finishing
promise. Curved intersections, polygon interlocking and new rotations are outside this
optimization. Coincidence uses only 1e-9mm numerical precision; enabling
`merge_epsilon_mm` never authorizes moving separated centerlines together.

Resolved items and removal intents carry a semantic `part_id`, independently of
machining geometry. Assembly, beam, shape children and nesting expansion preserve
this ownership. Generated PML can retain it explicitly on `AtPosition.part_id`;
all machining children of that placement belong to the named part. This permits
separate pocket/profile items without guessing ownership from adjacency.

## Job machining and named operation tools

```yaml
machining:
  tools:
    pocket: "1/4 upcut spiral"
  feeds:
    feed_z: 500
Sheet: {width: 300mm, height: 300mm, thickness: 19mm, material: mdf}
children:
- Rect:
    at: {x: 150mm, y: 150mm, width: 100mm, height: 100mm}
    children:
    - Pocket:
        depth: 3mm
        tool: "1/8 downcut plunge"
        feeds: {feed_xy: 900}
```

`machining` admits only `tools` and `feeds`. `tools` maps role names (`profile`,
`pocket`, `hole`, `engrave`, `vcarve`, `surface`, `roundover`, `specialty`) to exact
nonempty library names. It contains no machine identity. Select the machine once
with `--machine`; omitted machine uses `machines/defaults.yml`.

Named `tool` and existing `feeds` are supported on primitive feature mappings,
Profile/Pocket/Chamfer/Roundover/RaisedPanel operations and the top-level
Surface block. Heightfield retains its existing exact named tool assignments.
Resolution is operation tool > job role > preset material role > error. Explicit
tools are binding, including kind, reach, V angle and geometric feasibility.
Only preset defaults may try the preset's ordered approved alternatives.

Parameters resolve for the actual preset/material/operation/cutter, followed by
job `machining.feeds`, then operation `feeds`. The fields remain `rpm`, `feed_xy`,
`feed_z`, `depth_per_pass`, `stepover_percent`; finite positive numbers are
required, with stepover <=100%. Missing combinations and known physical-limit
violations error. A different tool/machine never inherits the old tool's settings.

All profiles on a sheet use one cutter selected before packing. Conflicting
operation profile tools fail before packing. CLI `--kerf` is an exact profile
constraint; no nearest-diameter guess is allowed. Builds resolve from authored
source/current configuration in memory; they do not emit reusable layouts.

Surface `stepover` overrides the preset percentage when present; omission uses
the selected cutter settings. Surface `depth-per-pass` defines the operation
stepdown, with an explicit `feeds.depth_per_pass` taking precedence and splitting
that removal into smaller passes when required.
