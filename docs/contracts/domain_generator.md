# Domain/Generator System

The domain/generator system separates **where** to machine (domains) from **what** to machine (generators). This enables hundreds of SKUs from a small set of composable primitives.

```
Domain Composition → Generators → LayoutAST → RemovalIntent → G-code
```

## Quick Start

```python
from domains import Domain
from generators import profile_generator, flat_pocket_generator, ProfileParams, FlatPocketParams
from layout_ast.layout import LayoutAST, Sheet
from adapters.ast_to_removal import ast_to_removal_intents

# 1. Define regions
outer = Domain.from_rectangle(400, 600, center=(200, 300))
panel = outer.inset(50).domains[0]  # 50mm frame

# 2. Generate machining operations
profile_items = profile_generator(outer, ProfileParams(side="outside", depth="through"))
pocket_items = flat_pocket_generator(panel, FlatPocketParams(depth_mm=6.0))

# 3. Build AST and convert to IR
ast = LayoutAST(
    sheet=Sheet(width_mm=450, height_mm=650, thickness_mm=19.0),
    items=tuple(profile_items + pocket_items),
)
intents = ast_to_removal_intents(ast)
```

## Domain API

### Constructors

| Method | Description |
|--------|-------------|
| `Domain.from_rectangle(width, height, center, rotation_rad)` | Create rectangular domain |
| `Domain.from_polygon(vertices, holes, local_origin, local_rotation_rad)` | Create from explicit vertices |
| `Domain.from_arch(width, height, arch_radius, center, arc_segments)` | Create rectangle with arched top |

### Algebraic Operations

All operations return `MultiDomain` (may contain 0, 1, or many domains).

| Operation | Description | Example |
|-----------|-------------|---------|
| `inset(distance)` | Contract boundary inward | `panel = door.inset(50).domains[0]` |
| `offset(distance)` | Expand boundary outward | `larger = door.offset(10).domains[0]` |
| `subtract(other)` | Remove overlapping region | `frame = outer.subtract(inner).domains[0]` |
| `intersect(other)` | Keep only overlap | `overlap = a.intersect(b).domains[0]` |

### Split Operations

| Operation | Description | Example |
|-----------|-------------|---------|
| `split_horizontal(n, gap_mm)` | Divide into n rows | `rows = panel.split_horizontal(3, gap_mm=20)` |
| `split_vertical(n, gap_mm)` | Divide into n columns | `cols = panel.split_vertical(2, gap_mm=20)` |
| `split_grid(rows, cols, gap_mm)` | Divide into grid | `cells = panel.split_grid(2, 2, gap_mm=20)` |

All split operations accept `local_coords=True` to split along the domain's rotated local axes instead of sheet axes.

### Properties

| Property | Type | Description |
|----------|------|-------------|
| `bounds` | `Bounds2D` | Axis-aligned bounding box |
| `area_mm2` | `float` | Area in square millimeters |
| `centroid` | `Point2D` | Geometric center |
| `outer_boundary` | `Boundary` | Outer edge vertices (CCW) |
| `inner_boundaries` | `tuple[Boundary, ...]` | Hole vertices (CW) |
| `local_origin` | `Point2D` | Origin for local coordinate system |
| `local_rotation_rad` | `float` | Rotation of local X-axis |

### MultiDomain

Operations return `MultiDomain` to handle cases where results split into multiple regions.

```python
result = outer.inset(50)

if result.is_empty:
    raise ValueError("Inset too large")

for domain in result:
    items.extend(generator(domain, params))

# Or access directly
first_domain = result.domains[0]
```

## Generator Catalog

### Area Generators

Fill 2D regions with machining operations.

| Generator | Params Class | Use Case |
|-----------|--------------|----------|
| `flat_pocket_generator` | `FlatPocketParams` | Uniform depth pocket |
| `wave_generator` | `WaveParams` | Sinusoidal wave pattern |
| `grid_generator` | `GridParams` | Crosshatch grid lines |
| `raised_panel_generator` | `RaisedPanelParams` | Traditional raised panel bevel |
| `line_pattern_generator` | `LinePatternParams` | Parallel lines at any angle |
| `concentric_border_generator` | `ConcentricBorderParams` | Nested contour-following grooves |
| `hole_grid_generator` | `HoleGridParams` | Regular pattern of holes (pegboard, ventilation) |

### Loop Generators

Follow domain boundaries.

| Generator | Params Class | Use Case |
|-----------|--------------|----------|
| `profile_generator` | `ProfileParams` | Cut along boundary (through or partial) |
| `bead_generator` | `BeadParams` | Decorative groove along boundary |
| `chamfer_generator` | `ChamferParams` | Angled edge cut |

### SVG Generators

| Generator | Params Class | Use Case |
|-----------|--------------|----------|
| `svg_stamp_generator` | `SVGPathParams` | Engrave SVG paths |

## Parameter Reference

See the parameter classes for supported fields, defaults, and validation. For authored layouts, use the [PML generator syntax](pml_syntax.md#generators).

| Parameters | Source |
| --- | --- |
| `FlatPocketParams`, `GridParams`, `RaisedPanelParams`, `LinePatternParams`, `ConcentricBorderParams`, `HoleGridParams` | [Area parameters](../../src/python/generators/params/area.py) |
| `ProfileParams`, `WaveParams`, `ChamferParams`, `BeadParams` | [Loop parameters](../../src/python/generators/params/loop.py) |
| `SVGPathParams` | [SVG parameters](../../src/python/generators/svg/params.py) |

## Common Patterns

These snippets use `Domain` and the named generators and parameter classes from the [Python API](../../src/python/generators/__init__.py).

### Shaker Door

```python
outer = Domain.from_rectangle(400, 600, center=(200, 300))
panel = outer.inset(50).domains[0]

items = []
items.extend(profile_generator(outer, ProfileParams(side="outside", depth="through")))
items.extend(flat_pocket_generator(panel, FlatPocketParams(depth_mm=6.0)))
```

### Four-Panel Door

```python
outer = Domain.from_rectangle(500, 700, center=(250, 350))
panel_region = outer.inset(65).domains[0]
cells = panel_region.split_grid(2, 2, gap_mm=35)

items = []
items.extend(profile_generator(outer, ProfileParams(side="outside", depth="through")))
for cell in cells:
    items.extend(raised_panel_generator(cell, RaisedPanelParams(
        border_width_mm=20,
        border_depth_mm=8,
        field_depth_mm=2,
    )))
```

### Beaded Frame

```python
outer = Domain.from_rectangle(400, 600, center=(200, 300))
panel = outer.inset(60).domains[0]
frame = outer.subtract(panel).domains[0]

items = []
items.extend(profile_generator(outer, ProfileParams(side="outside", depth="through")))
items.extend(flat_pocket_generator(panel, FlatPocketParams(depth_mm=6.0)))
items.extend(bead_generator(frame, BeadParams(
    width_mm=6.0,
    depth_mm=3.0,
    offset_mm=15.0,
    loop_selection="inner_only",  # Bead around panel opening
)))
```

### Pegboard Panel

```python
from generators import hole_grid_generator, HoleGridParams

panel = Domain.from_rectangle(600, 400, center=(300, 200))
inner = panel.inset(25).domains[0]  # Keep holes away from edges

items = []
items.extend(profile_generator(panel, ProfileParams(side="outside", depth="through")))
items.extend(hole_grid_generator(inner, HoleGridParams(
    spacing_mm=25.0,
    diameter_mm=6.35,  # 1/4" holes
    depth_mm="through",
    pattern="rectangular",
)))
```

### Ventilation Panel with Keepout

```python
panel = Domain.from_rectangle(400, 300, center=(200, 150))
motor_mount = Domain.from_rectangle(80, 80, center=(200, 150))
vent_region = panel.subtract(motor_mount).domains[0]

items = hole_grid_generator(vent_region, HoleGridParams(
    spacing_mm=15.0,
    diameter_mm=8.0,
    depth_mm="through",
    pattern="hexagonal",  # Honeycomb for max airflow
))
```

### Custom Polygon

```python
import math

radius = 100.0
center = (150, 150)
vertices = [
    (center[0] + radius * math.cos(math.radians(60 * i)),
     center[1] + radius * math.sin(math.radians(60 * i)))
    for i in range(6)
]

hexagon = Domain.from_polygon(vertices)
items = profile_generator(hexagon, ProfileParams(side="outside", depth="through"))
```

## Coordinate System

Domains maintain two coordinate systems:

- **Sheet coordinates**: Absolute position on the material sheet
- **Local coordinates**: Relative to the domain's origin and rotation

Most operations work in sheet coordinates. Use `local_coords=True` on split operations when working with rotated domains:

```python
rotated = Domain.from_rectangle(400, 600, center=(200, 300), rotation_rad=math.pi/4)
cells = rotated.split_grid(2, 2, local_coords=True)  # Grid aligns to rotated axes
```

## Error Handling

Generators raise `ValueError` for invalid parameters. Use `allow_empty=True` to return empty lists instead:

```python
# Raises if domain too small
items = wave_generator(tiny_domain, params)

# Returns [] if domain too small
items = wave_generator(tiny_domain, params, allow_empty=True)
```

Check `MultiDomain.is_empty` after operations that might produce no results:

```python
result = domain.inset(huge_distance)
if result.is_empty:
    raise ValueError("Inset distance exceeds domain size")
```

## See Also

- [Feature guide](../../recipes/feature_guide.md) - Every PML capability with the recipes that use it
- [Implementation workflow](../workflows/implement.md) for extending the pipeline
- [Project conventions](../../policy/python/project-conventions.md) for generator interfaces and error handling
