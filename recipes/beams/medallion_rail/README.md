# Medallion rail

![Blueprint](output/medallion_rail.svg)

**Demonstrates:** A laminated rail with a separate engraved face and matching registration holes.

## What gets cut

A two-layer Beam generates the 420 × 90 mm core. A separate rectangular facing carries five spirographs. Each of the three 19 mm layers has two 8 mm holes on the midline, 18 mm from each end. The facing is explicitly dimensioned in PML. Keep the holes and dimensions in sync if resizing.

## Run

`python -m cli.mill --recipe recipes/beams/medallion_rail`

## Outputs

- `bore-6.35mm.nc`
- `engrave-1.00mm.nc`
- `machining_summary.json`
- `medallion_rail.svg`
- `metrics.json`
- `profile-9.53mm.nc`
