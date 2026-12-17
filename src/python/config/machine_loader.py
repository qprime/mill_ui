from __future__ import annotations

import math
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

from core.paths import REPO_ROOT


@dataclass(frozen=True)
class SoftLimits:
    x_max_mm: float
    y_max_mm: float
    z_max_mm: float

    def __post_init__(self):
        if self.x_max_mm <= 0:
            raise ValueError(f"Soft limit x_max must be positive, got {self.x_max_mm}")
        if self.y_max_mm <= 0:
            raise ValueError(f"Soft limit y_max must be positive, got {self.y_max_mm}")
        if self.z_max_mm <= 0:
            raise ValueError(f"Soft limit z_max must be positive, got {self.z_max_mm}")


@dataclass(frozen=True)
class Table2D:
    surface_width_mm: float
    surface_height_mm: float
    rail_spacing_mm: float

    def __post_init__(self):
        if self.surface_width_mm <= 0:
            raise ValueError(f"Table surface_width must be positive, got {self.surface_width_mm}")
        if self.surface_height_mm <= 0:
            raise ValueError(f"Table surface_height must be positive, got {self.surface_height_mm}")
        if self.rail_spacing_mm <= 0:
            raise ValueError(f"Table rail_spacing must be positive, got {self.rail_spacing_mm}")


@dataclass(frozen=True)
class CNCMachine2D:
    name: str
    envelope_x_min: float
    envelope_x_max: float
    envelope_y_min: float
    envelope_y_max: float
    soft_limits: SoftLimits | None = None
    envelope_z_min: float | None = None
    envelope_z_max: float | None = None

    def __post_init__(self):
        for bound in (self.envelope_z_min, self.envelope_z_max):
            if bound is not None and not math.isfinite(bound):
                raise ValueError(f"CNCMachine2D: envelope Z bounds must be finite, got {bound}")
        if (
            self.envelope_z_min is not None
            and self.envelope_z_max is not None
            and self.envelope_z_min >= self.envelope_z_max
        ):
            raise ValueError(
                f"CNCMachine2D: envelope.z_min must be less than z_max ({self.envelope_z_max}), got {self.envelope_z_min}"
            )

        if self.envelope_x_max <= self.envelope_x_min:
            raise ValueError(
                f"envelope_x_max ({self.envelope_x_max}) must be greater than envelope_x_min ({self.envelope_x_min})"
            )
        if self.envelope_y_max <= self.envelope_y_min:
            raise ValueError(
                f"envelope_y_max ({self.envelope_y_max}) must be greater than envelope_y_min ({self.envelope_y_min})"
            )

    @property
    def envelope_width(self) -> float:
        return self.envelope_x_max - self.envelope_x_min

    @property
    def envelope_height(self) -> float:
        return self.envelope_y_max - self.envelope_y_min

    @property
    def envelope_center_x(self) -> float:
        return (self.envelope_x_min + self.envelope_x_max) / 2.0

    @property
    def envelope_center_y(self) -> float:
        return (self.envelope_y_min + self.envelope_y_max) / 2.0


@dataclass(frozen=True)
class Spoilboard2D:
    width_mm: float
    height_mm: float
    offset_x: float
    offset_y: float

    def __post_init__(self):
        if self.width_mm <= 0:
            raise ValueError(f"Spoilboard width must be positive, got {self.width_mm}")
        if self.height_mm <= 0:
            raise ValueError(f"Spoilboard height must be positive, got {self.height_mm}")

    @property
    def x_min(self) -> float:
        return self.offset_x

    @property
    def x_max(self) -> float:
        return self.offset_x + self.width_mm

    @property
    def y_min(self) -> float:
        return self.offset_y

    @property
    def y_max(self) -> float:
        return self.offset_y + self.height_mm

    @property
    def center_x(self) -> float:
        return self.offset_x + self.width_mm / 2.0

    @property
    def center_y(self) -> float:
        return self.offset_y + self.height_mm / 2.0


@dataclass(frozen=True)
class TTrack:
    left_mm: float = 0.0
    right_mm: float = 0.0
    front_mm: float = 0.0
    back_mm: float = 0.0


@dataclass(frozen=True)
class MachineDefaults:
    safe_z_mm: float = 5.0
    park_z_mm: float | None = None
    ramp_angle_deg: float = 3.0

    def __post_init__(self):
        height = self.safe_z_mm
        if isinstance(height, bool) or not isinstance(height, (int, float)) or not math.isfinite(height) or height <= 0:
            raise ValueError(f"MachineDefaults: safe_z_mm must be finite and > 0, got {height!r}")
        if self.park_z_mm is not None and (not math.isfinite(self.park_z_mm) or self.park_z_mm < self.safe_z_mm):
            raise ValueError(
                f"MachineDefaults: park_z_mm must be finite and >= safe_z_mm ({self.safe_z_mm}), got {self.park_z_mm}"
            )
        if self.ramp_angle_deg < 0.0:
            raise ValueError(f"ramp_angle_deg must be >= 0, got {self.ramp_angle_deg}")


@dataclass(frozen=True)
class MachineConfig:
    machine: CNCMachine2D
    table: Table2D | None = None
    spoilboard: Spoilboard2D | None = None
    t_track: TTrack | None = None
    defaults: MachineDefaults = field(default_factory=MachineDefaults)
    cutting_preset: str | None = None
    controller: dict[str, Any] = field(default_factory=dict)
    capabilities: dict[str, float] = field(default_factory=dict)

    def __post_init__(self):
        known = {"max_feed_xy", "max_feed_z", "rpm_min", "rpm_max", "max_shank_mm", "rapid_z"}
        for key, value in self.capabilities.items():
            if key not in known or not math.isfinite(value) or value <= 0:
                raise ValueError(f"Machine {self.machine.name!r}: invalid capability {key}={value}")
        if self.spoilboard is not None:
            wb = self.spoilboard
            m = self.machine
            if wb.x_min < m.envelope_x_min - 0.001:
                raise ValueError(f"Spoilboard x_min ({wb.x_min}) is outside envelope x_min ({m.envelope_x_min})")
            if wb.y_min < m.envelope_y_min - 0.001:
                raise ValueError(f"Spoilboard y_min ({wb.y_min}) is outside envelope y_min ({m.envelope_y_min})")

    def compute_margins(self) -> dict[str, float]:
        if self.spoilboard is None:
            return {"left": 0, "right": 0, "top": 0, "bottom": 0}

        wb = self.spoilboard
        m = self.machine
        return {
            "left": wb.x_min - m.envelope_x_min,
            "right": m.envelope_x_max - wb.x_max,
            "top": m.envelope_y_max - wb.y_max,
            "bottom": wb.y_min - m.envelope_y_min,
        }

    def effective_envelope(self, bit_radius: float = 0.0) -> tuple[float, float, float, float]:
        m = self.machine
        return (
            m.envelope_x_min + bit_radius,
            m.envelope_y_min + bit_radius,
            m.envelope_x_max - bit_radius,
            m.envelope_y_max - bit_radius,
        )


@dataclass(frozen=True)
class Endmill:
    name: str
    diameter_mm: float
    flute_length_mm: float
    shank_diameter_mm: float
    flutes: int
    type: str
    v_angle_deg: float | None = None
    roundover_radius_mm: float | None = None

    def __post_init__(self):
        if self.diameter_mm <= 0:
            raise ValueError(f"Endmill diameter must be positive, got {self.diameter_mm}")
        if self.flute_length_mm <= 0:
            raise ValueError(f"Endmill flute_length must be positive, got {self.flute_length_mm}")
        if self.flutes <= 0:
            raise ValueError(f"Endmill flutes must be positive, got {self.flutes}")
        radius = self.roundover_radius_mm
        if self.type == "roundover":
            if radius is None or not math.isfinite(radius) or radius <= 0:
                raise ValueError(f"Roundover endmill '{self.name}' requires a finite positive roundover_radius_mm")
            if not math.isfinite(self.diameter_mm) or 2 * radius > self.diameter_mm:
                raise ValueError(
                    f"Roundover endmill '{self.name}': radius {radius}mm exceeds half the cutting diameter {self.diameter_mm}mm"
                )
        elif radius is not None:
            raise ValueError(f"Endmill '{self.name}': roundover_radius_mm requires type roundover, got {self.type}")

    @property
    def radius_mm(self) -> float:
        return self.diameter_mm / 2.0


@dataclass(frozen=True)
class Pen:
    tool_id: str
    name: str
    mark_width_mm: float
    feed_xy: float
    feed_z: float

    def __post_init__(self) -> None:
        for key in ("mark_width_mm", "feed_xy", "feed_z"):
            value = getattr(self, key)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
                raise ValueError(f"Pen {self.tool_id!r} requires a finite positive {key}")


@dataclass(frozen=True)
class Spindle:
    name: str
    rpm_min: int
    rpm_max: int

    def __post_init__(self):
        if self.rpm_min >= self.rpm_max:
            raise ValueError(f"Spindle rpm_min ({self.rpm_min}) must be less than rpm_max ({self.rpm_max})")
        if self.rpm_min <= 0:
            raise ValueError(f"Spindle rpm_min must be positive, got {self.rpm_min}")


@dataclass(frozen=True)
class FeedsEntry:
    endmill: str
    material: str
    chipload: float
    rpm: float
    depth_per_pass: float
    plunge_factor: float
    stepover_percent: float | None = None

    def __post_init__(self):
        if self.chipload <= 0:
            raise ValueError(f"Chipload must be positive, got {self.chipload}")
        if self.rpm <= 0:
            raise ValueError(f"RPM must be positive, got {self.rpm}")
        if self.depth_per_pass <= 0:
            raise ValueError(f"depth_per_pass must be positive, got {self.depth_per_pass}")
        if self.plunge_factor <= 0 or self.plunge_factor > 1.0:
            raise ValueError(f"plunge_factor must be in (0, 1.0], got {self.plunge_factor}")


_ENDMILL_TYPE_TO_KIND: dict[str, str] = {
    "upcut_spiral": "flat",
    "downcut_spiral": "flat",
    "compression": "flat",
    "straight": "flat",
    "v_bit": "v",
    "ball": "ball",
    "engraving": "ball",
    "roundover": "roundover",
}

_ENDMILL_TYPE_TO_ROTATION: dict[str, str | None] = {
    "upcut_spiral": "upcut",
    "downcut_spiral": "downcut",
    "compression": "compression",
    "straight": None,
    "v_bit": None,
    "ball": None,
    "engraving": None,
    "roundover": None,
}


def endmill_geometry(endmill: Endmill) -> dict[str, Any]:
    return {
        "name": endmill.name,
        "diameter": endmill.diameter_mm,
        "kind": _ENDMILL_TYPE_TO_KIND.get(endmill.type, "flat"),
        "rotation": _ENDMILL_TYPE_TO_ROTATION.get(endmill.type),
        "v_angle_deg": endmill.v_angle_deg,
        "roundover_radius_mm": endmill.roundover_radius_mm,
        "flute_length_mm": endmill.flute_length_mm,
        "flutes": endmill.flutes,
        "shank_diameter_mm": endmill.shank_diameter_mm,
    }


def resolve_tool_selection(endmill: Endmill, feeds: FeedsEntry) -> dict[str, Any]:
    feed_xy = feeds.rpm * endmill.flutes * feeds.chipload
    result = {
        **endmill_geometry(endmill),
        "rpm": feeds.rpm,
        "feed_xy": feed_xy,
        "feed_z": feed_xy * feeds.plunge_factor,
        "depth_per_pass": feeds.depth_per_pass,
    }
    if feeds.stepover_percent is not None:
        result["stepover_percent"] = feeds.stepover_percent
    return result


def build_tool_db(
    endmills: list[Endmill],
    feeds: list[FeedsEntry],
    material: str,
) -> list[dict[str, Any]]:
    feeds_by_key = {(f.endmill, f.material.lower()): f for f in feeds}
    mat = material.lower()

    result: list[dict[str, Any]] = []
    for em in endmills:
        entry = feeds_by_key.get((em.name, mat))
        if entry is not None:
            result.append(resolve_tool_selection(em, entry))

    if not result:
        available = sorted({f.material for f in feeds})
        raise ValueError(
            f"No endmills have feeds entries for material {material!r}. Available materials in feeds: {available}"
        )
    return result


def _machine_retract_height(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise ValueError(f"MachineDefaults: safe_z_mm must be numeric, got {value!r}")
    try:
        return float(value)
    except (ValueError, OverflowError) as error:
        raise ValueError(f"MachineDefaults: safe_z_mm must be numeric, got {value!r}") from error


def load_cnc_machine(path: Path | str) -> MachineConfig:
    path = Path(path)
    yaml = YAML(typ="safe")
    with path.open() as f:
        data = yaml.load(f)

    name = data.get("name", path.stem)
    envelope = data.get("envelope", {})
    spoilboard_data = data.get("spoilboard")
    defaults_data = data.get("defaults", {})
    soft_limits_data = data.get("soft_limits")

    soft_limits = None
    if soft_limits_data:
        soft_limits = SoftLimits(
            x_max_mm=float(soft_limits_data.get("x_max_mm", 0)),
            y_max_mm=float(soft_limits_data.get("y_max_mm", 0)),
            z_max_mm=float(soft_limits_data.get("z_max_mm", 0)),
        )

    machine = CNCMachine2D(
        name=name,
        envelope_x_min=float(envelope.get("x_min", 0)),
        envelope_x_max=float(envelope.get("x_max", 0)),
        envelope_y_min=float(envelope.get("y_min", 0)),
        envelope_y_max=float(envelope.get("y_max", 0)),
        soft_limits=soft_limits,
        envelope_z_min=float(envelope["z_min"]) if envelope.get("z_min") is not None else None,
        envelope_z_max=float(envelope["z_max"]) if envelope.get("z_max") is not None else None,
    )

    table_data = data.get("table")
    table = None
    if table_data:
        table = Table2D(
            surface_width_mm=float(table_data.get("surface_width_mm", 0)),
            surface_height_mm=float(table_data.get("surface_height_mm", 0)),
            rail_spacing_mm=float(table_data.get("rail_spacing_mm", 0)),
        )

    spoilboard = None
    if spoilboard_data:
        spoilboard = Spoilboard2D(
            width_mm=float(spoilboard_data.get("width_mm", 0)),
            height_mm=float(spoilboard_data.get("height_mm", 0)),
            offset_x=float(spoilboard_data.get("offset_x", 0)),
            offset_y=float(spoilboard_data.get("offset_y", 0)),
        )

    t_track_data = data.get("t_track")
    t_track = None
    if t_track_data:
        t_track = TTrack(
            left_mm=float(t_track_data.get("left_mm", 0)),
            right_mm=float(t_track_data.get("right_mm", 0)),
            front_mm=float(t_track_data.get("front_mm", 0)),
            back_mm=float(t_track_data.get("back_mm", 0)),
        )

    defaults = MachineDefaults(
        safe_z_mm=_machine_retract_height(defaults_data.get("safe_z_mm", 5.0)),
        park_z_mm=float(defaults_data["park_z_mm"]) if defaults_data.get("park_z_mm") is not None else None,
        ramp_angle_deg=float(defaults_data.get("ramp_angle_deg", 3.0)),
    )

    return MachineConfig(
        machine=machine,
        table=table,
        spoilboard=spoilboard,
        t_track=t_track,
        defaults=defaults,
        cutting_preset=data.get("cutting_preset"),
        controller=data.get("controller", {}),
        capabilities={key: float(value) for key, value in data.get("capabilities", {}).items()},
    )


_endmills_cache: dict[tuple[str, int], tuple[Endmill, ...]] = {}
_feeds_cache: dict[tuple[str, int], tuple[FeedsEntry, ...]] = {}


def _reset_caches() -> None:
    _endmills_cache.clear()
    _feeds_cache.clear()


def load_endmills(path: Path | str) -> list[Endmill]:
    path = Path(path)
    key = (str(path), path.stat().st_mtime_ns)
    cached = _endmills_cache.get(key)
    if cached is not None:
        return list(cached)

    yaml = YAML(typ="safe")
    with path.open() as f:
        data = yaml.load(f)

    endmills = []
    for item in data.get("endmills", []):
        endmill = Endmill(
            name=item.get("name", ""),
            diameter_mm=float(item.get("diameter_mm", 0)),
            flute_length_mm=float(item.get("flute_length_mm", 0)),
            shank_diameter_mm=float(item.get("shank_diameter_mm", 0)),
            flutes=int(item.get("flutes", 1)),
            type=item.get("type", "unknown"),
            v_angle_deg=float(item["v_angle_deg"]) if "v_angle_deg" in item else None,
            roundover_radius_mm=float(item["roundover_radius_mm"]) if "roundover_radius_mm" in item else None,
        )
        endmills.append(endmill)

    _endmills_cache[key] = tuple(endmills)
    return endmills


def load_spindles(path: Path | str) -> list[Spindle]:
    path = Path(path)
    yaml = YAML(typ="safe")
    with path.open() as f:
        data = yaml.load(f)

    spindles = []
    for item in data.get("spindles", []):
        spindle = Spindle(
            name=item.get("name", ""),
            rpm_min=int(item.get("rpm_min", 0)),
            rpm_max=int(item.get("rpm_max", 0)),
        )
        spindles.append(spindle)

    return spindles


def load_feeds(path: Path | str) -> list[FeedsEntry]:
    path = Path(path)
    key = (str(path), path.stat().st_mtime_ns)
    cached = _feeds_cache.get(key)
    if cached is not None:
        return list(cached)

    yaml = YAML(typ="safe")
    with path.open() as f:
        data = yaml.load(f)

    entries = []
    for item in data.get("feeds", []):
        entry = FeedsEntry(
            endmill=item.get("endmill", ""),
            material=item.get("material", ""),
            chipload=float(item.get("chipload", 0)),
            rpm=float(item.get("rpm", 0)),
            depth_per_pass=float(item.get("depth_per_pass", 0)),
            plunge_factor=float(item.get("plunge_factor", 0)),
            stepover_percent=float(item["stepover_percent"]) if "stepover_percent" in item else None,
        )
        entries.append(entry)

    _feeds_cache[key] = tuple(entries)
    return entries


def get_machines_dir() -> Path:
    configured = os.environ.get("MILL_UI_MACHINES_DIR")
    return Path(configured).expanduser().resolve() if configured else REPO_ROOT / "machines"


def load_pen(tool_id: str) -> Pen:
    path = get_machines_dir() / "pens.yml"
    try:
        data = YAML(typ="safe").load(path)
    except (OSError, YAMLError) as error:
        raise ValueError(f"Could not load pen library {path}: {error}") from error
    pens = data.get("pens") if isinstance(data, dict) else None
    if not isinstance(pens, dict) or not pens or not all(isinstance(key, str) and key for key in pens):
        raise ValueError(f"{path}: expected a nonempty 'pens' mapping keyed by pen ID")
    if tool_id not in pens:
        raise ValueError(f"Unknown pen {tool_id!r}. Available pens: {', '.join(sorted(pens))}")
    item = pens[tool_id]
    if not isinstance(item, dict):
        raise ValueError(f"{path}: expected a record for pen {tool_id!r}")
    name = item.get("name")
    if not isinstance(name, str) or not name.strip():
        raise ValueError(f"{path}: pen {tool_id!r} requires a name")
    return Pen(tool_id, name, item.get("mark_width_mm", 0.0), item.get("feed_xy", 0.0), item.get("feed_z", 0.0))


def list_available_machines() -> list[str]:
    machines_dir = get_machines_dir() / "cnc"
    if not machines_dir.exists():
        return []
    return [p.stem for p in machines_dir.glob("*.yml")]


def load_machine_by_name(name: str) -> MachineConfig:
    machines_dir = get_machines_dir() / "cnc"
    path = machines_dir / f"{name}.yml"
    if not path.exists():
        raise FileNotFoundError(f"Machine config not found: {path}")
    return load_cnc_machine(path)


__all__ = [
    "CNCMachine2D",
    "Endmill",
    "FeedsEntry",
    "MachineConfig",
    "MachineDefaults",
    "Pen",
    "SoftLimits",
    "Spindle",
    "Spoilboard2D",
    "Table2D",
    "build_tool_db",
    "get_machines_dir",
    "list_available_machines",
    "load_cnc_machine",
    "load_endmills",
    "load_feeds",
    "load_machine_by_name",
    "load_pen",
    "load_spindles",
    "resolve_tool_selection",
]
