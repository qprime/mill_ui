# G-Code Invariants

**Applies to:** Machine output, motion planning

---

## Invariants

| ID | Type | Invariant | Description |
|----|------|-----------|-------------|
| GC-1 | HARD | SAFE_Z_RESPECTED | Rapids (G0) only at or above safe_z |
| GC-2 | HARD | SPINDLE_BEFORE_CUT | M3/M4 before G1 at negative Z |
| GC-3 | HARD | ENDS_AT_SAFE | Program ends with Z >= safe_z |
| GC-4 | HARD | MAX_STEPDOWN | Single plunge <= max_stepdown |
| GC-5 | HARD | PARSEABLE | All lines valid G-code syntax |
| GC-6 | HARD | NO_NEGATIVE_FEED | Feed rates must be positive |
| GC-7 | HARD | Z_MONOTONIC_PLUNGE | Z decreases monotonically during plunge |
| GC-8 | HARD | XY_WITHIN_BOUNDS | All XY within sheet + margin |
| GC-9 | STRUCTURAL | TOOL_DECLARED | Tool declared before M6 |
| GC-10 | HARD | CONTINUOUS_PATH | No large XY jumps during cutting |
| GC-11 | STRUCTURAL | MODAL_MOTION | G0/G1/G2/G3 are modal |
| GC-12 | HARD | VALIDATED_PARKING | Explicit milling parking requires a known work offset and a return path within the signed machine envelope |

---

## Safety Rules

### Safe Z
- All rapid moves (G0) must be at or above the effective `safe_z_mm`. [Retract height defaults](defaults.md#safety-defaults)
- Program must end with Z at or above safe_z
- Never rapid at cutting depth

### Spindle
- M3 (CW) or M4 (CCW) must be issued before any G1 move at negative Z
- Cutting without spindle running = broken tool

### Plunge Depth
- Single plunge must stay within the configured `max_stepdown_mm`. [Validator default](defaults.md#safety-defaults)
- Deeper cuts require multiple passes

---

## Milling Program End and Parking

By default the program retains its planned exit and safe retract, then emits
`M5` and `M2`. With `--park`, the postprocessor adds a Z-only rapid followed by
an XY-only rapid to work X0 Y0 before program shutdown. The work Z comes from
`--park-z` or the selected profile's `defaults.park_z_mm`.

Parking requires the standard absolute-millimeter header and its selected
G54 through G59 coordinate system. Resolve the formatted exit and park
positions with `machine = work + offset` on each axis. The exit and target
must be inside the signed XYZ machine envelope. The intermediate point
combines the exit XY with the target Z. Those bounds cover both straight
segments. The emitted park Z must be at least the effective safe Z and the
emitted exit Z. Missing coordinates or limits, an unsafe height, or travel
outside the envelope aborts the export before NC files are written.

## Physical Clearance Before Emission

A setup that fails working-area cutter-clearance checks emits no NC programs.
Bounds and actual emitted-motion sweeps use selected tool diameters, using tools resolved from authored source and current configuration. Its blueprint, planned passes and
errors remain diagnostic outputs; an independent valid setup can retain its
programs. Explicit full-bed surface facing remains the documented exception.

## Motion Rules

### Continuity
- No large XY jumps during cutting (G1 at negative Z)
- Large jumps indicate missed retract or path error

Ramped engraving follows every declared path segment, including closing edges.
Entry and exit taper distances are measured along the complete XY path and are
clamped to half its length. Z varies linearly along each taper; XY segments may
be split at taper boundaries but must never shortcut a corner. A closed path is
one circuit with the requested entry and exit tapers at its declared start.

### Monotonic Plunge
- During a plunge sequence, Z must decrease monotonically
- Z increasing during plunge indicates path error

### Bounds
- All XY coordinates must be within sheet dimensions + margin
- Out-of-bounds motion will crash the machine

---

## Feed Rates

- All feed rates (F parameter) must be positive
- Zero or negative feed = machine error

## Pen plot output

The starting state is the declared entry XY at G54 work Z0 with the spindle off. The first motion is a measurable XY marking move from that entry. Marks follow their ordered centerlines at work Z0. Transfers between strokes lift vertically to the work clearance, cross in XY at clearance, and lower vertically. The final motion raises the pen to clearance at the last stroke. The program explicitly stops the spindle and issues zero spindle-start commands.

At 0.001 mm output precision, all marks and XY transfers must fit the sheet working area and avoid authored keepouts. Closed profile, pocket, and layout boundaries must still enclose area after rounding. The motion spans must fit the selected machine's travel. The emitted clearance must be at least 0.041 mm for Sender's managed entry and return. The operator establishes the G54 origin and verifies the physical setup, including the installed pen, material, and fixture clearance. Sender checks actual machine positions using the live G54 offset and validates its managed approach and return before moving.

Compile review is in the versioned `.plot.json` sidecar. It identifies the `machine_profile`, exact companion `program` and `preview` filenames, `tool_id`, `tool_name`, `mark_width_mm`, `work_coordinate_system`, `entry_xy_mm` in X/Y order, `start_z_mm`, `clearance_mm`, and `spindle`. The selected pen width applies to the centered SVG strokes. An approval binds the review values and the exact NC and SVG bytes. Recompile and approve jobs from the fixed-height workflow before sending them. [Sentinel Live review integration](https://github.com/qprime/sentinel-live/issues/19)

For a Sender managed marker run, pass `entry_xy_mm` as `entry_x_mm` and `entry_y_mm`, and `clearance_mm` as `retract_z_mm`. Sender positions the pen at the entry on work Z0 and returns raised to work X0 Y0 after normal completion. For an attended gSender run, position the pen at the declared entry XY and work Z0 before pressing Run. After the file ends raised, handle any subsequent return separately. [Sender managed runs](https://github.com/qprime/SentinelSender/issues/31)

Plot input and output-directory errors exit with code `1`. Plot design rejections exit with code `3` and publish no program.

---

## Modal Commands

G0, G1, G2 and G3 persist until changed. Include coordinate-only blocks in motion counts, distances, cutting depths and bounds. Feed-only blocks and text in comments do not move the cutter.

```gcode
G0 X0 Y0      ; rapid
X10           ; still rapid (G0 modal)
G1 X20 F500   ; feed move
Y30           ; still feed move (G1 modal)
```

---

## Invariant Types

| Type | Meaning |
|------|---------|
| HARD | Violation breaks the system (or the machine) |
| STRUCTURAL | Requires coordinated migration to change |
