# Default Values Reference

**Type:** All values in this file are POLICY — they can change with care.

---

## Safety Defaults

| Parameter | Default | Canonical Location |
|-----------|---------|-------------------|
| Pipeline retract height | PML `Sheet.safe_z`, else machine `defaults.safe_z_mm` (3.0 mm on `altmill_4x4`, 5.0 mm if omitted from the machine profile) | [`pipeline.py`](../../src/python/cam/pipeline.py), [`MachineDefaults`](../../src/python/config/machine_loader.py), [`altmill_4x4.yml`](../../machines/cnc/altmill_4x4.yml) |
| Artifact validator retract height | Supplied safe Z, else the detected positive safe Z, else 5.0 mm | [`gcode_invariants.py`](../../src/python/validation/invariants/gcode_invariants.py) (`DEFAULT_SAFE_Z_MM`) |
| default machine | altmill_4x4 for `cli.mill --project` / `--input` | machines/defaults.yml |
| milling parking | Off | src/python/cam/post/gcode.py, src/python/cli/mill.py (`--park`) |
| park_z_mm | Selected profile's optional `defaults.park_z_mm` for an explicit park request, overridden by `--park-z` | src/python/config/machine_loader.py (MachineDefaults), src/python/cam/post/gcode.py |
| Artifact validator stepdown limit | 26.0 mm | [`gcode_invariants.py`](../../src/python/validation/invariants/gcode_invariants.py) (`DEFAULT_MAX_STEPDOWN_MM`) |

---

## Tolerance Defaults

| Parameter | Default | Location |
|-----------|---------|----------|
| tolerance_mm | 0.1 mm | src/python/ir/removal_intent.py (Constraints) |
| clearance_mm | 0.12 mm | src/python/layout_ast/compositional.py (Assembly) |
| fitment_mm | 0.2 mm | src/python/assembly/joinery.py (HalfLap, Captured) |

---

## Layout Defaults

| Parameter | Default | Location |
|-----------|---------|----------|
| margin_mm | 10.0 mm | src/python/nesting/types.py (SheetSpec) |
| margin_mm | 0.0 mm | src/python/layout_ast/layout.py (Sheet) |
| material | "mdf" | src/python/layout_ast/layout.py (Sheet) — validated against selected preset at compilation |
| layout_gap_mm | 10.0 mm | src/python/layout_ast/compositional.py (Assembly) |

---

## Nesting Defaults

| Parameter | Default | Location |
|-----------|---------|----------|
| kerf_mm | 6.35 mm | src/python/nesting/types.py (DEFAULT_KERF_MM) |
| production profile cutter | preset role assignment | machines/cutting_presets/altmill_production.yml; exact named/kerf constraints are validated |

---

## Joinery Defaults

| Parameter | Default | Location |
|-----------|---------|----------|
| finger_width_mm | 12.0 mm | src/python/assembly/joinery.py (Finger) |
| joinery | "finger" | src/python/layout_ast/compositional.py (Assembly) |
| bottom | "captured" | src/python/layout_ast/compositional.py (Assembly) |
| cap_style | "between_sides" | src/python/layout_ast/compositional.py (Assembly) |

---

## Generator Defaults

| Parameter | Default | Location |
|-----------|---------|----------|
| loop_selection | "outer_only" | src/python/generators/params/loop.py (ProfileParams) |
| tab_width_mm | 10.0 mm | src/python/generators/params/loop.py (ProfileParams) |
| tab_height_mm | 3.0 mm | src/python/generators/params/loop.py (ProfileParams) |
| tool_width_mm | 3.175 mm | src/python/generators/params/loop.py (WaveParams) |

---

## Notes

- These are current defaults, not invariants
- Changing a default may affect existing PML files that rely on implicit values
- When changing defaults, consider backwards compatibility
- Document default changes in commit messages
