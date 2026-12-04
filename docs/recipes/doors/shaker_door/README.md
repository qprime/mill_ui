# Shaker door

![Blueprint](output/shaker_door.svg)

**Demonstrates:** A one-piece cabinet door: a through outline with tabs, a 50mm frame left at full thickness, and a center panel recessed 6mm.

## What gets cut

A 400 × 600mm door. The outline is cut through with tabs, the 50mm frame stays at full thickness, and the center panel is recessed 6mm.

Sheet 500 × 700 × 19mm mdf.

- `pocket-9.53mm.nc`: pocket, 9.525mm tool, 1 operation(s), to 6mm
- `profile-9.53mm.nc`: profile, 9.525mm tool, 1 operation(s), to 19.2mm

## Run

`python -m cli.mill --recipe docs/recipes/doors/shaker_door`

To mark the full-size outline and recess perimeter with a pen, compile the same PML.

```bash
python -m cli.mill --input docs/recipes/doors/shaker_door/shaker_door.pml.yml \
  --out shaker-plot --plot --pen whiteboard-fine
```

For a flat door, set the pocket depth to `0mm` in a copy of the PML. The plot then shows only the outer edge. Add `--plot-guide generated_pocket_1` to include the inset as a guide.

Add `--plot-hatch` to show the 6 mm recess with diagonal hatch marks. A selected zero-depth guide stays outline-only with hatching enabled.

## Outputs

- `machining_summary.json`
- `metrics.json`
- `pocket-9.53mm.nc`
- `profile-9.53mm.nc`
- `shaker_door.svg`
