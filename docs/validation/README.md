# Validation and evidence

| Change | Verification |
| --- | --- |
| PML, resolution, or semantic machining behavior | Exercise the applicable IR and parser tests. Follow the [testing invariants](../invariants/testing.md). |
| CLI, NC, SVG, or reports | Check the normal entry point and inspect the artifacts. Use the [CAM artifact validator](artifacts.md) for metric and invariant comparisons. |
| Recipe sources or their generated output | Run the [recipe gate](recipes.md). The [recipe index](../../recipes/README.md) and [feature guide](../../recipes/feature_guide.md) list the cases. |
| Native algorithms or the Python boundary | Run the [native tests and tooling checks](../cpp-build.md#6-tests) and test the affected Python call or artifact. |
| C++ authoring or review policy | Build from the pinned [policy compiler inputs](../cpp-build.md#c-policy) and run `polc project check --root .`. |

Use the [verification workflow](../workflows/implement.md#verify-a-change) for the commands. For comparisons, record the source revision, inputs, machine and preset, checks run, and any evidence that requires hardware. Keep published evidence with its issue or validation record.

## Recorded evidence

- [AltMill recipe tooling comparison](altmill_recipe_tooling/README.md)
- [Issue #253 cutting presets and source builds](issue_253/README.md)
- [Recipe placement audit](placement_audit.json)
