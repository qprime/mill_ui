# Soft cathedral and low eyebrow doors

![Blueprint](output/arched_panel_doors.svg)

**Demonstrates:** One PML component sets the arch shape, span and rise independently inside a fixed frame.

## What gets cut

Both doors measure 381 × 609.6 mm on an 840 × 670 × 19 mm MDF sheet.
A 50.8 mm frame leaves a 279.4 × 508 mm opening. Each pocket is 5 mm deep.

| Door | Shape | Span | Curved width | Flat on each side | Rise |
| --- | --- | ---: | ---: | ---: | ---: |
| Left | Soft cathedral | 100% | 279.4 mm | 0 mm | 22.225 mm |
| Right | Low eyebrow | 85% | 237.49 mm | 20.955 mm | 38.1 mm |

The [source](arched_panel_doors.pml.yml) uses the component defaults on the
left and overrides all three parameters on the right. Change just the right
door's `rise` to `22.225mm` to keep its shoulders in the same horizontal
positions and compare the two curves at equal rise.

The pocket pass uses a 9.525 mm straight plunge cutter. A 9.525 mm compression
cutter profiles the doors with four 3 mm high tabs per door.

## Run

```sh
.venv/bin/python -m cli.mill --recipe recipes/doors/arched_panel_doors
```

## Outputs

The [blueprint](output/arched_panel_doors.svg), [pocket program](output/pocket-9.53mm.nc),
[profile program](output/profile-9.53mm.nc), [machining summary](output/machining_summary.json)
and [metrics](output/metrics.json) use the same resolved doors.
