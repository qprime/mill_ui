from dataclasses import replace

import pytest

from adapters.cnc_config_to_ir import machine_config_to_diagram_ir
from cam.compilation import compilation_context
from config.machine_loader import (
    Endmill,
    get_machines_dir,
    list_available_machines,
    load_machine_by_name,
    load_pen,
    load_spindles,
)
from diagram_ir import Rect


def test_empty_root_cannot_resolve_shipped_machine_or_pen():
    assert list_available_machines() == []
    with pytest.raises(FileNotFoundError, match=r"altmill_4x4\.yml"):
        load_machine_by_name("altmill_4x4")
    with pytest.raises(ValueError, match=r"pens\.yml"):
        load_pen("whiteboard-medium")


def test_machine_diagram_uses_offset_origin_and_cutter_radius():
    root = get_machines_dir() / "cnc"
    root.mkdir()
    (root / "offset.yml").write_text("""
name: Offset router
envelope: {x_min: 10, x_max: 210, y_min: -20, y_max: 130}
spoilboard: {width_mm: 170, height_mm: 120, offset_x: 20, offset_y: -15}
table: {surface_width_mm: 240, surface_height_mm: 180, rail_spacing_mm: 220}
soft_limits: {x_max_mm: 190, y_max_mm: 140, z_max_mm: 65}
t_track: {left_mm: 5, right_mm: 8, front_mm: 6, back_mm: 4}
""")
    assert list_available_machines() == ["offset"]
    machine = load_machine_by_name("offset")
    assert machine.compute_margins() == {"left": 10, "right": 20, "top": 25, "bottom": 5}
    bit = Endmill("8 mm flat", 8, 24, 8, 2, "straight")
    diagram = machine_config_to_diagram_ir(machine, bit)
    rectangles = {
        item.id: (item.x, item.y, item.width, item.height)
        for layer in diagram.layers
        for item in layer.items
        if isinstance(item, Rect)
    }
    assert rectangles["envelope"] == (10, -20, 200, 150)
    assert rectangles["effective_envelope"] == (14, -16, 192, 142)
    assert rectangles["spoilboard_surface"] == (20, -15, 170, 120)
    assert rectangles["soft_limit_boundary"] == (10, -10, 190, 140)
    assert rectangles["table_surface"] == (0, -50, 220, 180)
    assert rectangles["ttrack_right"] == (190, -15, 8, 120)
    assert diagram.dims
    bare = machine_config_to_diagram_ir(machine, show_centerlines=False, show_dimensions=False)
    assert not bare.dims
    assert {layer.name for layer in bare.layers}.isdisjoint({"CENTERLINES", "EFFECTIVE_ENVELOPE"})


def test_selected_controller_builds_ordered_header(machining_config):
    router = replace(
        load_machine_by_name("test_router"),
        controller={"work_coord_system": "G56", "preamble_codes": ["G40"], "spindle_dwell_s": 2},
    )
    machine = compilation_context("mdf", machine_config=router).machine()
    assert machine.build_header(safe_z=4.25, first_rpm=18000) == [
        "(begin)",
        "G90",
        "G21",
        "G17",
        "G94",
        "G56",
        "G40",
        "G0 Z4.250",
        "M3 S18000",
        "G4 P2",
    ]
    assert machine.build_header(unit="inch", safe_z=0.5, prec=2) == [
        "(begin)",
        "G90",
        "G20",
        "G17",
        "G94",
        "G56",
        "G40",
        "G0 Z0.50",
    ]


def test_spindle_speed_range_must_be_ordered(tmp_path):
    path = tmp_path / "spindles.yml"
    path.write_text("spindles: [{name: router, rpm_min: 8000, rpm_max: 18000}]")
    (spindle,) = load_spindles(path)
    assert (spindle.name, spindle.rpm_min, spindle.rpm_max) == ("router", 8000, 18000)
    path.write_text("spindles: [{name: router, rpm_min: 8000, rpm_max: 8000}]")
    with pytest.raises(ValueError, match=r"rpm_min.*less than rpm_max"):
        load_spindles(path)
