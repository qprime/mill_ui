# Cross lap

![Blueprint](output/cross_lap.svg)

**Demonstrates:** Two three-layer beams interlock using opposing half-depth notches repeated through every layer.

## What gets cut

All three layers of the lower member have a top notch. The upper member has the corresponding bottom notch. Each beam is 304.8 mm long and 95.25 mm high. At the crossing each notch is 47.625 mm deep and 57.45 mm wide for a nominal 57.15 mm stack.

This is a joint study on nominal 19.05 mm plywood. The recipe specifies both members explicitly. Changing the stock thickness requires reviewing both members. The beam pockets retain cutter radii and have no automatic corner relief. Check corner clearance and actual stock before making a fit sample. Physical fit and load capacity have not been tested.

## Run

`python -m cli.mill --recipe recipes/beams/cross_lap`

## Outputs

- `cross_lap.svg`
- `machining_summary.json`
- `metrics.json`
- `pocket-9.53mm.nc`
- `profile-9.53mm.nc`
