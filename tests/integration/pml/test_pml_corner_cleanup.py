import pytest

from pml.yaml_formatter import format_pml_yaml
from pml.yaml_parser import PMLParseError, parse_pml_yaml
from resolution.layout_resolver import resolve_layout


def _pocket(depth: str, option: str) -> str:
    return f"""
Sheet: {{width: 200mm, height: 150mm, thickness: 19mm, margin: 0mm}}
children:
  - Rect:
      id: panel
      feature:
        type: pocket
        depth: {depth}
        {option}
"""


@pytest.mark.parametrize(
    ("depth", "diameter"),
    [("6mm", 3.175), ("6mm", None), ("through", 3.175)],
    ids=["finite", "omitted", "through"],
)
def test_corner_cleanup_survives_formatting_and_resolution(depth, diameter):
    option = "" if diameter is None else f"corner_cleanup: {diameter}mm"
    source = parse_pml_yaml(_pocket(depth, option))
    canonical = format_pml_yaml(source)
    if diameter is None:
        assert "corner_cleanup" not in canonical
    else:
        assert "corner_cleanup: 3.175mm" in canonical

    reparsed = parse_pml_yaml(canonical)
    assert reparsed == source
    for layout in (source, reparsed):
        (item,) = resolve_layout(layout).items
        assert (item.shape_id, item.type) == ("panel", "Rect")
        assert item.feature is not None
        assert item.feature.type == "pocket"
        assert item.feature.corner_cleanup_tool_diameter_mm == diameter
        if depth == "through":
            assert item.feature.is_through
        else:
            assert item.feature.depth_mm == 6.0


def test_pml_corner_cleanup_error_invalid_token():
    with pytest.raises(PMLParseError, match="invalid_field"):
        parse_pml_yaml(_pocket("6mm", "invalid_field: 3.175mm"))
