from pathlib import Path

import pytest

from config.machine_loader import MachineDefaults, load_cnc_machine


def _machine_file(root: Path, defaults: str) -> Path:
    path = root / "router.yml"
    path.write_text(f"envelope: {{x_max: 300, y_max: 200}}\ndefaults: {{{defaults}}}\n")
    return path


@pytest.mark.parametrize("value", ["true", "false", "null", "-1", "0", ".nan", ".inf", "1e999", "5mm"])
def test_reject_invalid_machine_retract_before_planning(tmp_path, value):
    path = _machine_file(tmp_path, f"safe_z_mm: {value}")
    with pytest.raises(ValueError, match="MachineDefaults: safe_z_mm"):
        load_cnc_machine(path)


@pytest.mark.parametrize("value", [True, -1, 0, float("nan"), float("inf")])
def test_direct_machine_defaults_cannot_bypass_retract_guard(value):
    with pytest.raises(ValueError, match="MachineDefaults: safe_z_mm"):
        MachineDefaults(safe_z_mm=value)


@pytest.mark.parametrize(
    ("settings", "expected"),
    [("", 5.0), ("safe_z_mm: 0.25, park_z_mm: 0.25", 0.25), ("safe_z_mm: '4.5'", 4.5)],
    ids=["omitted", "park-at-retract", "numeric-string"],
)
def test_machine_retract_defaults_and_valid_values(tmp_path, settings, expected):
    assert load_cnc_machine(_machine_file(tmp_path, settings)).defaults.safe_z_mm == expected


def test_park_height_cannot_fall_below_machine_retract(tmp_path):
    path = _machine_file(tmp_path, "safe_z_mm: 3, park_z_mm: 2.99")
    with pytest.raises(ValueError, match="park_z_mm"):
        load_cnc_machine(path)
