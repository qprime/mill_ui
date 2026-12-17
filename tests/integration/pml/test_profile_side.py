import pytest

from adapters.ast_to_removal import ast_to_removal_intents
from pml import PMLParseError, format_pml, parse_compositional_pml, parse_pml


def _profile(entry: str, side: str | None) -> str:
    fields = "depth: 2mm" if side is None else f"depth: 2mm, side: {side}"
    if entry == "feature":
        declaration = f"feature: {{type: profile, {fields}}}"
    else:
        declaration = f"children: [{{Profile: {{{fields}}}}}]"
    return f"""
Sheet: {{width: 300mm, height: 400mm, thickness: 19mm}}
children:
  - Rect:
      id: panel
      {declaration}
"""


@pytest.mark.parametrize("entry", ["feature", "generator"])
@pytest.mark.parametrize("side", ["inside", "outside", "on"])
def test_profile_side_reaches_intent_after_formatting(entry, side):
    canonical = format_pml(parse_compositional_pml(_profile(entry, side)))
    (intent,) = ast_to_removal_intents(parse_pml(canonical))
    assert (intent.hint_type, intent.side, intent.depth_profile.z_bottom) == ("profile", side, -2.0)


def test_attached_profile_defaults_to_outside_at_intent():
    layout = parse_pml(_profile("feature", None))
    assert layout.items[0].feature.side is None
    (intent,) = ast_to_removal_intents(layout)
    assert intent.side == "outside"


def test_profile_generator_requires_an_explicit_side():
    with pytest.raises(PMLParseError, match=r"Rect\.children\[0\]\.Profile: Missing required key 'side'"):
        parse_compositional_pml(_profile("generator", None))


@pytest.mark.parametrize(
    ("entry", "path"),
    [
        ("feature", "root.children[0].Rect.feature.side"),
        ("generator", "root.children[0].Rect.children[0].Profile.side"),
    ],
)
@pytest.mark.parametrize("value", ["bad_side", "null", "''", "true", "1", "[inside]", "{name: on}"])
def test_invalid_profile_side_is_rejected_during_parsing(entry, path, value):
    with pytest.raises(PMLParseError, match="outside, inside or on") as error:
        parse_compositional_pml(_profile(entry, value))
    assert error.value.path == path
