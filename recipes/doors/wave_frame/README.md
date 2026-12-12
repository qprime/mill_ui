# Wave frame

![Blueprint](output/wave_frame.svg)

**Demonstrates:** Four bands of engraved waves around a recessed Shaker panel.

## What gets cut

The 300 × 420 mm door has a 50 mm frame and a center pocket 6 mm deep. Four explicitly positioned rectangles bound the waves. The side bands turn the pattern by 90°. The envelope of each band stays clear of the pocket.

## Run

`python -m cli.mill --recipe recipes/doors/wave_frame`

## Outputs

- `engrave-1.00mm.nc`
- `machining_summary.json`
- `metrics.json`
- `pocket-9.53mm.nc`
- `profile-9.53mm.nc`
- `wave_frame.svg`
