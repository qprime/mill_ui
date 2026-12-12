# Rosette door

![Blueprint](output/rosette_door.svg)

**Demonstrates:** A two-ring floral relief on a pre-sized 300 × 420 mm door blank.

## What gets cut

The 200 × 300 mm heightfield is centered on the front face. The supplied 16-bit grayscale PNG encodes ten inner petals and twenty outer petals. White retains the original surface. Two roughing passes and a ball-nose finish use the same map. The blank already has its final perimeter. This job does not cut it out.

## Run

`python -m cli.mill --recipe recipes/doors/rosette_door`

## Outputs

- `heightfield-finish-3.19mm.nc`
- `heightfield-rough-3.17mm.nc`
- `heightfield-rough-9.53mm.nc`
- `machining_summary.json`
- `metrics.json`
- `rosette_door.svg`
