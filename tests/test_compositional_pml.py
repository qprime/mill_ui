from __future__ import annotations

from pathlib import Path

import pytest

from adapters.ast_to_removal import ast_to_removal_intents
from layout_ast.compositional import (
    Panel,
    Rect,
)
from pml.yaml_formatter import format_node, format_pml_yaml
from pml.yaml_parser import PMLParseError, parse_node, parse_pml_yaml
from resolution.layout_resolver import resolve_layout, resolve_layout_multi


def approx_eq(a, b, rel=1e-6):
    if abs(b) < 1e-9:
        return abs(a - b) < 1e-9
    return abs(a - b) / abs(b) < rel


def test_simple_rect():
    pml = """
Sheet:
  width: 400mm
  height: 600mm
  thickness: 19mm

children:
  - Rect:
      id: outer
      children:
        - Profile:
            side: outside
            depth: through
"""
    ast = parse_pml_yaml(pml)
    assert ast.sheet.width_mm == 400.0
    assert ast.sheet.height_mm == 600.0
    assert ast.sheet.thickness_mm == 19.0

    assert isinstance(ast.root, Panel)
    assert len(ast.root.children) == 1
    rect = ast.root.children[0]
    assert isinstance(rect, Rect)
    assert rect.id == "outer"


def test_rect_with_inset():
    pml = """
Sheet:
  width: 400mm
  height: 600mm
  thickness: 19mm

children:
  - Inset:
      distance: 25mm
      children:
        - Rect:
            id: panel
            feature:
              type: pocket
              depth: 6mm
"""
    ast = parse_pml_yaml(pml)
    flat = resolve_layout(ast)

    assert len(flat.items) == 1
    item = flat.items[0]

    assert item.geometry is not None
    assert item.geometry.data["w_mm"] == 350.0
    assert item.geometry.data["h_mm"] == 550.0


def test_frame_with_pocket():
    pml = """
Sheet:
  width: 400mm
  height: 600mm
  thickness: 19mm

children:
  - Rect:
      id: outer
      feature:
        type: profile
        side: outside
        depth: through
      children:
        - Frame:
            width: 50mm
            children:
              - Rect:
                  id: inner
                  feature:
                    type: pocket
                    depth: 6mm
"""
    ast = parse_pml_yaml(pml)
    flat = resolve_layout(ast)

    assert len(flat.items) == 2

    outer = flat.items[0]
    assert outer.shape_id == "outer"
    assert outer.geometry is not None
    assert outer.geometry.data["w_mm"] == 400.0
    assert outer.feature is not None
    assert outer.feature.type == "profile"

    inner = flat.items[1]
    assert inner.shape_id == "inner"
    assert inner.feature is not None
    assert inner.feature.type == "pocket"

    assert inner.geometry is not None
    assert inner.geometry.data["w_mm"] == 300.0
    assert inner.geometry.data["h_mm"] == 500.0


def test_grid_with_pockets():
    pml = """
Sheet:
  width: 400mm
  height: 400mm
  thickness: 19mm

children:
  - Grid:
      rows: 2
      cols: 2
      gap: 10mm
      children:
        - Cell:
            children:
              - Rect:
                  feature:
                    type: pocket
                    depth: 5mm
"""
    ast = parse_pml_yaml(pml)
    flat = resolve_layout(ast)

    assert len(flat.items) == 4

    for item in flat.items:
        assert item.feature is not None
        assert item.feature.type == "pocket"

        assert item.geometry is not None
        assert approx_eq(item.geometry.data["w_mm"], 195.0)
        assert approx_eq(item.geometry.data["h_mm"], 195.0)


def test_component_definition_and_use():
    pml = """
Sheet:
  width: 400mm
  height: 600mm
  thickness: 19mm

components:
  SimplePanel:
    body:
      - Rect:
          id: panel
          feature:
            type: pocket
            depth: 6mm

children:
  - UseComponent:
      name: SimplePanel
"""
    ast = parse_pml_yaml(pml)

    assert "SimplePanel" in ast.components
    comp_def = ast.components["SimplePanel"]
    assert comp_def.name == "SimplePanel"

    flat = resolve_layout(ast)
    assert len(flat.items) == 1
    assert flat.items[0].shape_id == "panel"


def _parameterized_component_pml():
    return """
Sheet: {width: 400mm, height: 300mm, thickness: 19mm}
components:
  door:
    params: {inset: 20mm, depth: 3mm, count: 2, label: default}
    body:
      Inset:
        distance: ${inset}
        children:
          - SplitVertical:
              count: ${count}
              gap: 10mm
              children:
                - Rect:
                    label: panel_${label}
                    feature: {type: pocket, depth: '${depth}'}
children:
  - SplitHorizontal:
      count: 2
      gap: 20mm
      children:
        - UseComponent: {name: door}
        - UseComponent:
            name: door
            args: {inset: 30, depth: 6mm, count: 3, label: custom}
"""


def test_component_parameters_bind_independently_before_dimension_parsing():
    ast = parse_pml_yaml(_parameterized_component_pml())
    flat = resolve_layout(ast)
    assert len(flat.items) == 5
    depths, widths, heights = [], [], []
    for item in flat.items:
        assert item.feature is not None and item.geometry is not None
        depths.append(item.feature.depth_mm)
        widths.append(item.geometry.data["w_mm"])
        heights.append(item.geometry.data["h_mm"])
    assert depths == [3, 3, 6, 6, 6]
    assert widths == pytest.approx([175, 175, 320 / 3, 320 / 3, 320 / 3])
    assert heights == [100, 100, 80, 80, 80]
    assert [item.label for item in flat.items] == ["panel_default"] * 2 + ["panel_custom"] * 3
    intents = ast_to_removal_intents(flat)
    assert len(intents) == 5
    assert [-intent.depth_profile.z_bottom for intent in intents] == [3, 3, 6, 6, 6]
    assert resolve_layout(ast) == flat


def test_component_parameter_references_and_overrides_survive_round_trip():
    ast = parse_pml_yaml(_parameterized_component_pml())
    formatted = format_pml_yaml(ast)
    assert "${inset}" in formatted and "${depth}" in formatted
    assert "UseComponent:" in formatted and "custom" in formatted
    reparsed = parse_pml_yaml(formatted)
    assert reparsed == ast
    assert resolve_layout(reparsed) == resolve_layout(ast)
    assert format_pml_yaml(reparsed) == formatted


@pytest.mark.parametrize(
    "original,replacement,error",
    [
        ("distance: ${inset}", "distance: ${missing}", "Unknown component parameter.*missing"),
        ("distance: ${inset}", "distance: ${inset + 1}", "Invalid component parameter reference"),
        ("inset: 30,", "inset_typo: 30,", "Unknown arguments.*inset_typo"),
        ("depth: 6mm,", "depth: invalid,", "door.*invalid bound values"),
        ("count: 3,", "count: [2, 3],", "count.*must be a scalar"),
        ("inset: 30,", "inset: '${inset}',", "inset.*concrete value"),
    ],
)
def test_invalid_component_bindings_fail_explicitly(original, replacement, error):
    source = _parameterized_component_pml().replace(original, replacement)
    with pytest.raises(PMLParseError, match=error):
        parse_pml_yaml(source)


def test_nested_components_forward_parameters_without_cross_instance_leaks():
    source = """
Sheet: {width: 200mm, height: 100mm, thickness: 19mm}
components:
  outer:
    params: {depth: 3mm}
    body:
      - UseComponent: {name: inner, args: {depth: '${depth}'}}
  inner:
    params: {depth: 2mm}
    body:
      Pocket: {depth: '${depth}'}
children:
  - SplitVertical:
      count: 3
      gap: 10mm
      children:
        - UseComponent: {name: outer, args: {depth: 5}}
        - UseComponent: {name: inner}
        - UseComponent: {name: outer}
"""
    ast = parse_pml_yaml(source)
    intents = ast_to_removal_intents(resolve_layout(ast))
    assert [-intent.depth_profile.z_bottom for intent in intents] == [5, 2, 3]
    assert parse_pml_yaml(format_pml_yaml(ast)) == ast


@pytest.mark.parametrize("name", ["loop", "missing"])
def test_component_cycles_and_unknown_names_fail_before_resolution(name):
    source = f"""
Sheet: {{width: 200mm, height: 100mm, thickness: 19mm}}
components:
  loop:
    body:
      UseComponent: {{name: {name}}}
children:
  - UseComponent: {{name: loop}}
"""
    with pytest.raises(PMLParseError, match=r"Recursive component use|Unknown component"):
        parse_pml_yaml(source)


def test_component_string_values_cannot_inject_yaml_nodes():
    source = _parameterized_component_pml().replace("label: custom", 'label: "custom\\nchildren: []"')
    ast = parse_pml_yaml(source)
    flat = resolve_layout(ast)
    assert len(flat.items) == 5
    assert flat.items[-1].label == "panel_custom\nchildren: []"
    assert parse_pml_yaml(format_pml_yaml(ast)) == ast


def test_parameterized_component_assembly_retains_multi_sheet_partitioning():
    source = """
Sheet: {width: 150mm, height: 150mm, thickness: 10mm}
components:
  box:
    params: {height: 120mm, labels: false}
    body:
      Assembly:
        type: box
        width: 100mm
        depth: 100mm
        height: ${height}
        thickness: 10mm
        joinery: butt
        top: none
        bottom: none
        show_labels: ${labels}
children:
  - UseComponent: {name: box}
"""
    sheets = resolve_layout_multi(parse_pml_yaml(source))
    assert len(sheets) == 4
    for sheet in sheets:
        intents = ast_to_removal_intents(sheet)
        assert len(intents) == 1
        assert intents[0].bounds.height == 120


def test_component_tab_heights_reach_removal_constraints():
    source = """
Sheet: {width: 400mm, height: 300mm, thickness: 19mm}
components:
  outline:
    params: {tab_height: 3mm, side: outside}
    body:
      Rect:
        children:
          - Profile:
              side: ${side}
              depth: through
              tab_count: 4
              tab_height: ${tab_height}
children:
  - SplitVertical:
      count: 2
      gap: 20mm
      children:
        - UseComponent: {name: outline}
        - UseComponent: {name: outline, args: {tab_height: 4}}
"""
    ast = parse_pml_yaml(source)
    intents = ast_to_removal_intents(resolve_layout(ast))
    assert len(intents) == 2
    for intent, height in zip(intents, (3, 4), strict=True):
        assert intent.side == "outside"
        assert intent.depth_profile.z_bottom == -19
        assert intent.constraints.tabs is not None
        assert intent.constraints.tabs.count == 4
        assert intent.constraints.tabs.height_mm == height
        assert intent.bounds.width == 190
    assert parse_pml_yaml(format_pml_yaml(ast)) == ast


def test_bound_component_preserves_its_parent_shape_domain():
    source = """
Sheet: {width: 400mm, height: 300mm, thickness: 19mm}
components:
  recess:
    params: {depth: 3mm}
    body:
      Pocket: {depth: '${depth}'}
children:
  - Circle:
      diameter: 100mm
      children:
        - UseComponent: {name: recess}
"""
    intents = ast_to_removal_intents(resolve_layout(parse_pml_yaml(source)))
    assert len(intents) == 1
    assert intents[0].shape == "Polygon"
    assert intents[0].bounds.width == pytest.approx(100)
    assert intents[0].bounds.height == pytest.approx(100)
    assert intents[0].depth_profile.z_bottom == -3


@pytest.mark.parametrize("shape", ["Rect", "Circle", "RoundedRect"])
@pytest.mark.parametrize("body_list", [False, True])
def test_component_edge_treatment_matches_a_direct_child(shape, body_list):
    from io import StringIO

    from ruamel.yaml import YAML

    source = f"""Sheet: {{width: 400, height: 400, thickness: 19}}
components:
  allowance:
    params: {{rough: 1mm}}
    body:
      Edge: {{treatment: allowance, rough_allowance: '${{rough}}', finish_allowance: 0.5mm}}
  nested:
    body:
      UseComponent: {{name: allowance}}
children:
- Inset:
    distance: 30
    children:
    - {shape}:
        {"radius: 15" if shape == "RoundedRect" else ""}
        feature: {{type: profile, depth: through, side: outside}}
        children:
        - Edge: {{treatment: allowance, rough_allowance: 1mm, finish_allowance: 0.5mm}}
"""
    direct = parse_pml_yaml(source)
    yaml = YAML()
    data = yaml.load(source)
    if body_list:
        data["components"]["allowance"]["body"] = [data["components"]["allowance"]["body"]]
    data["children"][0]["Inset"]["children"][0][shape]["children"] = [{"UseComponent": {"name": "nested"}}]
    stream = StringIO()
    yaml.dump(data, stream)
    component = parse_pml_yaml(stream.getvalue())

    expected = ast_to_removal_intents(resolve_layout(direct))
    actual = ast_to_removal_intents(resolve_layout(component))

    assert actual == expected
    treatment = actual[0].constraints.edge_treatment
    assert treatment is not None
    assert treatment.rough_allowance_mm == 1
    assert treatment.finish_allowance_mm == 0.5
    assert parse_pml_yaml(format_pml_yaml(component)) == component


@pytest.mark.parametrize("layout", ["Grid: {rows: 1, cols: 2}", "Split: {rows: 1, cols: 2}"])
def test_component_cells_keep_parent_layout_insets(layout):
    from io import StringIO

    from ruamel.yaml import YAML

    yaml = YAML()
    manager = yaml.load(layout)
    manager[next(iter(manager))]["children"] = [{"UseComponent": {"name": "cell"}}]
    data = {
        "Sheet": {"width": 400, "height": 300, "thickness": 19},
        "components": {"cell": {"body": {"Cell": {"inset": 10, "children": [{"Pocket": {"depth": 3}}]}}}},
        "children": [manager],
    }
    stream = StringIO()
    yaml.dump(data, stream)

    intents = ast_to_removal_intents(resolve_layout(parse_pml_yaml(stream.getvalue())))

    assert len(intents) == 2
    assert [(intent.bounds.width, intent.bounds.height) for intent in intents] == [(180, 280), (180, 280)]


@pytest.mark.parametrize("field", ["args", "params"])
def test_component_binding_requires_parameter_mappings(field):
    source = _parameterized_component_pml()
    if field == "args":
        source = source.replace("args: {inset: 30, depth: 6mm, count: 3, label: custom}", "args: [3, 4]")
    else:
        source = source.replace("params: {inset: 20mm, depth: 3mm, count: 2, label: default}", "params: [3, 4]")
    with pytest.raises(PMLParseError, match=f"{field} must be a mapping"):
        parse_pml_yaml(source)


def test_place_with_components():
    pml = """
Sheet:
  width: 1000mm
  height: 1000mm
  thickness: 19mm

components:
  Panel:
    body:
      - Rect:
          id: outer
          feature:
            type: profile
            side: outside
            depth: through

children:
  - Place:
      layout:
        Grid:
          rows: 2
          cols: 2
          gap: 50mm
      children:
        - UseComponent:
            name: Panel
        - UseComponent:
            name: Panel
        - UseComponent:
            name: Panel
        - UseComponent:
            name: Panel
"""
    ast = parse_pml_yaml(pml)
    flat = resolve_layout(ast)

    assert len(flat.items) == 4

    first = flat.items[0]

    assert first.geometry is not None
    assert approx_eq(first.geometry.data["w_mm"], 475.0)


def test_acceptance_stage12_gold_exemplar():
    pml = """
Sheet:
  width: 1200mm
  height: 1200mm
  thickness: 19mm

project: acceptance_test_grid_panels

components:
  GridPanel:
    body:
      - Rect:
          id: panel_outer
          feature:
            type: profile
            side: outside
            depth: through
          children:
            - Frame:
                width: 40mm
                children:
                  - Grid:
                      rows: 2
                      cols: 2
                      gap: 10mm
                      children:
                        - Cell:
                            children:
                              - Rect:
                                  id: cell_rect
                                  feature:
                                    type: pocket
                                    depth: 5mm

children:
  - Place:
      layout:
        Grid:
          rows: 2
          cols: 2
          gap: 100mm
      children:
        - UseComponent:
            name: GridPanel
        - UseComponent:
            name: GridPanel
        - UseComponent:
            name: GridPanel
        - UseComponent:
            name: GridPanel
"""

    ast = parse_pml_yaml(pml)

    assert ast.sheet.width_mm == 1200
    assert ast.sheet.height_mm == 1200
    assert ast.sheet.thickness_mm == 19
    assert ast.project == "acceptance_test_grid_panels"
    assert "GridPanel" in ast.components

    flat = resolve_layout(ast)

    assert len(flat.items) == 20

    profile_items = [item for item in flat.items if item.feature and item.feature.type == "profile"]
    pocket_items = [item for item in flat.items if item.feature and item.feature.type == "pocket"]

    assert len(profile_items) == 4

    assert len(pocket_items) == 16

    assert flat.sheet.width_mm == 1200
    assert flat.sheet.height_mm == 1200
    assert flat.project == "acceptance_test_grid_panels"

    first_outer = flat.items[0]
    assert first_outer.shape_id == "panel_outer"
    assert first_outer.geometry is not None
    assert approx_eq(first_outer.geometry.data["w_mm"], 550.0)
    assert approx_eq(first_outer.geometry.data["h_mm"], 550.0)

    first_pocket = pocket_items[0]
    assert first_pocket.geometry is not None
    assert approx_eq(first_pocket.geometry.data["w_mm"], 230.0)
    assert approx_eq(first_pocket.geometry.data["h_mm"], 230.0)


def test_roundtrip_preserves_semantics():
    original_pml = """
Sheet:
  width: 400mm
  height: 600mm
  thickness: 19mm

project: test_roundtrip

components:
  TestPanel:
    body:
      - Rect:
          id: outer
          feature:
            type: profile
            side: outside
            depth: through
          children:
            - Frame:
                width: 50mm
                children:
                  - Rect:
                      id: inner
                      feature:
                        type: pocket
                        depth: 6mm

children:
  - Place:
      layout:
        Grid:
          rows: 2
          cols: 2
          gap: 20mm
      children:
        - UseComponent:
            name: TestPanel
        - UseComponent:
            name: TestPanel
        - UseComponent:
            name: TestPanel
        - UseComponent:
            name: TestPanel
"""

    ast1 = parse_pml_yaml(original_pml)

    canonical_pml = format_pml_yaml(ast1)

    ast2 = parse_pml_yaml(canonical_pml)

    flat1 = resolve_layout(ast1)
    flat2 = resolve_layout(ast2)

    assert len(flat1.items) == len(flat2.items)

    types1 = [item.feature.type if item.feature else None for item in flat1.items]
    types2 = [item.feature.type if item.feature else None for item in flat2.items]
    assert types1 == types2


def test_error_handling_unknown_keyword():
    pml = """
Sheet:
  width: 400mm
  height: 600mm
  thickness: 19mm

children:
  - UnknownNode:
      value: 123
"""
    try:
        parse_pml_yaml(pml)
        raise AssertionError("Expected PMLParseError")
    except PMLParseError:
        pass


def test_formatter_produces_canonical_output():
    pml = """
Sheet:
  width: 1200mm
  height: 1200mm
  thickness: 19mm

project: test_canonical

components:
  Panel:
    body:
      - Rect:
          id: outer
          feature:
            type: profile
            side: outside
            depth: through
          children:
            - Frame:
                width: 40mm
                children:
                  - Grid:
                      rows: 2
                      cols: 2
                      gap: 10mm
                      children:
                        - Cell:
                            children:
                              - Rect:
                                  id: cell_rect
                                  feature:
                                    type: pocket
                                    depth: 5mm

children:
  - Place:
      layout:
        Grid:
          rows: 2
          cols: 2
          gap: 100mm
      children:
        - UseComponent:
            name: Panel
        - UseComponent:
            name: Panel
        - UseComponent:
            name: Panel
        - UseComponent:
            name: Panel
"""

    ast = parse_pml_yaml(pml)
    formatted = format_pml_yaml(ast)

    assert "Sheet:" in formatted
    assert "project:" in formatted
    assert "components:" in formatted

    ast2 = parse_pml_yaml(formatted)
    formatted2 = format_pml_yaml(ast2)
    assert formatted == formatted2


def test_grid_without_explicit_cell():
    pml = """
Sheet:
  width: 400mm
  height: 400mm
  thickness: 19mm

children:
  - Grid:
      rows: 2
      cols: 2
      gap: 0mm
      children:
        - Cell:
            children:
              - Rect:
                  feature:
                    type: pocket
                    depth: 5mm
"""
    ast = parse_pml_yaml(pml)
    flat = resolve_layout(ast)

    assert len(flat.items) == 4


def test_project_optional():
    pml = """
Sheet:
  width: 400mm
  height: 600mm
  thickness: 19mm

children:
  - Rect:
      id: outer
      feature:
        type: profile
        side: outside
        depth: through
"""
    ast = parse_pml_yaml(pml)
    assert ast.project is None

    flat = resolve_layout(ast)
    assert len(flat.items) == 1


def _beam_pml(features_block: str) -> str:
    return f"""
Sheet:
  width: 800mm
  height: 600mm
  thickness: 19mm

children:
  - Beam:
      name: post
      length: 500mm
      width: 76mm
      thickness: 19mm
      layers: 3
{features_block}
"""


def test_beam_carved_design_rejected():
    pml = _beam_pml(
        """      face_features:
        - CarvedDesign:
            x: 100mm
            y: 38mm
            design: rosette
            depth: 3mm
"""
    )

    try:
        parse_pml_yaml(pml)
        raise AssertionError("expected PMLParseError")
    except PMLParseError as exc:
        assert "CarvedDesign" in str(exc)
        assert "face_features[0]" in str(exc)


def test_beam_chamfer_rejected():
    pml = _beam_pml(
        """      edge_features:
        - Chamfer:
            edge: top
            width: 3mm
"""
    )

    try:
        parse_pml_yaml(pml)
        raise AssertionError("expected PMLParseError")
    except PMLParseError as exc:
        assert "Chamfer" in str(exc)


def test_beam_end_cap_rejected_at_its_own_index():
    pml = _beam_pml(
        """      end_features:
        - Tenon:
            end: left
            extension: 38mm
            width: 76mm
            height: 19mm
        - EndCap:
            end: right
            profile: rounded
"""
    )

    try:
        parse_pml_yaml(pml)
        raise AssertionError("expected PMLParseError")
    except PMLParseError as exc:
        assert "EndCap" in str(exc)
        assert "end_features[1]" in str(exc)


def test_beam_supported_features_parse_and_resolve():
    pml = _beam_pml(
        """      face_features:
        - DrillHole:
            x: 100mm
            y: 38mm
            diameter: 10mm
        - SquareMortise:
            x: 250mm
            y: 38mm
            width: 38mm
            height: 50mm
            depth: 19mm
      edge_features:
        - EdgeDado:
            edge: top
            position: 400mm
            width: 19mm
            depth: 9.5mm
        - Rabbet:
            edge: bottom
            width: 12mm
            depth: 6mm
      end_features:
        - Tenon:
            end: left
            extension: 38mm
            width: 76mm
            height: 19mm
        - Tenon:
            end: right
            extension: 38mm
            width: 76mm
            height: 19mm
"""
    )

    flat = resolve_layout(parse_pml_yaml(pml))

    holes = [i for i in flat.items if i.feature and i.feature.type == "hole"]
    pockets = [i for i in flat.items if i.feature and i.feature.type == "pocket"]
    assert len(holes) == 3
    assert len(pockets) == 6


def test_curve_rose_round_trip():
    pml = """
Sheet:
  width: 300mm
  height: 300mm
  thickness: 19mm

children:
  - Rect:
      id: panel
      children:
        - Curve:
            type: rose
            lobes: 4
            depth: 0.3mm
            size: 120mm
            rotation: 22.5
            tolerance: 0.02mm
            min_length: 3mm
"""
    formatted = format_pml_yaml(parse_pml_yaml(pml))

    for key in ("type: rose", "lobes: 4", "size: 120mm", "rotation: 22.5", "tolerance: 0.02mm", "min_length: 3mm"):
        assert key in formatted

    assert format_pml_yaml(parse_pml_yaml(formatted)) == formatted


def test_curve_unknown_type_rejected():
    pml = """
Sheet:
  width: 300mm
  height: 300mm
  thickness: 19mm

children:
  - Rect:
      id: panel
      children:
        - Curve:
            type: hexagram
            depth: 0.3mm
"""
    with pytest.raises(PMLParseError, match="Known types: rose, spirograph, lissajous, superformula, harmonograph"):
        parse_pml_yaml(pml)


def test_curve_rejects_children():
    pml = """
Sheet:
  width: 300mm
  height: 300mm
  thickness: 19mm

children:
  - Curve:
      type: rose
      lobes: 3
      depth: 0.3mm
      children:
        - Pocket: {depth: 2mm}
"""
    with pytest.raises(PMLParseError, match=r"Unknown Curve key.*children.*PM-18"):
        parse_pml_yaml(pml)


_SPIROGRAPH_CURVE = """            type: spirograph
            depth: 0.3mm
            layers:
              - points: 5
                step: 2
                pen: 0.8
"""


def test_curve_spirograph_round_trip():
    pml = _curve_pml(
        """            type: spirograph
            depth: 0.3mm
            size: 120mm
            rotation: 15
            tolerance: 0.02mm
            min_length: 2mm
            max_cut_length: 20000mm
            layers:
              - points: 5
                step: 2
                pen: 0.8
              - points: 6
                step: 1
                mode: outside
                pen: [1.0, 0.7]
                rotation: 10
                depth: 0.5mm
              - points: 7
                step: 3
                pen: {from: 1.2, to: 0.4, count: 9}
                rotation_step: 4
"""
    )
    ast = parse_pml_yaml(pml)
    formatted = format_pml_yaml(ast)

    for key in (
        "type: spirograph",
        "points: 5",
        "step: 2",
        "pen: 0.8",
        "mode: outside",
        "- 0.7",
        "rotation: 10",
        "depth: 0.5mm",
        "from: 1.2",
        "to: 0.4",
        "count: 9",
        "rotation_step: 4",
        "max_cut_length: 20000mm",
        "size: 120mm",
        "rotation: 15",
        "tolerance: 0.02mm",
        "min_length: 2mm",
    ):
        assert key in formatted

    assert parse_pml_yaml(formatted) == ast
    assert format_pml_yaml(parse_pml_yaml(formatted)) == formatted


@pytest.mark.parametrize(
    "removed",
    ["fixed_radius: 60mm", "rolling_radius: 21mm", "pen_offset: 15mm", "revolutions: 3"],
    ids=lambda key: key.split(":")[0],
)
def test_curve_spirograph_rejects_removed_keys(removed: str):
    with pytest.raises(PMLParseError, match=r"Unknown Curve key.*PM-18"):
        parse_pml_yaml(_curve_pml(f"{_SPIROGRAPH_CURVE}            {removed}\n"))


def test_curve_spirograph_rejects_unknown_layer_key():
    pml = _curve_pml(_SPIROGRAPH_CURVE.replace("pen: 0.8", "pen: 0.8\n                lobes: 5"))
    with pytest.raises(PMLParseError, match=r"Unknown spirograph layer key.*lobes"):
        parse_pml_yaml(pml)


def test_curve_spirograph_rejects_partial_pen_sweep():
    pml = _curve_pml(_SPIROGRAPH_CURVE.replace("pen: 0.8", "pen: {from: 1.2, to: 0.4}"))
    with pytest.raises(PMLParseError, match="Missing required key 'count'"):
        parse_pml_yaml(pml)


def test_curve_spirograph_rejects_extra_pen_sweep_key():
    pml = _curve_pml(_SPIROGRAPH_CURVE.replace("pen: 0.8", "pen: {from: 1.2, to: 0.4, count: 9, step: 2}"))
    with pytest.raises(PMLParseError, match=r"Unknown spirograph pen sweep key.*step"):
        parse_pml_yaml(pml)


def test_curve_spirograph_requires_layers():
    pml = _curve_pml(
        """            type: spirograph
            depth: 0.3mm
"""
    )
    with pytest.raises(PMLParseError, match="Missing required key 'layers'"):
        parse_pml_yaml(pml)


@pytest.mark.parametrize(
    ("curve_type", "body"),
    [
        ("rose", "lobes: 5"),
        ("lissajous", "frequency_x: 3\n            frequency_y: 2"),
        ("superformula", "m: 6\n            n1: 0.3\n            n2: 0.4\n            n3: 0.4"),
        (
            "harmonograph",
            "cycles: 10\n            pendulums:\n"
            "              - {axis: x, amplitude: 60mm, frequency: 2}\n"
            "              - {axis: y, amplitude: 60mm, frequency: 3}",
        ),
    ],
    ids=["rose", "lissajous", "superformula", "harmonograph"],
)
def test_curve_rejects_unknown_key(curve_type: str, body: str):
    pml = _curve_pml(
        f"""            type: {curve_type}
            depth: 0.3mm
            {body}
            colour: red
"""
    )
    with pytest.raises(PMLParseError, match=r"Unknown Curve key.*colour.*PM-18"):
        parse_pml_yaml(pml)


def test_curve_lissajous_round_trip():
    pml = """
Sheet:
  width: 300mm
  height: 300mm
  thickness: 19mm

children:
  - Rect:
      id: panel
      children:
        - Curve:
            type: lissajous
            frequency_x: 5
            frequency_y: 4
            phase: 45
            width: 160mm
            height: 100mm
            depth: 0.3mm
            size: 120mm
            rotation: 15
            tolerance: 0.02mm
            min_length: 2mm
"""
    formatted = format_pml_yaml(parse_pml_yaml(pml))

    for key in (
        "type: lissajous",
        "frequency_x: 5",
        "frequency_y: 4",
        "phase: 45",
        "width: 160mm",
        "height: 100mm",
        "size: 120mm",
        "rotation: 15",
        "tolerance: 0.02mm",
        "min_length: 2mm",
    ):
        assert key in formatted

    assert format_pml_yaml(parse_pml_yaml(formatted)) == formatted


def _curve_pml(curve: str) -> str:
    return f"""
Sheet:
  width: 300mm
  height: 300mm
  thickness: 19mm

children:
  - Rect:
      id: panel
      children:
        - Curve:
{curve}"""


def test_curve_superformula_round_trip():
    pml = _curve_pml(
        """            type: superformula
            m: 6
            n1: 0.3
            n2: 0.4
            n3: 0.5
            a: 1.5
            b: 0.75
            depth: 0.3mm
            size: 150mm
            rotation: 15
            tolerance: 0.02mm
            min_length: 2mm
"""
    )
    formatted = format_pml_yaml(parse_pml_yaml(pml))

    for key in (
        "type: superformula",
        "m: 6",
        "n1: 0.3",
        "n2: 0.4",
        "n3: 0.5",
        "a: 1.5",
        "b: 0.75",
        "size: 150mm",
        "rotation: 15",
        "tolerance: 0.02mm",
        "min_length: 2mm",
    ):
        assert key in formatted

    assert format_pml_yaml(parse_pml_yaml(formatted)) == formatted


def test_curve_superformula_rejects_non_integer_m():
    pml = _curve_pml(
        """            type: superformula
            m: 2.5
            n1: 1
            n2: 1
            n3: 1
            depth: 0.3mm
"""
    )
    with pytest.raises(PMLParseError, match="whole number"):
        parse_pml_yaml(pml)


def test_curve_harmonograph_round_trip():
    pml = _curve_pml(
        """            type: harmonograph
            cycles: 60
            pendulums:
              - {axis: x, amplitude: 60mm, frequency: 2, phase: 90, damping: 0.02}
              - {axis: y, amplitude: 25mm, frequency: 3.01, damping: 0.015}
            depth: 0.3mm
            size: 160mm
            rotation: 15
            tolerance: 0.02mm
            min_length: 2mm
"""
    )
    formatted = format_pml_yaml(parse_pml_yaml(pml))

    for key in (
        "type: harmonograph",
        "cycles: 60",
        "axis: x",
        "amplitude: 60mm",
        "frequency: 2",
        "phase: 90",
        "damping: 0.02",
        "axis: y",
        "amplitude: 25mm",
        "frequency: 3.01",
        "damping: 0.015",
        "size: 160mm",
        "rotation: 15",
        "tolerance: 0.02mm",
        "min_length: 2mm",
    ):
        assert key in formatted

    assert format_pml_yaml(parse_pml_yaml(formatted)) == formatted


def test_curve_harmonograph_rejects_single_axis():
    pml = _curve_pml(
        """            type: harmonograph
            cycles: 10
            pendulums:
              - {axis: x, amplitude: 60mm, frequency: 2}
              - {axis: x, amplitude: 30mm, frequency: 3}
            depth: 0.3mm
"""
    )
    with pytest.raises(PMLParseError, match="each axis; none on y"):
        parse_pml_yaml(pml)


def test_curve_harmonograph_rejects_unknown_pendulum_key():
    pml = _curve_pml(
        """            type: harmonograph
            cycles: 10
            pendulums:
              - {axis: x, amplitude: 60mm, frequency: 2, decay: 0.1}
              - {axis: y, amplitude: 60mm, frequency: 3}
            depth: 0.3mm
"""
    )
    with pytest.raises(PMLParseError, match=r"Unknown harmonograph pendulum key.*decay"):
        parse_pml_yaml(pml)


@pytest.mark.parametrize(
    ("pendulums", "match"),
    [
        pytest.param("{axis: x, amplitude: 60mm, frequency: 2}", "'pendulums' must be a list", id="not_a_list"),
        pytest.param(
            "[[x, 60mm, 2], {axis: y, amplitude: 60mm, frequency: 3}]",
            "pendulum must be a mapping",
            id="entry_not_mapping",
        ),
        pytest.param(
            "[{axis: z, amplitude: 60mm, frequency: 2}, {axis: y, amplitude: 60mm, frequency: 3}]",
            "'axis' must be x or y, got 'z'",
            id="bad_axis",
        ),
    ],
)
def test_curve_harmonograph_rejects_malformed_pendulums(pendulums, match):
    pml = _curve_pml(
        f"""            type: harmonograph
            cycles: 10
            pendulums: {pendulums}
            depth: 0.3mm
"""
    )
    with pytest.raises(PMLParseError, match=match):
        parse_pml_yaml(pml)


def test_phyllotaxis_round_trip():
    pml = """
Sheet:
  width: 300mm
  height: 300mm
  thickness: 19mm

children:
  - Rect:
      id: panel
      children:
        - Phyllotaxis:
            count: 12
            spacing: 8mm
            angle: 100.5
            depth: 3mm
            scale_with_radius: true
            min_size: 3mm
            element:
              type: pocket
              diameter: 6mm
"""
    ast = parse_pml_yaml(pml)
    formatted = format_pml_yaml(ast)

    for key in ("count: 12", "spacing: 8mm", "angle: 100.5", "scale_with_radius: true", "min_size: 3mm"):
        assert key in formatted

    assert parse_pml_yaml(formatted) == ast


def _phyllotaxis_pml(shared: str, element: str) -> str:
    return f"""
Sheet:
  width: 300mm
  height: 300mm
  thickness: 19mm

children:
  - Rect:
      id: panel
      children:
        - Phyllotaxis:
            count: 50
            spacing: 10mm
            depth: 0.3mm
{shared}
            element:
{element}
"""


def test_phyllotaxis_rejects_scale_with_radius_on_hole():
    pml = _phyllotaxis_pml(
        "            scale_with_radius: true\n            min_size: 2mm",
        "              type: hole\n              diameter: 5mm",
    )
    with pytest.raises(PMLParseError, match="not supported for hole"):
        parse_pml_yaml(pml)


@pytest.mark.parametrize("key", ["scale", "svg_unit"])
def test_phyllotaxis_rejects_svg_scale_key(key):
    pml = _phyllotaxis_pml(
        "",
        f"              type: svg\n              path: 'M 0 0 L 1 1'\n              size: 6mm\n              {key}: 1",
    )
    with pytest.raises(PMLParseError, match=rf"Unknown Phyllotaxis element key.*{key}.*always fitted to 'size'.*PM-18"):
        parse_pml_yaml(pml)


def test_phyllotaxis_rejects_min_size_without_scale_with_radius():
    pml = _phyllotaxis_pml("            min_size: 2mm", "              type: pocket\n              diameter: 5mm")
    with pytest.raises(PMLParseError, match="requires 'scale_with_radius: true'"):
        parse_pml_yaml(pml)


def test_phyllotaxis_rejects_scale_with_radius_without_min_size():
    pml = _phyllotaxis_pml(
        "            scale_with_radius: true", "              type: pocket\n              diameter: 5mm"
    )
    with pytest.raises(PMLParseError, match="requires 'min_size'"):
        parse_pml_yaml(pml)


def test_phyllotaxis_rejects_unknown_element_type():
    pml = _phyllotaxis_pml("", "              type: star")
    with pytest.raises(PMLParseError, match="Known types: hole, pocket, svg"):
        parse_pml_yaml(pml)


def _concentric_pml(body: str) -> str:
    return f"""
Sheet:
  width: 300mm
  height: 300mm
  thickness: 19mm

children:
  - Rect:
      id: panel
      children:
        - ConcentricBorder:
{body}
"""


def test_concentric_count_form_round_trips():
    ast = parse_pml_yaml(
        _concentric_pml(
            "            count: 6\n            step: 8mm\n            start: 12mm\n"
            "            join: round\n            mode: engrave\n            depth: 0.5mm"
        )
    )
    formatted = format_pml_yaml(ast)

    assert "count: 6" in formatted
    assert "insets:" not in formatted
    assert parse_pml_yaml(formatted) == ast


def test_concentric_rejects_insets_and_count():
    pml = _concentric_pml(
        "            insets: [15mm]\n            count: 3\n            step: 8mm\n            groove: 3mm\n            depth: 2mm"
    )
    with pytest.raises(PMLParseError, match=r"either 'insets' or 'count' \+ 'step', not both"):
        parse_pml_yaml(pml)


def test_concentric_rejects_count_without_step():
    pml = _concentric_pml("            count: 3\n            groove: 3mm\n            depth: 2mm")
    with pytest.raises(PMLParseError, match="requires either 'insets' or both 'count' and 'step'"):
        parse_pml_yaml(pml)


def test_concentric_engrave_rejects_groove():
    pml = _concentric_pml(
        "            insets: [15mm]\n            mode: engrave\n            groove: 3mm\n            depth: 1mm"
    )
    with pytest.raises(PMLParseError, match="'groove' is not valid with 'mode: engrave'"):
        parse_pml_yaml(pml)


def test_concentric_rejects_non_positive_step():
    pml = _concentric_pml(
        "            count: 3\n            step: 0mm\n            groove: 3mm\n            depth: 2mm"
    )
    with pytest.raises(PMLParseError, match="'step' must be positive"):
        parse_pml_yaml(pml)


def test_concentric_rejects_step_below_groove():
    pml = _concentric_pml(
        "            count: 5\n            step: 2mm\n            groove: 3mm\n            depth: 2mm"
    )
    with pytest.raises(PMLParseError, match=r"'step' \(2\.0mm\) is less than 'groove' \(3\.0mm\)"):
        parse_pml_yaml(pml)


@pytest.mark.parametrize(
    ("body", "message"),
    [
        (
            "            insets: [15mm]\n            start: 5mm\n            groove: 3mm\n            depth: 2mm",
            "'start' is only valid with 'count' and 'step'",
        ),
        (
            "            count: 0\n            step: 8mm\n            groove: 3mm\n            depth: 2mm",
            "'count' must be at least 1",
        ),
        (
            "            count: 3\n            step: 8mm\n            start: -5mm\n            groove: 3mm\n            depth: 2mm",
            "'start' must be positive",
        ),
        ("            insets: [15mm]\n            depth: 2mm", "'mode: pocket' requires 'groove'"),
    ],
    ids=["start_with_insets", "count_zero", "negative_start", "pocket_without_groove"],
)
def test_concentric_rejects_invalid_forms(body, message):
    with pytest.raises(PMLParseError, match=message):
        parse_pml_yaml(_concentric_pml(body))


def _voronoi_pml(voronoi: str) -> str:
    return f"""
Sheet: {{width: 300mm, height: 300mm, thickness: 19mm}}
children:
  - Rect:
      id: panel
      children:
        - Voronoi: {voronoi}
"""


def test_voronoi_round_trip_seeded():
    ast = parse_pml_yaml(
        _voronoi_pml(
            "{seed_count: 30, seed: 5, min_spacing: 15mm, margin: 8mm, mode: pocket, "
            "line_width: 4mm, cell_inset: 1mm, depth: 3mm}"
        )
    )
    assert parse_pml_yaml(format_pml_yaml(ast)) == ast


def test_voronoi_round_trip_rest_tool():
    ast = parse_pml_yaml(
        _voronoi_pml("{seed_count: 20, mode: pocket, line_width: 4mm, rest_tool: 3.175mm, depth: 3mm}")
    )
    assert "rest_tool: 3.175mm" in format_pml_yaml(ast)
    assert parse_pml_yaml(format_pml_yaml(ast)) == ast


def test_voronoi_round_trip_explicit_rest():
    ast = parse_pml_yaml(
        _voronoi_pml(
            "{seed_count: 20, mode: pocket, line_width: 4mm, "
            "rest: {tool: 3.175mm, rough_allowance: 0.3mm, finish_allowance: 0.1mm}, depth: 3mm}"
        )
    )
    assert parse_pml_yaml(format_pml_yaml(ast)) == ast


def test_voronoi_round_trip_points():
    ast = parse_pml_yaml(_voronoi_pml("{points: [[-40, -30], [35.5, -20], [0, 45mm]], min_length: 2mm, depth: 0.5mm}"))
    assert parse_pml_yaml(format_pml_yaml(ast)) == ast


@pytest.mark.parametrize(
    ("voronoi", "message"),
    [
        ("{points: [[0, 0], [10, 0]], seed: 3, depth: 0.5mm}", "'seed' applies only to 'seed_count'"),
        ("{points: [[0, 0], [10, 0]], margin: 5mm, depth: 0.5mm}", "'margin' applies only to 'seed_count'"),
        ("{points: [[0, 0], [10, 0]], min_spacing: 5mm, depth: 0.5mm}", "'min_spacing' applies only to 'seed_count'"),
        ("{seed_count: 10, points: [[0, 0], [10, 0]], depth: 0.5mm}", "exactly one of 'seed_count' or 'points'"),
        ("{seed_count: 10, seed: -1, depth: 0.5mm}", "'seed' must be a non-negative integer"),
        ("{seed_count: 10, line_width: 4mm, depth: 0.5mm}", "'line_width' is only valid with 'mode: pocket'"),
        ("{seed_count: 10, mode: pocket, depth: 3mm}", "'mode: pocket' requires 'line_width'"),
        ("{seed_count: 10, mode: groove, depth: 0.5mm}", "Known modes: engrave, pocket"),
        ("{seed_count: 10, min_spacing: 0mm, depth: 0.5mm}", "'min_spacing' must be positive"),
        ("{points: [[0, 0, 1], [10, 0]], depth: 0.5mm}", "point 0 must be an \\[x, y\\] pair"),
        ("{points: [[5, 5], [5, 5]], depth: 0.5mm}", "at least 2 distinct locations"),
        ("{seed_count: 10, rest_tool: 3.175mm, depth: 0.5mm}", "'rest_tool' is only valid with 'mode: pocket'"),
        (
            "{seed_count: 10, mode: pocket, line_width: 4mm, rest_tool: 3.175mm, rest: {tool: 3.175mm}, depth: 3mm}",
            "Cannot specify both 'rest' and 'rest_tool'",
        ),
        ("{seed_count: 10, mode: pocket, line_width: 4mm, rest: 3.175mm, depth: 3mm}", "'rest' must be a mapping"),
    ],
    ids=[
        "points_with_seed",
        "points_with_margin",
        "points_with_min_spacing",
        "both_sources",
        "negative_seed",
        "engrave_with_line_width",
        "pocket_without_line_width",
        "unknown_mode",
        "zero_min_spacing",
        "three_number_point",
        "one_location",
        "engrave_with_rest_tool",
        "rest_and_rest_tool",
        "scalar_rest",
    ],
)
def test_voronoi_rejects_invalid_forms(voronoi, message):
    with pytest.raises(PMLParseError, match=message):
        parse_pml_yaml(_voronoi_pml(voronoi))


def test_voronoi_formatter_omits_default_seed():
    ast = parse_pml_yaml(_voronoi_pml("{seed_count: 20, seed: 0, depth: 0.5mm}"))
    formatted = format_pml_yaml(ast)
    assert "seed:" not in formatted
    reparsed = parse_pml_yaml(formatted)
    assert reparsed == ast


def _string_art_pml(string_art: str) -> str:
    return f"""
Sheet: {{width: 300mm, height: 300mm, thickness: 19mm}}
children:
  - Rect:
      id: panel
      children:
        - StringArt: {string_art}
"""


def test_string_art_round_trip():
    ast = parse_pml_yaml(
        _string_art_pml("{anchors: 96, rule: skip, step: 37, phase: 15, min_length: 2mm, depth: 0.3mm}")
    )
    assert parse_pml_yaml(format_pml_yaml(ast)) == ast


@pytest.mark.parametrize(
    ("string_art", "message"),
    [
        ("{anchors: 72, rule: skip, step: 5, factor: 2, depth: 0.3mm}", "'factor' is only valid with 'rule: multiply'"),
        ("{anchors: 72, rule: mirror, step: 5, depth: 0.3mm}", "'step' is only valid with 'rule: skip'"),
        ("{anchors: 72, rule: multiply, depth: 0.3mm}", "Missing required key 'factor'"),
        ("{anchors: 72, rule: spiral, depth: 0.3mm}", "Known rules: multiply, skip, mirror"),
    ],
    ids=["skip_with_factor", "mirror_with_step", "multiply_without_factor", "unknown_rule"],
)
def test_string_art_rejects_invalid_forms(string_art, message):
    with pytest.raises(PMLParseError, match=message):
        parse_pml_yaml(_string_art_pml(string_art))


ROUND_TRIP_PML_FILES = sorted((Path(__file__).parent / "fixtures" / "pml_round_trip").glob("*.pml.yml"))


def test_round_trip_corpus_is_present():
    assert ROUND_TRIP_PML_FILES


@pytest.mark.parametrize("pml_path", ROUND_TRIP_PML_FILES, ids=lambda p: p.name.removesuffix(".pml.yml"))
def test_corpus_round_trips_to_identical_ast(pml_path: Path):
    ast = parse_pml_yaml(pml_path.read_text())
    assert parse_pml_yaml(format_pml_yaml(ast)) == ast


def test_sheet_material_round_trips():
    pml = """
Sheet:
  width: 300mm
  height: 300mm
  thickness: 19mm
  material: plywood

children:
  - Rect:
      id: panel
"""
    ast = parse_pml_yaml(pml)
    assert ast.sheet.material == "plywood"
    assert parse_pml_yaml(format_pml_yaml(ast)) == ast


def test_radial_label_round_trips():
    pml = """
Sheet:
  width: 300mm
  height: 300mm
  thickness: 19mm

children:
  - Rect:
      id: dial
      children:
        - Radial:
            rays: 4
            depth: 0.3mm
            start_angle: 90
            radius: 80mm
            element:
              type: label
              values: [N, E, S, W]
              height: 6mm
"""
    ast = parse_pml_yaml(pml)
    assert parse_pml_yaml(format_pml_yaml(ast)) == ast


def test_surface_stepover_keeps_full_precision():
    pml = f"""
Sheet:
  width: 300mm
  height: 300mm
  thickness: 19mm

Surface:
  depth-per-pass: 0.5mm
  stepover: {100 / 3}%

children:
  - Rect:
      id: panel
"""
    ast = parse_pml_yaml(pml)
    assert ast.surface is not None
    assert parse_pml_yaml(format_pml_yaml(ast)) == ast


_NON_DEFAULT_NODES = [
    pytest.param("Shell: {wall: 12mm, interior: pocket, depth: 6mm}", id="shell_numeric_depth"),
    pytest.param(
        "SvgStamp: {path: 'M 0 0 L 10 0 L 10 10 Z', depth: 1.5mm, feature: pocket, scale: none, "
        "svg_unit: 0.5, center: false, invert_y: false}",
        id="svg_stamp",
    ),
    pytest.param(
        "Radial: {rays: 6, depth: 3mm, start_angle: 10, end_angle: 180, radius: 70mm, "
        "element: {type: pocket, bar_width: 4mm, shape: arc, center_shape: hexagon, center_size: 20mm}}",
        id="radial_pocket",
    ),
    pytest.param(
        "Radial: {rays: 12, depth: 0.3mm, minor_subdivisions: 4, element: {type: tick, tick_length: 9mm, "
        "minor_tick_length: 4mm, inward: true, labels: true, label_list: [a, b, c, d, e, f, g, h, i, j, k, l], "
        "label_height: 5mm}}",
        id="radial_tick",
    ),
    pytest.param(
        "Radial: {rays: 5, depth: 0.3mm, element: {type: svg, path: 'M 0 0 L 20 10 L 0 20 Z', feature: pocket, "
        "scale: fill, svg_unit: 2.0, rotate: false, size: 25mm}}",
        id="radial_svg",
    ),
]


@pytest.mark.parametrize("node_yaml", _NON_DEFAULT_NODES)
def test_non_default_node_keys_round_trip(node_yaml: str):
    pml = f"""
Sheet: {{width: 300mm, height: 300mm, thickness: 19mm}}
children:
  - Rect:
      id: panel
      children:
        - {node_yaml}
"""
    ast = parse_pml_yaml(pml)
    assert parse_pml_yaml(format_pml_yaml(ast)) == ast


def test_non_default_surface_keys_round_trip():
    pml = """
Sheet: {width: 300mm, height: 300mm, thickness: 19mm}
Surface:
  depth-per-pass: 0.4mm
  passes: 3
  stepover: 55%
  direction: y
  margin-overrun: 5mm
  cool_every: 4
  cool_dwell: 2.5s
children:
  - Rect: {id: panel}
"""
    ast = parse_pml_yaml(pml)
    assert parse_pml_yaml(format_pml_yaml(ast)) == ast


@pytest.mark.parametrize(
    "child",
    [
        {"Curve": {"type": "rose", "lobes": 5, "rotation": 7, "depth": "0.3mm"}},
        {"SvgStamp": {"path": "M 0 0 L 6 2 L 1 8 Z", "depth": "0.3mm", "scale": "none"}},
    ],
)
def test_repeat_round_trip(child):
    ast = parse_node({"Repeat": {"count": 5, "rotate": 25, "scale": 0.93, "offset": ["8mm", "-2mm"], "child": child}})
    assert parse_node(format_node(ast)) == ast
    assert (ast.count, ast.rotate_deg, ast.scale, ast.offset_mm) == (5, 25, 0.93, (8, -2))


def test_repeat_formats_default_step_components_omitted():
    child = {"Curve": {"type": "rose", "lobes": 5, "depth": "0.3mm"}}
    ast = parse_node({"Repeat": {"count": 6, "rotate": 15, "scale": 1, "offset": [0, 0], "child": child}})
    assert set(format_node(ast)["Repeat"]) == {"count", "rotate", "child"}


@pytest.mark.parametrize(
    ("values", "message"),
    [
        ({"count": 1}, "integer >= 2"),
        ({"count": 2.5}, "integer >= 2"),
        ({"count": True}, "integer >= 2"),
        ({"scale": 0}, "finite and positive"),
        ({"scale": float("inf")}, "finite and positive"),
        ({"rotate": float("nan")}, "rotate must be finite"),
        ({"offset": [3]}, "two-item list"),
        ({"rotation": 5}, "rotation"),
        ({"children": []}, "children"),
        ({"feature": {}}, "feature"),
        ({"child": {"Circle": {"diameter": 10}}}, "child must be a Curve or SvgStamp"),
        ({"child": {"Voronoi": {"seed_count": 8, "depth": "0.3mm"}}}, "child must be a Curve or SvgStamp"),
        (
            {
                "child": {
                    "Repeat": {"count": 2, "rotate": 5, "child": {"Curve": {"type": "rose", "lobes": 5, "depth": 0.3}}}
                }
            },
            "child must be a Curve or SvgStamp",
        ),
        ({"child": {"SvgStamp": {"path": "M 0 0 L 20 20", "depth": "through"}}}, "finite depth"),
        ({"child": {"SvgStamp": {"path": "M 0 0 L 20 20", "depth": 0.5, "feature": "profile"}}}, "finite depth"),
    ],
)
def test_repeat_rejects_invalid_keys_and_values(values, message):
    defaults = {"count": 2, "rotate": 15, "child": {"Curve": {"type": "rose", "lobes": 5, "depth": 0.3}}}
    with pytest.raises(PMLParseError, match=message):
        parse_node({"Repeat": {**defaults, **values}})


def test_independent_frame_rails_round_trip():
    node = parse_node({"Frame": {"width": "57mm", "rail_height": "70mm"}})
    assert node.rail_height_mm == 70
    assert parse_node(format_node(node)) == node
