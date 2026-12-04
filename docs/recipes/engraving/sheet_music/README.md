# Sheet music

![First Light engraving blueprint](output/sheet_music.pml.svg)

**Demonstrates:** Plot and engrave one system of sheet music from an exported score SVG.

## What gets cut

*First Light* is an original measure in 4/4 with a sharp and two groups of beamed notes. It has a 210 mm staff and 7.697 mm spacing between staff lines. The coupon uses a 234 × 80.819 mm area on 6 mm MDF.

The linework follows the staff, stems, barlines, and glyph contours at 0.3 mm depth with the 1 mm engraving bit. A second 0.3 mm pass pockets the six filled noteheads and the two beams with the 3.175 mm downcut bit. Both programs use the same G54 origin. The fine-pen job fills the noteheads and beams with 0.4 mm-spaced strokes for a 0.5 mm pen.

The supervised engraving coupon is pending. Use it to check how the staff, filled noteheads, two beams, and sharp read at this size. Record the actual stock, cutter, depth, and tested staff width with the result.

## Run

From the repository root, compile the engraving and fill passes with the recipe command.

```sh
python -m cli.mill --recipe docs/recipes/engraving/sheet_music
```

Compile the fine-pen drawing to a new output directory.

```sh
python -m cli.mill --input docs/recipes/engraving/sheet_music/sheet_music_pen.pml \
  --out sheet-music-pen --plot --pen whiteboard-fine
```

## Prepare another score

Export one single-staff system from Verovio with embedded Bravura glyphs. Bravura is the supported music font for this preparation helper. The included [`first-light.musicxml`](first-light.musicxml) is editable in notation software. The archived [`first-light-source.svg`](first-light-source.svg) is the Verovio export and can be used to reproduce this example.

The preparation script expands the SVG glyph references, applies the layout transforms, and puts the linework and fill shapes on one physical coordinate grid. It writes ready-to-compile PML and SVG files for the rotary passes and the fine-pen version. Use `--staff-width` to choose the physical staff width in millimeters. Smaller sizes should be checked with the intended pocket cutter.

```sh
python -m pip install svgelements==1.9.6 tinycss2==1.5.1
PYTHONPATH=. python docs/recipes/engraving/sheet_music/prepare_sheet_music.py \
  docs/recipes/engraving/sheet_music/first-light-source.svg prepared-score --staff-width 210
```

Compile the generated `sheet_music.pml.yml` and, when present, `sheet_music_fills.pml.yml` for the rotary passes. Use `sheet_music_pen.pml` with `--plot --pen whiteboard-fine` when the preparation emits a dedicated pen file. The checked-in recipe compiles with the ordinary Mill UI dependencies.

The helper expects Verovio's staff and measure groups so it can identify filled noteheads and beams. It reports missing glyph references, clipped or raster artwork, unsupported CSS, and visible marks outside measures, such as staff labels, before creating the preparation directory. To retain those marks in a hand-prepared SVG, convert staff lines, text, glyphs, and beams to paths, expand glyph references, and apply CSS placement and clipping to the paths before stamping. [Verovio SVG export options](https://book.verovio.org/toolkit-reference/toolkit-options.html)

The reference export was generated with Verovio 6.4.1 using the Bravura music font. [Bravura font license](https://github.com/steinbergmedia/bravura/blob/master/LICENSE.txt)

## Outputs

- `sheet_music.pml.engrave-1.00mm.nc`
- `sheet_music_fills.pml.pocket-3.17mm.nc`
- `sheet_music.pml.svg`
- `sheet_music_fills.pml.svg`
- `manifest.json`
- `machining_summary.json`
- `metrics.json`
