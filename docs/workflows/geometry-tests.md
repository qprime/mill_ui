# Geometry test plan

Use [the coverage workflow](testing.md) when an input to this area changes. The contracts are [domains](../invariants/domains.md), [bounds](../invariants/bounds_geometry.md), [coordinates](../invariants/coordinates.md) and the [Python interface to the C++ CAM engine](../contracts/native-boundary.md). Inputs and results use millimeters, areas use square millimeters and domain rotations use radians.

## Obligations and ownership

The table groups the 95 function definitions in this area by the assertions that protect them. The number in parentheses includes helpers reached through callers. The package initializers and core path constants have no functions. Imports and normal project entry points exercise them.

| Requirement | Observation and test owner |
| --- | --- |
| domain.construction | In [domain tests](../../tests/unit/domains/test_domain.py), check construction, origins, orientation, bounds, normalized boundaries, containment, invalid rings, radius and segment limits. Verify area, centroid and bounds after normalization. |
| domain.algebra | The same file and [properties](../../tests/unit/domains/test_property_domain.py) cover all of domains/domain.py (47) including local frame conversions, Boolean and buffer operations, split variants, gap failures, collection access and serialization. Check geometry against absolute coordinates as well as conservation, monotonicity and round trips. |
| domain.frames | [Transforms](../../tests/unit/domains/test_transforms.py) cover domains/transforms.py (9) through direct forward, inverse, batch, boundary and composition calls, including empty batches and translated rotations. Exercise origin selection through those callers. |
| core.bounds | [Bounds](../../tests/unit/core/test_bounds_utility.py), [geometry](../../tests/unit/core/test_geometry.py) and the domain arc cases cover core/geometry.py (14). Verify independent dimensions, angles, fallbacks, shape extraction, clipping, holes and paths at the receiving coordinates. |
| core.input | Shape dispatch through the bounds checks and [depth modes](../../tests/unit/core/test_depth_spec.py) cover core/constants.py (8). Check depth at the [intent adapter](../../tests/integration/intent/test_depth_transfer.py) separately. |
| core.work | The geometry tests cover rounding, margin, X and reflected Y through WorkCoordinates (5). [Margin integration](../../tests/integration/gcode/test_margin_transform.py) protects the application of these values to actual output. |
| cam.outlines | [Primitive tests](../../tests/unit/cam/test_primitives.py) cover cam/primitives.py (5), shape.py (1), types.py (5) and transforms.py (1) through vectors, translated shapes, winding and closure, mixed radii and computed extents. |
| integration.pocket | [Planner handoff](../../tests/integration/layout_to_native/test_planner.py) observes inputs on the real call and resulting compensated corners independently. Reject a short coordinate pair at the binding. C++ tests and simulated jobs retain separate responsibility for algorithm and output correctness. |

## Decisions

- DM-17 applies even when a zero offset or inset would preserve the shape. Check styles before returning the input. Valid zero operations retain the original domain.
- DM-18 discards polygonal fragments strictly below 1e-10 square millimeters. Test below, at and above the boundary. An isolated point or shared edge cannot become a cuttable region.
- The conversion helper consumes results of operations on valid two-dimensional polygons. Mixed collections retain polygonal areas and discard isolated contacts. Arbitrary recursively nested geometry collections are outside the public input contract. Revisit this exclusion if a new geometry source can supply them.
- Constructor guards that depend on a broken geometry engine or a manually corrupted frozen cache have no supported input. Do not mock those internals to force branch counts. A failure on valid geometry must remain visible.

An offset of 10 on a square spanning 0 to 100 must reach −10 and 110 on both axes. The input must retain its original bounds. A temporary positive X shift of 0.05 leaves area unchanged and must fail this assertion. Run the clean regression command after removing the fault.
