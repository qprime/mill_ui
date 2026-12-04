# Nest Job Syntax Specification

Nest job files (`.nest.yml`) define bin-packing jobs for optimizing part placement on stock sheets using YAML format. They compile to multiple `LayoutAST` objects (one per sheet).

## Design Principles

- **Declarative**: Define parts and quantities, let the algorithm optimize placement
- **Standard format**: Valid YAML with [parser validation](#closed-key-sets)
- **Dimension-explicit**: All dimensions use `mm` suffix for clarity
- **Template-aware**: Parts can reference parametric templates (e.g., Shaker doors)

## Quick Example

```yaml
Nest:
  algorithm: maxrects

  Sheet:
    width: 1232mm
    height: 1245mm
    thickness: 19mm

  kerf: 6.35mm
  margin: 10mm

  parts:
    - name: large_door
      width: 457mm
      height: 597mm
      quantity: 20
      template:
        name: shaker
        params:
          stile_w: 57mm
          rail_h: 57mm
          panel_recess: 6mm

    - name: small_door
      width: 305mm
      height: 203mm
      quantity: 15

    - name: tall_door
      width: 457mm
      height: 914mm
      quantity: 2
```

## Closed Key Sets

`parse_nest_yaml` in `src/python/pml/yaml_parser.py` validates nest documents, including
required fields and supported value shapes. The parser is the validation
authority; see [PM-18](../invariants/pml.md#closed-key-sets-pm-18) for the
shared PML, nest and template contract. Tool and preset resolution happens during
compilation.

Every parsed nest mapping accepts only its documented keys (PM-18). Unknown
keys raise `NestParseError`, with the context, unknown keys, allowed keys and
`(PM-18 violation)`. They are never silently ignored. The document root accepts
only `Nest:`; part template mappings accept only `name` and `params`.

A part shape accepts `type`, plus `radius` and `corners` for RoundedRect or
`points` for Polygon. Other shape types accept only `type`; part `width` and
`height` supply their bounding dimensions. Template parameters must be declared
by the template. `outer_w` and `outer_h` are reserved for the packed part's size
and cannot be supplied by callers.

## Document Structure

```yaml
Nest:                           # Required root key
  algorithm: maxrects           # Required: guillotine | maxrects

  Sheet:                        # Required sheet specification
    width: 1200mm
    height: 2400mm
    thickness: 19mm

  kerf: 6.35mm                  # Optional exact profile constraint; omitted uses selected preset
  margin: 10mm                  # Optional, default 10mm

  holding:                      # Optional default holding strategy
    onion_skin: 0.3mm           #   OR tab_count / tab_height / tab_width

  parts:                        # Required list of parts
    - name: part_name
      width: 400mm
      height: 600mm
      quantity: 20
      template: shaker          # Optional template
      holding:                  # Optional per-part override
```

## Algorithms

### guillotine

Guillotine cutting - creates full-width or full-height cuts across the sheet. Produces simpler cut patterns that work well with panel saws.

```yaml
Nest:
  algorithm: guillotine
```

### maxrects

MaxRects algorithm - higher utilization with free rectangle tracking. Best for mixed part sizes.

```yaml
Nest:
  algorithm: maxrects
```

**Typical utilization:**
- `guillotine`: ~62% for uniform parts
- `maxrects`: ~83% for mixed sizes

## Sheet Specification

```yaml
Sheet:
  width: 1220mm      # Stock sheet width
  height: 2440mm     # Stock sheet height
  thickness: 19mm    # Material thickness
```

**Common stock sheet sizes:**
- Full sheet (4' x 8'): `1220mm x 2440mm`
- Half sheet (4' x 4'): `1220mm x 1220mm`
- Quarter sheet (2' x 4'): `610mm x 1220mm`

## Kerf and Margin

```yaml
kerf: 6.35mm    # Exact cutter constraint; omit to use the machine preset
margin: 10mm    # No-cut zone around sheet edges (default: 10mm)
```

Nesting reserves one kerf of outside-profile clearance between nominal part
edges and the working-area boundary, in addition to the sheet margin. It does
not add that clearance to part dimensions. Between parts, spacing remains
`kerf + gap_margin` when using the API's additional gap setting. The requested
kerf must accommodate the cutter used in the subsequent machining run.

## Holding Strategies

Holding strategies keep parts attached to the stock sheet during cutting. Two strategies are available — **onion skin** and **tabs** — and they are mutually exclusive.

A job-level `holding` block sets the default for all non-template parts. Per-part `holding` overrides the job default. Template parts carry their own features and are never affected by holding settings.

### Onion Skin

Leaves a thin layer of material under the part. Snap off after the job.

```yaml
Nest:
  algorithm: guillotine
  holding:
    onion_skin: 0.3mm
  Sheet:
    width: 1220mm
    height: 1220mm
    thickness: 19mm
  parts:
    - name: shelf
      width: 400mm
      height: 200mm
      quantity: 4
```

### Tabs

Discrete bridges hold the part at multiple points. Cut free with a hand tool.

```yaml
Nest:
  algorithm: maxrects
  holding:
    tab_count: 4
    tab_height: 3mm
    tab_width: 10mm
  Sheet:
    width: 1220mm
    height: 1220mm
    thickness: 19mm
  parts:
    - name: shelf
      width: 400mm
      height: 200mm
      quantity: 4
```

| Field | Required | Description |
|-------|----------|-------------|
| `onion_skin` | Yes (onion skin mode) | Thickness of material layer left under part |
| `tab_count` | Yes (tab mode) | Number of tabs around the profile |
| `tab_height` | Yes (tab mode) | Height of each tab |
| `tab_width` | No | Width of each tab (auto-calculated if omitted) |

### Per-Part Override

```yaml
  parts:
    - name: large_panel
      width: 600mm
      height: 400mm
      quantity: 2
      holding:
        tab_count: 6
        tab_height: 3mm
```

## Parts

Each part specifies:

| Field | Required | Description |
|-------|----------|-------------|
| `name` | Yes | Part identifier (alphanumeric, no spaces) |
| `width` | Yes | Part width in millimeters |
| `height` | Yes | Part height in millimeters |
| `quantity` | No | Number of copies (default: 1) |
| `template` | No | Template to apply to part |
| `shape` | No | Shape primitive (mutually exclusive with `template`) |
| `holding` | No | Per-part holding strategy override (see Holding Strategies) |

### Basic Parts

```yaml
parts:
  - name: shelf
    width: 600mm
    height: 300mm
    quantity: 8

  - name: side_panel
    width: 400mm
    height: 800mm
    quantity: 4
```

### Parts with Templates

Templates can be referenced two ways:

**Simple reference (uses template defaults):**
```yaml
parts:
  - name: door
    width: 400mm
    height: 600mm
    quantity: 10
    template: shaker
```

**With parameter overrides:**
```yaml
parts:
  - name: door
    width: 400mm
    height: 600mm
    quantity: 10
    template:
      name: shaker
      params:
        stile_w: 65mm
        rail_h: 65mm
        panel_recess: 8mm
```

### Template Resolution

- Template names are case-insensitive for file lookup (e.g., `shaker` finds `src/python/templates/shaker.pml.yml`)
- Parameters override the template's default values
- Part dimensions (`outer_w`, `outer_h`) are automatically passed to the template

### Built-in Templates

**shaker** - Shaker-style cabinet door with frame and panel:

| Parameter | Default | Description |
|-----------|---------|-------------|
| `stile_w` | 57mm | Stile (vertical frame) width |
| `rail_h` | 57mm | Rail (horizontal frame) height |
| `panel_recess` | 6mm | Panel pocket depth |
| `panel_style` | pocket | Panel generator type |

### Parts with Shape Primitives

The `shape` field specifies a shape primitive instead of the default `Rect`. It is mutually exclusive with `template`.

**Supported shapes:**

| `type` | Additional fields | Notes |
|--------|-------------------|-------|
| `Rect` | *(none)* | Default behavior, equivalent to omitting `shape` |
| `RoundedRect` | `radius` (required), `corners` (optional) | Corners: `tl`, `tr`, `bl`, `br`. Default: all corners |
| `Circle` | *(none)* | `width` must equal `height` (bounding box is square) |
| `Polygon` | `points` (required) | List of `[x, y]` coordinate pairs (min 3) relative to center |
| `Triangle` | *(none)* | Isoceles triangle centered in bounding box |

**RoundedRect with all corners:**
```yaml
parts:
  - name: coaster
    width: 100mm
    height: 100mm
    quantity: 10
    shape:
      type: RoundedRect
      radius: 10mm
```

**RoundedRect with selective corners:**
```yaml
parts:
  - name: edge_strip
    width: 228.6mm
    height: 863.6mm
    quantity: 2
    shape:
      type: RoundedRect
      radius: 12.7mm
      corners: [tl, bl]
```

**Circle:**
```yaml
parts:
  - name: disc
    width: 200mm
    height: 200mm
    quantity: 4
    shape:
      type: Circle
```

**Polygon:**
```yaml
parts:
  - name: gusset
    width: 100mm
    height: 100mm
    quantity: 6
    shape:
      type: Polygon
      points: [[-50, -50], [50, -50], [50, 50]]
```

**Triangle:**
```yaml
parts:
  - name: bracket
    width: 100mm
    height: 80mm
    quantity: 4
    shape:
      type: Triangle
```

## Complete Example

```yaml
Nest:
  algorithm: maxrects

  Sheet:
    width: 1232mm
    height: 1245mm
    thickness: 19mm

  kerf: 6.35mm
  margin: 10mm

  parts:
    - name: large_door
      width: 457mm
      height: 597mm
      quantity: 20
      template:
        name: shaker
        params:
          stile_w: 57mm
          rail_h: 57mm
          panel_recess: 6mm

    - name: small_panel
      width: 305mm
      height: 203mm
      quantity: 15

    - name: tall_door
      width: 457mm
      height: 914mm
      quantity: 2
      template:
        name: shaker
        params:
          stile_w: 57mm
          rail_h: 57mm
          panel_recess: 6mm
```

## Output

Running a `.nest.yml` file produces:
- Multiple `LayoutAST` objects (one per sheet needed)
- Each output sheet contains positioned parts in working-area coordinates; the physical sheet margin is applied at export
- Templates are expanded to full geometry (profiles, pockets, etc.)

**CLI output files:**
- `{prefix}_{N}.pml.yml` - One PML file per sheet
- `manifest.json` - Nesting summary with utilization metrics
- `{prefix}_{N}.blueprint.{theme}.svg` - Optional SVG blueprints

Recipes containing a `.nest.yml` source also support the complete machining
workflow through `python -m cli.mill --recipe <recipe-directory>`. This writes
normal per-sheet blueprints, G-code, machining summaries, metrics and a manifest
to the recipe's `output/`. The nesting source's kerf is used unless `--kerf`
explicitly overrides both packing and machining. The recipe regeneration and
validation commands include nesting recipes and their generated artifacts.

## CLI Usage

```bash
# Run nesting job
python -m cli.nest --project my_project job.nest.yml

# With SVG blueprints (the default)
python -m cli.nest job.nest.yml -o output/ --theme dark
```

## Migration from Legacy Format

Convert legacy nest files to YAML:

```bash
python -m pml.convert_to_yaml job.nest.yml --dry-run  # Preview
python -m pml.convert_to_yaml job.nest.yml            # Convert in place
```

---

**See Also:**
- [PML Syntax Specification](pml_syntax.md) - For single-sheet layouts
- [Feature guide](../../recipes/feature_guide.md#cutting-parts-out) - Nesting recipes

## Cutter and holding clearance

`Nest.gap_margin` is an optional nonnegative dimension, default `0mm`. The total
nominal separation remains `kerf + gap_margin`. For a 6.35mm cutter with tabs or
onion skin, use `kerf: 6.35mm` and `gap_margin: 6.35mm` to reserve disjoint kerfs
and preserve retention stock. Holding is never removed to tighten a nest.

The machining recipe route selects the actual profile cutter before packing,
reserves that diameter at the working-area edges, and retains the cutter contract
in memory. An incompatible numeric gap or exact cutter constraint errors
explicitly. `nest_parts` and `nest_and_generate` remain usable for geometry-only
packing; their optional `machining_clearance` supplies the actual cutter when
known. Manufacturing hands ASTs directly to the pipeline; flattened PML/JSON exports and replay are removed.
Part ownership is retained in memory, including the separate template operations.

## Machining configuration

`Nest.Sheet.material` defaults to `mdf`. `Nest.machining` accepts the same
`tools` role assignments and `feeds` as PML's top-level `machining`. Templates
retain their operation-level exact tool/feeds declarations; conflicting profile
tools are rejected before packing. Omit `Nest.kerf` to derive spacing from the
selected profile cutter. An explicit positive kerf must match that cutter.
`gap_margin` remains additional spacing, including disjoint holding stock.

`python -m cli.nest job.nest.yml --machine altmill_4x4` performs packing and
machining together, emitting final NC, SVG and setup/timing reports through the
shared writer. No per-sheet source, resolved JSON or saved machining context is
emitted. Rerun the original nest source after editing configuration.
