from __future__ import annotations

from ir.removal_intent import (
    BevelSpec,
    Bounds2D,
    ChamferSpec,
    DepthProfile,
    RemovalIntent,
    RoundoverSpec,
    ShapeGeometry,
)


class TestRoundoverSpec:
    def test_to_dict(self):
        spec = RoundoverSpec(radius_mm=6.0)
        d = spec.to_dict()
        assert d == {"type": "roundover", "radius_mm": 6.0}


class TestShapeGeometry:
    def test_defaults_all_none(self):
        sg = ShapeGeometry()
        assert sg.w_mm is None
        assert sg.h_mm is None
        assert sg.diameter_mm is None
        assert sg.points is None
        assert sg.radius_mm is None
        assert sg.radius_tl_mm is None
        assert sg.radius_tr_mm is None
        assert sg.radius_br_mm is None
        assert sg.radius_bl_mm is None
        assert sg.start is None
        assert sg.end is None

    def test_rect_geometry(self):
        sg = ShapeGeometry(w_mm=100.0, h_mm=50.0)
        assert sg.w_mm == 100.0
        assert sg.h_mm == 50.0
        assert sg.diameter_mm is None

    def test_circle_geometry(self):
        sg = ShapeGeometry(diameter_mm=25.0)
        assert sg.diameter_mm == 25.0
        assert sg.w_mm is None

    def test_polygon_geometry(self):
        pts = ((0.0, 0.0), (10.0, 0.0), (5.0, 8.66))
        sg = ShapeGeometry(points=pts)
        assert sg.points == pts
        assert len(sg.points) == 3

    def test_rounded_rect_uniform(self):
        sg = ShapeGeometry(w_mm=80.0, h_mm=60.0, radius_mm=10.0)
        assert sg.radius_mm == 10.0
        assert sg.radius_tl_mm is None

    def test_rounded_rect_selective(self):
        sg = ShapeGeometry(
            w_mm=80.0,
            h_mm=60.0,
            radius_tl_mm=15.0,
            radius_tr_mm=15.0,
            radius_br_mm=0.0,
            radius_bl_mm=0.0,
        )
        assert sg.radius_tl_mm == 15.0
        assert sg.radius_br_mm == 0.0
        assert sg.radius_mm is None

    def test_line_geometry(self):
        sg = ShapeGeometry(start=(0.0, 0.0), end=(10.0, 5.0))
        assert sg.start == (0.0, 0.0)
        assert sg.end == (10.0, 5.0)


class TestRemovalIntentTypedFields:
    def _base_intent(self, **kwargs) -> RemovalIntent:
        defaults = dict(
            region_id="test",
            bounds=Bounds2D(x_min=0, x_max=100, y_min=0, y_max=100),
            depth_profile=DepthProfile.constant(z_top=0, z_bottom=-10),
        )
        defaults.update(kwargs)
        return RemovalIntent(**defaults)  # type: ignore[arg-type]

    def test_edge_feature_bevel(self):
        bevel = BevelSpec(width_mm=8.0, angle_deg=45.0, inner_depth_mm=7.0)
        intent = self._base_intent(edge_feature=bevel)
        assert intent.edge_feature is not None
        assert isinstance(intent.edge_feature, BevelSpec)
        assert intent.edge_feature.width_mm == 8.0
        assert intent.edge_feature.angle_deg == 45.0
        assert intent.edge_feature.inner_depth_mm == 7.0

    def test_edge_feature_chamfer(self):
        chamfer = ChamferSpec(width_mm=4.0, angle_deg=45.0)
        intent = self._base_intent(edge_feature=chamfer)
        assert intent.edge_feature is not None
        assert isinstance(intent.edge_feature, ChamferSpec)
        assert intent.edge_feature.width_mm == 4.0

    def test_edge_feature_roundover(self):
        roundover = RoundoverSpec(radius_mm=6.0)
        intent = self._base_intent(edge_feature=roundover)
        assert intent.edge_feature is not None
        assert isinstance(intent.edge_feature, RoundoverSpec)
        assert intent.edge_feature.radius_mm == 6.0

    def test_defaults(self):
        intent = self._base_intent()
        assert intent.hint_type == ""
        assert intent.shape == ""
        assert intent.side is None
        assert intent.original_id is None
        assert intent.shape_geometry == ShapeGeometry()
        assert intent.corner_cleanup_tool_diameter_mm is None
        assert intent.edge_feature is None
        assert intent.item_type is None
        assert intent.feature_type is None
        assert intent.shape_id is None

    def test_to_dict_includes_typed_fields(self):
        bevel = BevelSpec(width_mm=8.0, angle_deg=45.0, inner_depth_mm=7.0)
        intent = self._base_intent(
            hint_type="profile",
            shape="Rect",
            side="outside",
            edge_feature=bevel,
            original_id="panel_1",
            shape_id="panel_a",
            item_type="Rect",
            feature_type="profile",
            shape_geometry=ShapeGeometry(w_mm=100, h_mm=50),
            corner_cleanup_tool_diameter_mm=3.175,
        )
        assert (intent.hint_type, intent.shape, intent.side) == ("profile", "Rect", "outside")
        assert (intent.original_id, intent.shape_id) == ("panel_1", "panel_a")
        assert (intent.item_type, intent.feature_type) == ("Rect", "profile")
        assert (intent.shape_geometry.w_mm, intent.shape_geometry.h_mm) == (100, 50)
        assert intent.corner_cleanup_tool_diameter_mm == 3.175
        d = intent.to_dict()
        assert d["hint_type"] == "profile"
        assert d["shape"] == "Rect"
        assert d["side"] == "outside"
        assert d["edge_feature"]["type"] == "bevel"
        assert d["edge_feature"]["width_mm"] == 8.0
        assert d["edge_feature"]["angle_deg"] == 45.0
        assert d["edge_feature"]["inner_depth_mm"] == 7.0

    def test_to_dict_no_metadata_key(self):
        intent = self._base_intent()
        d = intent.to_dict()
        assert "metadata" not in d
