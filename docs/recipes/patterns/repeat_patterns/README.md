# Repeat patterns

![Blueprint](output/repeat_patterns.svg)

**Demonstrates:** Repeated rotations, nested curves, and an SVG motif spiral.

## What gets cut

Three engraved discs on a 650 × 330 × 19 mm MDF sheet. The guilloché rosette uses 24 rotations that resolve to six distinct traces. The nested rose uses six progressively smaller curves. The spiral steps a small SVG motif around the parent by rotating, shrinking, and offsetting each copy.

## Run

`python -m cli.mill --recipe docs/recipes/patterns/repeat_patterns`

To plot the same design with a pen, compile the PML with `--plot --pen whiteboard-fine` and a new output directory.

## Outputs

- `engrave-1.00mm.nc`
- `machining_summary.json`
- `metrics.json`
- `profile-9.53mm.nc`
- `repeat_patterns.svg`
