from __future__ import annotations

import pytest

from adapters.hints_to_removal import (
    _extract_edge_treatment_from_geometry,
    engrave_hint_to_removal_intent,
    hole_hint_to_removal_intent,
    pocket_hint_to_removal_intent,
    profile_hint_to_removal_intent,
)


def test_engrave_hint():
    hint = {
        "id": "text_engrave",
        "shape": "Polyline",
        "geometry": {"points": [(0, 0), (10, 0), (10, 10)]},
        "center_xy_mm": (25.0, 25.0),
        "depth_mm": 0.5,
    }

    intent = engrave_hint_to_removal_intent(hint)

    assert intent.region_id == "engrave_text_engrave"
    assert intent.depth_profile.z_top == 0.0
    assert intent.depth_profile.z_bottom == -0.5
    assert intent.depth_mm() == 0.5
    assert intent.hint_type == "engrave"


def test_profile_no_id():
    hint = {
        "shape": "Rect",
        "geometry": {"w_mm": 50.0, "h_mm": 50.0},
        "center_xy_mm": (25.0, 25.0),
        "depth_mm": 12.0,
        "side": "outside",
    }

    intent = profile_hint_to_removal_intent(hint, sheet_thickness_mm=12.0)

    assert intent.region_id == "profile"


def test_pocket_no_center():
    hint = {
        "id": "centered_pocket",
        "shape": "Rect",
        "geometry": {"w_mm": 20.0, "h_mm": 20.0},
        "depth_mm": 3.0,
    }

    intent = pocket_hint_to_removal_intent(hint)

    assert intent.bounds.x_min == -10.0
    assert intent.bounds.x_max == 10.0
    assert intent.bounds.y_min == -10.0
    assert intent.bounds.y_max == 10.0


def test_bounds_calculation_rect():
    hint = {
        "shape": "Rect",
        "geometry": {"w_mm": 100.0, "h_mm": 60.0},
        "center_xy_mm": (200.0, 150.0),
        "depth_mm": 10.0,
    }

    intent = pocket_hint_to_removal_intent(hint)

    assert intent.bounds.x_min == 150.0
    assert intent.bounds.x_max == 250.0
    assert intent.bounds.y_min == 120.0
    assert intent.bounds.y_max == 180.0


def test_bounds_calculation_circle():
    hint = {
        "shape": "Circle",
        "geometry": {"diameter_mm": 40.0},
        "center_xy_mm": (100.0, 100.0),
        "depth_mm": 8.0,
    }

    intent = hole_hint_to_removal_intent(hint)

    assert intent.bounds.x_min == 80.0
    assert intent.bounds.x_max == 120.0
    assert intent.bounds.y_min == 80.0
    assert intent.bounds.y_max == 120.0


def test_side_to_allowance_outside():
    hint = {
        "shape": "Rect",
        "geometry": {"w_mm": 50.0, "h_mm": 50.0},
        "center_xy_mm": (25.0, 25.0),
        "depth_mm": 12.0,
        "side": "outside",
    }

    intent = profile_hint_to_removal_intent(hint, sheet_thickness_mm=12.0)
    assert intent.allowance.outside == 0.0


def test_side_to_allowance_on():
    hint = {
        "shape": "Rect",
        "geometry": {"w_mm": 50.0, "h_mm": 50.0},
        "center_xy_mm": (25.0, 25.0),
        "depth_mm": 12.0,
        "side": "on",
    }

    intent = profile_hint_to_removal_intent(hint, sheet_thickness_mm=12.0)
    assert intent.allowance.on == 0.0


def test_metadata_preservation():
    hint = {
        "id": "custom_shape",
        "shape": "Rect",
        "geometry": {"w_mm": 30.0, "h_mm": 30.0},
        "center_xy_mm": (15.0, 15.0),
        "depth_mm": 6.0,
        "side": "inside",
    }

    intent = profile_hint_to_removal_intent(hint, sheet_thickness_mm=12.0)

    assert intent.hint_type == "profile"
    assert intent.shape == "Rect"
    assert intent.side == "inside"
    assert intent.original_id == "custom_shape"


def test_edge_treatment_missing_type_raises():
    geometry = {"edge_treatment": {"radius_mm": 3.0}}

    with pytest.raises(ValueError, match="EdgeTreatment: type is required"):
        _extract_edge_treatment_from_geometry(geometry)


def test_edge_treatment_none_when_absent():
    assert _extract_edge_treatment_from_geometry({}) is None


def test_edge_treatment_valid():
    geometry = {"edge_treatment": {"type": "chamfer", "distance_mm": 2.0}}

    result = _extract_edge_treatment_from_geometry(geometry)
    assert result is not None

    assert result.type == "chamfer"
    assert result.distance_mm == 2.0
