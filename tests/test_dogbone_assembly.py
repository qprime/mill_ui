from __future__ import annotations

import pytest

from adapters.ast_to_removal import ast_to_removal_intents
from adapters.removal_to_planner import removal_intents_to_planner_input
from assembly.core import Interface, InterfaceType
from assembly.joinery import Captured, Finger, HalfLap
from assembly.panel import DadoSpec, Edge, NotchSpec, PanelSpec
from assembly.primitives import box
from layout_ast.layout import (
    DogboneSpec,
    Feature,
    Geometry,
    Item,
    LayoutAST,
    Placement,
    Sheet,
)
from pml import parse_pml
from pml.yaml_parser import _parse_interface_config
from resolution.layout_resolver import LayoutResolver


class TestDadoSpecDogbone:
    def test_default_none(self):
        dado = DadoSpec(
            position_from_edge_mm=10.0,
            width_mm=18.0,
            depth_mm=9.0,
            edge="bottom",
        )
        assert dado.dogbone is None

    def test_explicit_dogbone(self):
        spec = DogboneSpec()
        dado = DadoSpec(
            position_from_edge_mm=10.0,
            width_mm=18.0,
            depth_mm=9.0,
            edge="bottom",
            dogbone=spec,
        )
        assert dado.dogbone is not None
        assert dado.dogbone.style == "dogbone"

    def test_tbone_style(self):
        spec = DogboneSpec(style="t-bone_x", diameter_mm=3.175)
        dado = DadoSpec(
            position_from_edge_mm=10.0,
            width_mm=18.0,
            depth_mm=9.0,
            edge="left",
            dogbone=spec,
        )
        assert dado.dogbone is not None
        assert dado.dogbone.style == "t-bone_x"
        assert dado.dogbone.diameter_mm == 3.175


class TestCapturedDogbonePropagation:
    def test_captured_default_has_dogbone(self):
        panel_a = PanelSpec("side", 400, 500, 18)
        panel_b = PanelSpec("shelf", 364, 350, 18)
        interface = Interface(
            InterfaceType.INTERNAL,
            "side",
            "left",
            "shelf",
            "right",
            Captured(),
            position_along_edge_a_mm=200.0,
        )

        result_a, _result_b = Captured().apply(interface, panel_a, panel_b)
        for dado in result_a.dados:
            assert dado.dogbone is not None
            assert dado.dogbone.style == "dogbone"

    def test_captured_suppressed_dogbone(self):
        panel_a = PanelSpec("side", 400, 500, 18)
        panel_b = PanelSpec("shelf", 364, 350, 18)
        strategy = Captured(dogbone=None)
        interface = Interface(
            InterfaceType.INTERNAL,
            "side",
            "left",
            "shelf",
            "right",
            strategy,
            position_along_edge_a_mm=200.0,
        )

        result_a, _result_b = strategy.apply(interface, panel_a, panel_b)
        for dado in result_a.dados:
            assert dado.dogbone is None

    def test_captured_propagates_dogbone(self):
        panel_a = PanelSpec("side", 400, 500, 18)
        panel_b = PanelSpec("shelf", 364, 350, 18)
        strategy = Captured(dogbone=DogboneSpec())
        interface = Interface(
            InterfaceType.INTERNAL,
            "side",
            "left",
            "shelf",
            "right",
            strategy,
            position_along_edge_a_mm=200.0,
        )

        result_a, _result_b = strategy.apply(interface, panel_a, panel_b)
        assert len(result_a.dados) == 1
        assert result_a.dados[0].dogbone is not None
        assert result_a.dados[0].dogbone.style == "dogbone"

    def test_captured_propagates_tbone_style(self):
        spec = DogboneSpec(style="t-bone_y", overcut_mm=0.3)
        strategy = Captured(dogbone=spec)
        panel_a = PanelSpec("side", 400, 500, 18)
        panel_b = PanelSpec("shelf", 364, 350, 18)
        interface = Interface(
            InterfaceType.INTERNAL,
            "side",
            "left",
            "shelf",
            "right",
            strategy,
            position_along_edge_a_mm=200.0,
        )

        result_a, _ = strategy.apply(interface, panel_a, panel_b)
        assert result_a.dados[0].dogbone is not None
        assert result_a.dados[0].dogbone.style == "t-bone_y"
        assert result_a.dados[0].dogbone.overcut_mm == 0.3

    def test_captured_receiving_b_propagates_dogbone(self):
        strategy = Captured(dogbone=DogboneSpec(), receiving="b")
        panel_a = PanelSpec("top", 400, 350, 18)
        panel_b = PanelSpec("side", 400, 500, 18)
        interface = Interface(
            InterfaceType.TOP,
            "top",
            "bottom",
            "side",
            "top",
            strategy,
        )

        _result_a, result_b = strategy.apply(interface, panel_a, panel_b)
        assert len(result_b.dados) == 1
        assert result_b.dados[0].dogbone is not None

    def test_box_captured_bottom_with_dogbone(self):
        assembly = box(
            width=200,
            length=150,
            height=100,
            thickness=6,
            bottom=Captured(dogbone=DogboneSpec()),
        )
        panels = assembly.resolve()

        dados_with_dogbone = [dado for panel in panels for dado in panel.dados if dado.dogbone is not None]
        assert len(dados_with_dogbone) > 0

    def test_box_captured_bottom_suppressed_dogbone(self):
        assembly = box(
            width=200,
            length=150,
            height=100,
            thickness=6,
            bottom=Captured(dogbone=None),
            top=Captured(dogbone=None),
            perimeter_joinery=Captured(dogbone=None),
        )
        panels = assembly.resolve()

        for panel in panels:
            for dado in panel.dados:
                assert dado.dogbone is None


class TestFingerDogbonePropagation:
    def test_finger_default_has_dogbone(self):
        panel_a = PanelSpec("front", 100, 50, 6)
        panel_b = PanelSpec("left_side", 50, 50, 6)
        strategy = Finger(width_mm=12)
        interface = Interface(InterfaceType.SIDE_TO_SIDE, "front", "left", "left_side", "right", strategy)

        result_a, result_b = strategy.apply(interface, panel_a, panel_b)

        for notch in result_a.notches:
            assert notch.dogbone is not None
            assert notch.dogbone.style == "dogbone"
        for notch in result_b.notches:
            assert notch.dogbone is not None
            assert notch.dogbone.style == "dogbone"

    def test_finger_suppressed_dogbone(self):
        strategy = Finger(width_mm=12, dogbone=None)
        panel_a = PanelSpec("front", 100, 50, 6)
        panel_b = PanelSpec("left_side", 50, 50, 6)
        interface = Interface(InterfaceType.SIDE_TO_SIDE, "front", "left", "left_side", "right", strategy)

        result_a, result_b = strategy.apply(interface, panel_a, panel_b)

        for notch in result_a.notches:
            assert notch.dogbone is None
        for notch in result_b.notches:
            assert notch.dogbone is None

    def test_finger_propagates_tbone_style(self):
        spec = DogboneSpec(style="t-bone_x")
        strategy = Finger(width_mm=12, dogbone=spec)
        panel_a = PanelSpec("front", 100, 50, 6)
        panel_b = PanelSpec("left_side", 50, 50, 6)
        interface = Interface(InterfaceType.SIDE_TO_SIDE, "front", "left", "left_side", "right", strategy)

        result_a, _result_b = strategy.apply(interface, panel_a, panel_b)

        for notch in result_a.notches:
            assert notch.dogbone is not None
            assert notch.dogbone.style == "t-bone_x"


class TestHalfLapDogbonePropagation:
    def test_halflap_default_has_dogbone(self):
        panel_a = PanelSpec("shelf_1", 100, 50, 18)
        panel_b = PanelSpec("partition_1", 50, 80, 18)
        strategy = HalfLap()
        interface = Interface(
            InterfaceType.INTERNAL,
            "shelf_1",
            "bottom",
            "partition_1",
            "left",
            strategy,
            position_along_edge_a_mm=25.0,
            position_along_edge_b_mm=30.0,
        )

        result_a, result_b = strategy.apply(interface, panel_a, panel_b)

        assert result_a.notches[0].dogbone is not None
        assert result_a.notches[0].dogbone.style == "dogbone"
        assert result_b.notches[0].dogbone is not None
        assert result_b.notches[0].dogbone.style == "dogbone"

    def test_halflap_suppressed_dogbone(self):
        strategy = HalfLap(dogbone=None)
        panel_a = PanelSpec("shelf_1", 100, 50, 18)
        panel_b = PanelSpec("partition_1", 50, 80, 18)
        interface = Interface(
            InterfaceType.INTERNAL,
            "shelf_1",
            "bottom",
            "partition_1",
            "left",
            strategy,
            position_along_edge_a_mm=25.0,
            position_along_edge_b_mm=30.0,
        )

        result_a, result_b = strategy.apply(interface, panel_a, panel_b)

        assert result_a.notches[0].dogbone is None
        assert result_b.notches[0].dogbone is None


class TestInterfaceConfigDogboneParsing:
    def test_no_dogbone(self):
        config = _parse_interface_config({"joinery": "captured"})
        assert config.dogbone is None

    def test_dogbone_true(self):
        config = _parse_interface_config({"joinery": "captured", "dogbone": True})
        assert config.dogbone is True

    def test_dogbone_false(self):
        config = _parse_interface_config({"joinery": "captured", "dogbone": False})
        assert config.dogbone is False

    def test_dogbone_dict_defaults(self):
        config = _parse_interface_config({"joinery": "captured", "dogbone": {"style": "dogbone"}})
        assert isinstance(config.dogbone, DogboneSpec)
        assert config.dogbone.style == "dogbone"
        assert config.dogbone.diameter_mm is None
        assert config.dogbone.overcut_mm == 0.0

    def test_dogbone_dict_explicit(self):
        config = _parse_interface_config(
            {
                "joinery": "captured",
                "dogbone": {
                    "style": "t-bone_x",
                    "diameter": "3.175mm",
                    "overcut": "0.5mm",
                },
            }
        )
        assert isinstance(config.dogbone, DogboneSpec)
        assert config.dogbone.style == "t-bone_x"
        assert config.dogbone.diameter_mm == 3.175
        assert config.dogbone.overcut_mm == 0.5


class TestDogboneSuppressFalse:
    def test_dogbone_false_suppresses_on_captured(self):
        config = _parse_interface_config({"joinery": "captured", "dogbone": False})
        assert config.dogbone is False

    def test_dogbone_false_suppresses_on_finger(self):
        config = _parse_interface_config({"joinery": "finger", "dogbone": False})
        assert config.dogbone is False


class TestDogboneStyleOverride:
    def test_override_style_on_finger(self):
        config = _parse_interface_config({"joinery": "finger", "dogbone": {"style": "t-bone_x"}})
        assert isinstance(config.dogbone, DogboneSpec)
        assert config.dogbone.style == "t-bone_x"


class TestDadoDogboneThroughPipeline:
    def _make_dado_ast(self, dogbone: DogboneSpec | None = None) -> LayoutAST:
        return LayoutAST(
            sheet=Sheet(width_mm=500, height_mm=500, thickness_mm=18, margin_mm=0.0),
            items=(
                Item(
                    kind="shape",
                    type="Rect",
                    geometry=Geometry(data={"w_mm": 18.2, "h_mm": 400.0}),
                    placement=Placement(center_xy_mm=(100.0, 250.0)),
                    feature=Feature(type="pocket", depth_mm=9.0, dogbone=dogbone),
                    shape_id="dado_slot",
                ),
            ),
        )

    def test_dado_with_dogbone_generates_planner_input(self):
        ast = self._make_dado_ast(dogbone=DogboneSpec())
        intents = ast_to_removal_intents(ast)
        planner_input = removal_intents_to_planner_input(intents)

        assert len(planner_input.dogbones) == 1
        db = planner_input.dogbones[0]
        assert db.style == "dogbone"
        assert db.pocket_id == "dado_slot"
        assert len(db.corners) == 4
        assert db.depth_mm == 9.0

    def test_dado_without_dogbone_no_planner_input(self):
        ast = self._make_dado_ast(dogbone=None)
        intents = ast_to_removal_intents(ast)
        planner_input = removal_intents_to_planner_input(intents)

        assert len(planner_input.dogbones) == 0

    def test_dado_dogbone_corners_match_geometry(self):
        ast = self._make_dado_ast(dogbone=DogboneSpec())
        intents = ast_to_removal_intents(ast)
        planner_input = removal_intents_to_planner_input(intents)

        corners = planner_input.dogbones[0].corners
        assert len(corners) == 4

        cx, cy = 100.0, 250.0
        half_w, half_h = 18.2 / 2, 400.0 / 2
        expected = sorted(
            [
                (cx - half_w, cy - half_h),
                (cx + half_w, cy - half_h),
                (cx + half_w, cy + half_h),
                (cx - half_w, cy + half_h),
            ]
        )
        for corner, target in zip(sorted(corners), expected, strict=True):
            assert corner == pytest.approx(target, abs=0.01)

    def test_dado_tbone_x_propagates(self):
        spec = DogboneSpec(style="t-bone_x", diameter_mm=3.175)
        ast = self._make_dado_ast(dogbone=spec)
        intents = ast_to_removal_intents(ast)
        planner_input = removal_intents_to_planner_input(intents)

        db = planner_input.dogbones[0]
        assert db.style == "t-bone_x"
        assert db.tool_diameter_mm == 3.175


class TestNotchDogboneThroughPipeline:
    @pytest.mark.parametrize("edge", [Edge.BOTTOM, Edge.RIGHT, Edge.TOP, Edge.LEFT])
    def test_assembly_relief_reference_is_inside_the_notch_cutout(self, edge):
        from layout_ast.compositional import CompositionalLayoutAST

        sheet = Sheet(width_mm=500, height_mm=500, thickness_mm=18, margin_mm=0)
        resolver = LayoutResolver(CompositionalLayoutAST(sheet=sheet))
        panel = PanelSpec("notched", 200, 300, 18, notches=(NotchSpec(edge, 30, 40, 20, dogbone=DogboneSpec()),))
        items = resolver._panels_to_items([(panel, 10, 10)], show_labels=False, show_edge_colors=False)
        intents = ast_to_removal_intents(LayoutAST(sheet=sheet, items=tuple(items)))
        relief = next(i for i in intents if i.dogbone_corners is not None)
        assert relief.dogbone_reference_point == relief.bounds.center
        planner = removal_intents_to_planner_input(intents)
        assert planner.dogbones[0].reference_point == relief.bounds.center

    @pytest.mark.parametrize("columns", [2, 3])
    def test_cubby_back_grooves_and_perimeter_reliefs_are_compatible(self, columns):
        from core.geometry import polygon_region
        from pml.yaml_parser import parse_pml_yaml
        from resolution.layout_resolver import resolve_layout_multi
        from validation import check_overlap

        sheets = resolve_layout_multi(
            parse_pml_yaml(f"""Sheet:
  physical_width: 600mm
  physical_height: 600mm
  thickness: 18mm
  margin: 10mm
children:
  - Assembly:
      type: cubby
      width: 240mm
      depth: 60mm
      height: 180mm
      thickness: 18mm
      grid: [{columns}, 2]
      perimeter_joinery: finger
      internal_joinery: half_lap
      finger_width: 15mm
      clearance: 0.12mm
      layout_gap: 10mm
      back:
        joinery: captured
        receiving: a
        dado_depth: 9mm
        inset: 0mm
      back_thickness: 18mm
      back_inset: 12mm
""")
        )
        for sheet in sheets:
            intents = ast_to_removal_intents(sheet)
            assert check_overlap(intents).is_valid()
            for intent in intents:
                if intent.hint_type == "profile":
                    region = polygon_region(intent.shape_geometry, intent.bounds.center)
                    assert region is not None and region.is_valid

    @pytest.mark.parametrize(
        "cap, span, wall_height",
        [
            ("finger", (150, 100), 80),
            ("{joinery: captured, receiving: a, dado_depth: 3mm, inset: 6mm}", (144, 94), 80),
            ("{joinery: dado, receiving: a, dado_depth: 3mm, inset: 6mm}", (144, 94), 80),
            ("{joinery: captured, receiving: b, dado_depth: 3mm, inset: 0mm}", (150, 100), 74),
        ],
    )
    def test_box_caps_resolve_to_fitting_profiles_without_overlapping_reliefs(self, cap, span, wall_height):
        from pml.yaml_parser import parse_pml_yaml
        from resolution.layout_resolver import resolve_layout
        from validation import check_overlap

        ast = resolve_layout(
            parse_pml_yaml(f"""Sheet:
  physical_width: 600mm
  physical_height: 400mm
  thickness: 6mm
  margin: 10mm
children:
  - Assembly:
      type: box
      width: 150mm
      depth: 100mm
      height: 80mm
      thickness: 6mm
      joinery: finger
      finger_width: 12mm
      clearance: 0.12mm
      layout_gap: 10mm
      top: {cap}
      bottom: {cap}
""")
        )
        intents = ast_to_removal_intents(ast)
        profiles = [i for i in intents if i.hint_type == "profile"]
        assert len(profiles) == 6
        for profile in profiles:
            if any(f"assembly_{name}_" in profile.region_id for name in ("bottom", "top")):
                assert (profile.bounds.width, profile.bounds.height) == pytest.approx(span)
            else:
                assert profile.bounds.height == pytest.approx(wall_height)
        assert check_overlap(intents).is_valid()

    def test_small_finger_box_has_full_size_sides_and_separate_notch_reliefs(self):
        from pml.yaml_parser import parse_pml_yaml
        from resolution.layout_resolver import resolve_layout
        from validation import check_overlap

        ast = resolve_layout(
            parse_pml_yaml("""Sheet:
  physical_width: 160mm
  physical_height: 140mm
  thickness: 18mm
  margin: 10mm
children:
  - Assembly:
      type: box
      width: 55mm
      depth: 50mm
      height: 40mm
      thickness: 18mm
      joinery: finger
      finger_width: 12mm
      clearance: 0.2mm
      layout_gap: 10mm
      top: none
      bottom: none
""")
        )
        intents = ast_to_removal_intents(ast)
        sides = [i for i in intents if i.hint_type == "profile" and "_side_" in i.region_id]
        assert len(sides) == 2
        for side in sides:
            assert side.bounds.width == pytest.approx(50)
            assert side.bounds.height == pytest.approx(40)
        assert check_overlap(intents).is_valid()
        planner_input = removal_intents_to_planner_input(intents)
        assert len(planner_input.dogbones) == 12
        assert all(d.depth_mm == 18 for d in planner_input.dogbones)

    @pytest.mark.parametrize("notch_depth", [6.0, 30.0, 144.0])
    def test_assembly_notch_dogbone_cuts_through_stock(self, notch_depth):
        from layout_ast.compositional import CompositionalLayoutAST

        sheet = Sheet(width_mm=500, height_mm=500, thickness_mm=18, margin_mm=0.0)
        resolver = LayoutResolver(CompositionalLayoutAST(sheet=sheet))
        panel = PanelSpec(
            name="notched",
            width_mm=200,
            height_mm=400,
            thickness_mm=18,
            notches=(NotchSpec(Edge.BOTTOM, 50, 18.2, notch_depth, dogbone=DogboneSpec()),),
        )
        items = resolver._panels_to_items(
            [(panel, 10.0, 10.0)],
            show_labels=False,
            show_edge_colors=False,
        )

        intents = ast_to_removal_intents(LayoutAST(sheet=sheet, items=tuple(items)))
        planner_input = removal_intents_to_planner_input(intents)

        assert len(planner_input.dogbones) == 1
        assert planner_input.dogbones[0].depth_mm == 18.0
        assert planner_input.dogbones[0].corners == ((60.0, 10.0 + notch_depth), (78.2, 10.0 + notch_depth))

    def _make_notch_ast(self, dogbone: DogboneSpec | None = None) -> LayoutAST:
        corners = ((10.0, 5.0), (20.0, 5.0))
        ref = (15.0, 25.0)
        return LayoutAST(
            sheet=Sheet(width_mm=500, height_mm=500, thickness_mm=18, margin_mm=0.0),
            items=(
                Item(
                    kind="shape",
                    type="Rect",
                    geometry=Geometry(data={"w_mm": 10.0, "h_mm": 5.0}),
                    placement=Placement(center_xy_mm=(15.0, 2.5)),
                    feature=Feature(
                        type="pocket",
                        depth_mm=5.0,
                        dogbone=dogbone,
                        dogbone_corners=corners,
                        dogbone_reference_point=ref,
                    ),
                    shape_id="notch_pocket",
                ),
            ),
        )

    def test_notch_dogbone_generates_2_corners(self):
        ast = self._make_notch_ast(dogbone=DogboneSpec())
        intents = ast_to_removal_intents(ast)
        planner_input = removal_intents_to_planner_input(intents)

        assert len(planner_input.dogbones) == 1
        db = planner_input.dogbones[0]
        assert len(db.corners) == 2
        assert db.reference_point == (15.0, 25.0)
        assert db.depth_mm == 5.0

    def test_notch_dogbone_reference_point_used(self):
        ast = self._make_notch_ast(dogbone=DogboneSpec())
        intents = ast_to_removal_intents(ast)
        planner_input = removal_intents_to_planner_input(intents)

        db = planner_input.dogbones[0]
        assert db.reference_point is not None
        assert db.reference_point == (15.0, 25.0)


class TestDogboneReferencePointNone:
    def test_4_corner_rect_no_reference_point(self):
        ast = LayoutAST(
            sheet=Sheet(width_mm=500, height_mm=500, thickness_mm=18, margin_mm=0.0),
            items=(
                Item(
                    kind="shape",
                    type="Rect",
                    geometry=Geometry(data={"w_mm": 18.2, "h_mm": 400.0}),
                    placement=Placement(center_xy_mm=(100.0, 250.0)),
                    feature=Feature(type="pocket", depth_mm=9.0, dogbone=DogboneSpec()),
                    shape_id="rect_pocket",
                ),
            ),
        )
        intents = ast_to_removal_intents(ast)
        planner_input = removal_intents_to_planner_input(intents)

        db = planner_input.dogbones[0]
        assert db.reference_point is None
        assert len(db.corners) == 4


class TestDogboneSuppressEndToEnd:
    def test_dogbone_false_suppresses_bottom_only(self):
        pml_text = """\
Sheet:
  width: 600mm
  height: 400mm
  thickness: 6mm
  margin: 0mm
children:
- Assembly:
    type: box
    width: 200mm
    depth: 150mm
    height: 100mm
    thickness: 6mm
    joinery: captured
    bottom:
      joinery: captured
      dogbone: false
    top: none
"""
        ast = parse_pml(pml_text)
        intents = ast_to_removal_intents(ast)
        planner_input = removal_intents_to_planner_input(intents)
        bottom_dogbones = [db for db in planner_input.dogbones if "bottom" in db.pocket_id]
        side_dogbones = [db for db in planner_input.dogbones if "bottom" not in db.pocket_id]
        assert len(bottom_dogbones) == 0
        assert len(side_dogbones) > 0

    def test_dogbone_default_pml_produces_dogbone_ops(self):
        pml_text = """\
Sheet:
  width: 600mm
  height: 400mm
  thickness: 6mm
  margin: 0mm
children:
- Assembly:
    type: box
    width: 200mm
    depth: 150mm
    height: 100mm
    thickness: 6mm
    joinery: captured
    top: none
"""
        ast = parse_pml(pml_text)
        intents = ast_to_removal_intents(ast)
        planner_input = removal_intents_to_planner_input(intents)
        assert len(planner_input.dogbones) > 0
