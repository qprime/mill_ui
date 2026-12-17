from __future__ import annotations

import pytest

from adapters.ast_to_removal import ast_to_removal_intents
from pml.yaml_parser import parse_pml_yaml
from resolution.layout_resolver import ResolutionAssertionError, resolve_layout, resolve_layout_multi
from validation.removal_checks import check_working_area_bounds


def _small_box(gap: str | None = None) -> str:
    option = f", layout_gap: {gap}" if gap is not None else ""
    return f"""\
Sheet:
  width: 800mm
  height: 600mm
  thickness: 6mm
  margin: 10mm
  material: mdf
children:
- Assembly: {{type: box, width: 200mm, depth: 150mm, height: 100mm, thickness: 6mm,
             joinery: finger, finger_width: 12mm, clearance: 0.15mm, bottom: captured,
             top: none, show_labels: true{option}}}
"""


LARGE_BOX_PML = """\
Sheet:
  width: 500mm
  height: 500mm
  thickness: 6mm
  margin: 10mm
  material: mdf
children:
- Assembly:
    type: box
    width: 400mm
    depth: 300mm
    height: 200mm
    thickness: 6mm
    joinery: finger
    finger_width: 12mm
    clearance: 0.15mm
    bottom: captured
    top: none
    show_labels: true
"""

MIXED_CONTENT_OVERFLOW_PML = """\
Sheet:
  width: 500mm
  height: 500mm
  thickness: 6mm
  margin: 10mm
  material: mdf
children:
- Rect:
    feature: {type: pocket, depth: 3mm}
- Assembly:
    type: box
    width: 400mm
    depth: 300mm
    height: 200mm
    thickness: 6mm
    joinery: finger
    finger_width: 12mm
    clearance: 0.15mm
    bottom: captured
    top: none
"""


class TestResolveLayoutMulti:
    def test_carcass_partitions_are_rejected_instead_of_omitted(self):
        pml = """Sheet:
  width: 1220mm
  height: 1220mm
  thickness: 18mm
children:
- Assembly:
    type: carcass
    width: 500mm
    depth: 300mm
    height: 600mm
    thickness: 18mm
    vertical_partitions: 2
    fixed_shelves: 3
"""
        with pytest.raises(ResolutionAssertionError, match="vertical_partitions is not implemented; got 2"):
            resolve_layout_multi(parse_pml_yaml(pml))

    @pytest.mark.parametrize(
        "assembly",
        [
            """type: carcass
    width: 500mm
    depth: 300mm
    height: 600mm
    thickness: 18mm
    fixed_shelves: 2
    shelf_joinery: dado
    back: none""",
            """type: cubby
    width: 900mm
    depth: 300mm
    height: 600mm
    thickness: 18mm
    grid: [3, 2]
    perimeter_joinery: finger
    internal_joinery: half_lap
    back: captured
    back_thickness: 18mm""",
        ],
        ids=["single_sheet_shelves", "multiple_sheet_dividers"],
    )
    def test_packed_profiles_stay_on_sheet_with_clearance(self, assembly):
        pml = f"""Sheet:
  physical_width: 1220mm
  physical_height: 1220mm
  thickness: 18mm
  margin: 10mm
children:
- Assembly:
    {assembly}
"""
        results = resolve_layout_multi(parse_pml_yaml(pml))

        assert results
        for ast in results:
            profiles = [intent for intent in ast_to_removal_intents(ast) if intent.hint_type == "profile"]
            assert profiles
            bounds_result = check_working_area_bounds(
                profiles, ast.sheet.working_width_mm, ast.sheet.working_height_mm, tool_radius_mm=3.175
            )
            assert not bounds_result.errors
            for index, a in enumerate(profiles):
                for b in profiles[index + 1 :]:
                    assert (
                        a.bounds.x_max <= b.bounds.x_min
                        or b.bounds.x_max <= a.bounds.x_min
                        or a.bounds.y_max <= b.bounds.y_min
                        or b.bounds.y_max <= a.bounds.y_min
                    )

    def test_single_sheet_unchanged(self):
        comp_ast = parse_pml_yaml(_small_box())
        results = resolve_layout_multi(comp_ast)
        assert len(results) == 1
        single = resolve_layout(comp_ast)
        assert results[0] == single

    def test_multiple_assemblies_on_one_sheet_are_preserved(self):
        from dataclasses import replace

        from layout_ast.compositional import Panel

        ast = parse_pml_yaml(_small_box())
        assert ast.root is not None
        node = ast.root.children[0]
        single = resolve_layout_multi(ast)[0]
        double = resolve_layout_multi(replace(ast, root=Panel(children=(node, node))))[0]

        assert len(double.items) == 2 * len(single.items)

    def test_large_box_profiles_are_complete_and_unique_across_sheets(self):
        # The captured bottom reaches halfway through the two 6 mm walls.
        expected = {
            "BOTTOM": (394, 294),
            "FRONT": (400, 200),
            "BACK": (400, 200),
            "LEFT SIDE": (300, 200),
            "RIGHT SIDE": (300, 200),
        }
        sheets = resolve_layout_multi(parse_pml_yaml(LARGE_BOX_PML))
        assert len(sheets) > 1
        for sheet in sheets:
            assert (sheet.sheet.width_mm, sheet.sheet.height_mm, sheet.sheet.thickness_mm) == (500, 500, 6)
            ids = [item.shape_id for item in sheet.items if item.shape_id]
            assert len(ids) == len(set(ids))
            for item in sheet.items:
                if not item.feature or item.feature.type != "profile":
                    continue
                assert item.label in expected, f"Unexpected or duplicate panel {item.label}"
                assert item.geometry is not None
                xs, ys = zip(*item.geometry.data["points"], strict=True)
                assert (max(xs) - min(xs), max(ys) - min(ys)) == pytest.approx(expected.pop(item.label))
        assert not expected, f"Missing panels {list(expected)}"

    def test_non_assembly_pml_unchanged(self):
        pml = """\
Sheet:
  width: 400mm
  height: 400mm
  thickness: 6mm
  margin: 10mm
  material: mdf
children:
- Rect:
    feature: {type: pocket, depth: 3mm}
"""
        comp_ast = parse_pml_yaml(pml)
        results = resolve_layout_multi(comp_ast)
        assert len(results) == 1

    def test_resolve_layout_raises_on_multi_sheet(self):
        comp_ast = parse_pml_yaml(LARGE_BOX_PML)
        with pytest.raises(ResolutionAssertionError, match="Use resolve_layout_multi"):
            resolve_layout(comp_ast)

    def test_mixed_content_single_sheet_ok(self):
        pml = """\
Sheet:
  width: 800mm
  height: 600mm
  thickness: 6mm
  margin: 10mm
  material: mdf
children:
- Rect:
    feature: {type: pocket, depth: 3mm}
- Assembly:
    type: box
    width: 200mm
    depth: 150mm
    height: 100mm
    thickness: 6mm
    joinery: finger
    finger_width: 12mm
    clearance: 0.15mm
    bottom: captured
    top: none
"""
        comp_ast = parse_pml_yaml(pml)
        results = resolve_layout_multi(comp_ast)
        assert len(results) == 1
        has_pocket = any(item.feature and item.feature.type == "pocket" for item in results[0].items)
        has_profile = any(item.feature and item.feature.type == "profile" for item in results[0].items)
        assert has_pocket
        assert has_profile

    def test_mixed_content_multi_sheet_error(self):
        comp_ast = parse_pml_yaml(MIXED_CONTENT_OVERFLOW_PML)
        with pytest.raises(ResolutionAssertionError, match="non-assembly items"):
            resolve_layout_multi(comp_ast)


@pytest.mark.parametrize("gap", ["auto", "10mm", "0mm"])
def test_layout_gap_round_trip_and_geometry_context(gap):
    from layout_ast.compositional import AssemblyDecl
    from layout_ast.layout import MachiningClearance
    from pml.yaml_formatter import format_pml_yaml

    parsed = parse_pml_yaml(_small_box(gap))
    assert parsed.root is not None
    (box,) = parsed.root.children
    assert isinstance(box, AssemblyDecl)
    assert box.layout_gap_mm == {"0mm": 0, "10mm": 10, "auto": "auto"}[gap]
    assert parse_pml_yaml(format_pml_yaml(parsed)) == parsed
    if gap == "auto":
        with pytest.raises(ResolutionAssertionError, match="requires an actual selected"):
            resolve_layout_multi(parsed)
        for diameter in (3.175, 6.35):
            asts = resolve_layout_multi(parsed, machining_clearance=MachiningClearance(diameter))
            assert all(a.config["layout_gaps"] == [{"policy": "auto", "gap_mm": diameter}] for a in asts)
            assert all(intent.part_id is not None for a in asts for intent in ast_to_removal_intents(a))
    else:
        assert resolve_layout_multi(parsed)
