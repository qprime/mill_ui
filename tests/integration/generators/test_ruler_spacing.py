import pytest

from generators import MeasurementEdgeParams, MeasurementGridParams
from pml import PMLParseError, parse_pml


def _ticks(kind, settings):
    edges = "edges: [bottom, left], " if kind == "MeasurementEdge" else ""
    layout = parse_pml(f"""
Sheet: {{width: 20mm, height: 20mm, thickness: 12mm}}
children:
  - {kind}: {{{edges}{settings}}}
""")
    bottom, left = [], []
    for item in layout.items:
        x, y = item.placement.center_xy_mm
        if item.shape_id.endswith("_bottom"):
            bottom.append((x, 2 * y))
        if item.shape_id.endswith("_left"):
            left.append((y, 2 * x))
    return bottom, left


@pytest.mark.parametrize("kind", ["MeasurementGrid", "MeasurementEdge"])
@pytest.mark.parametrize("unit", ["metric", "imperial", "custom"])
def test_explicit_spacing_controls_both_axes(kind, unit):
    settings = f"unit: {unit}, minor_spacing: 3mm, major_spacing: 8mm"
    expected = [(0, 6), (3, 3), (6, 3), (8, 6), (9, 3), (12, 3), (15, 3), (16, 6), (18, 3)]
    for ticks in _ticks(kind, settings):
        assert ticks == expected
    for ticks in _ticks(kind, settings + ", minor_ticks: false"):
        assert ticks == [(0, 6), (8, 6), (16, 6)]


@pytest.mark.parametrize("field", ["minor_spacing_mm", "major_spacing_mm"])
@pytest.mark.parametrize("bad", [0.0, -1.0, float("nan"), float("inf")])
def test_invalid_intervals_are_rejected_before_generating_ticks(field, bad):
    values = {"minor_spacing_mm": 1.0, "major_spacing_mm": 10.0, field: bad}
    with pytest.raises(ValueError, match="spacing"):
        MeasurementGridParams(unit="custom", **values)
    with pytest.raises(ValueError, match="spacing"):
        MeasurementEdgeParams(unit="metric", edges=("bottom",), **values)


def test_ruler_label_interval_counts_fractional_major_ticks(monkeypatch):
    from generators import measurement_helpers
    from generators.area.engrave_text import engrave_number_label

    labels = []

    def record(**kwargs):
        labels.append((kwargs["position"][0], kwargs["value"]))
        return engrave_number_label(**kwargs)

    monkeypatch.setattr(measurement_helpers, "engrave_number_label", record)
    parse_pml("""
Sheet: {width: 60mm, height: 40mm, thickness: 12mm}
children:
  - MeasurementEdge:
      edges: [bottom]
      unit: imperial
      labels: true
      label_interval: 2
""")
    assert len(labels) == 2
    assert labels[0] == pytest.approx((0, 0))
    assert labels[1] == pytest.approx((50.8, 50.8))


@pytest.mark.parametrize(
    ("settings", "step", "count"),
    [
        ("unit: metric", 1, 21),
        ("unit: imperial", 1.5875, 13),
        ("minor_spacing: 2mm", 2, 11),
    ],
)
def test_omitted_intervals_keep_their_preset(settings, step, count):
    for ticks in _ticks("MeasurementGrid", settings):
        assert [position for position, _ in ticks] == pytest.approx([i * step for i in range(count)])
        if step != 1.5875:
            assert [position for position, length in ticks if length == 6] == [0, 10, 20]


@pytest.mark.parametrize("kind", ["MeasurementGrid", "MeasurementEdge"])
@pytest.mark.parametrize("invalid", ["true", "null", "0mm", "-1mm", ".nan", "1e999mm"])
def test_invalid_ruler_spacing_stops_at_authored_node(kind, invalid):
    with pytest.raises(PMLParseError, match=rf"{kind}.*minor_spacing"):
        _ticks(kind, f"minor_spacing: {invalid}")
