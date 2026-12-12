# Post and rail

![Blueprint](output/post_and_rail.svg)

**Demonstrates:** A mortise cut into the center lamination receives the extended center layer of a rail.

## What gets cut

A 38.1 mm projection on the rail enters a 38.4 mm deep recess in the post. The middle post layer alone has a 95.55 mm wide cutout. The other two laminations cover its cheeks. The 95.25 mm rail leaves 0.30 mm total nominal clearance across the opening.

This is a joint study on nominal 19.05 mm plywood. The recipe specifies both members explicitly. Changing the stock thickness requires reviewing both members. The beam pockets retain cutter radii and have no automatic corner relief. Check corner clearance and actual stock before making a fit sample. Physical fit and load capacity have not been tested.

## Run

`python -m cli.mill --recipe recipes/beams/post_and_rail`

## Outputs

- `machining_summary.json`
- `metrics.json`
- `pocket-9.53mm.nc`
- `post_and_rail.svg`
- `profile-9.53mm.nc`
