import hashlib
import json
import subprocess
import sys
from xml.etree import ElementTree

import pytest
from ruamel.yaml import YAML

from adapters.ast_to_removal import ast_to_removal_intents
from cli.nest import nest_machining_job
from pml.yaml_parser import NestParseError, parse_nest_yaml
from product_catalog.library import DEMO, Catalog
from product_catalog.parts import configure

MIXED = """Nest:
  algorithm: maxrects
  Sheet: {width: 1220mm, height: 1220mm, thickness: 18mm, material: mdf}
  margin: 10mm
  gap_margin: 10mm
  holding: {onion_skin: 0.3mm}
  parts:
    - name: upper
      width: 397mm
      height: 597mm
      quantity: 4
      product: {style: demo:doors/shaker/classic, revision: 1}
    - name: tall
      width: 397mm
      height: 717mm
      quantity: 2
      product: {style: demo:doors/shaker/classic, revision: 1}
"""


@pytest.fixture
def order_library(tmp_path):
    library = tmp_path / "shop"
    library.mkdir()
    data = YAML(typ="safe").load(DEMO / "catalog.yml")
    data["catalog"] = "shop"
    data["styles"] = data["styles"][:1]
    YAML().dump(data, library / "catalog.yml")
    (library / "shaker.pml.yml").write_bytes((DEMO / "shaker.pml.yml").read_bytes())
    return library


def _nest(source, *args, success=True):
    run = subprocess.run(
        [sys.executable, "-m", "cli.nest", str(source), *map(str, args)], capture_output=True, text=True
    )
    assert (run.returncode == 0) == success, run.stderr
    assert "Traceback" not in run.stderr
    return run.stdout if success else run.stderr


def _assert_local(local, sheet, placed, margin):
    assert local.placement and sheet.placement and sheet.geometry and local.geometry
    assert sheet.feature == local.feature
    assert sheet.type == local.type
    x, y = sheet.placement.center_xy_mm
    dx, dy = x + margin - placed.x_mm, y + margin - placed.y_mm
    data = sheet.geometry.data
    if placed.rotated:
        dx, dy = dy, -dx
        if sheet.type == "Polygon":
            data = {**data, "points": [[y, -x] for x, y in data["points"]]}
        else:
            data = {**data, "w_mm": data["h_mm"], "h_mm": data["w_mm"]}
    assert data == local.geometry.data
    assert (dx + 397 / 2, dy + 597 / 2) == pytest.approx(local.placement.center_xy_mm)


@pytest.mark.parametrize(("stock", "rotate"), [("450mm, height: 650mm", False), ("650mm, height: 450mm", True)])
def test_one_off_directional_part_recovers_preview(order_library, stock, rotate, machining_config, tmp_path):
    family = order_library / "shaker.pml.yml"
    family.write_text(
        family.read_text()
        + """
        - Rect:
            id: top_mark
            at: {x: 100mm, y: 562mm, width: 30mm, height: 12mm}
            feature: {type: pocket, depth: 2mm}
"""
    )
    manifest = order_library / "catalog.yml"
    data = YAML(typ="safe").load(manifest)
    data["styles"][0]["features"]["pocket"] = 2
    YAML().dump(data, manifest)
    catalog = Catalog([order_library])
    preview = configure(catalog, "shop:doors/shaker/classic", 1, {"width": 397, "height": 597})
    text = f"""Nest:
  algorithm: maxrects
  Sheet: {{width: {stock}, thickness: 18mm}}
  parts:
    - name: front
      width: 397mm
      height: 597mm
      product: {{style: shop:doors/shaker/classic, revision: 1}}
"""
    job = parse_nest_yaml(text)
    result, _ = nest_machining_job(job, catalog=catalog)
    (placed,) = result["nesting_result"].sheets[0].placements
    assert placed.rotated is rotate
    (ast,) = result["output"]
    assert len(ast.items) == 4
    assert any(i.shape_id == "front_0_top_mark" for i in ast.items)
    for local, item in zip(preview.layout.items, ast.items, strict=True):
        _assert_local(local, item, placed, job.margin_mm)
    intents = ast_to_removal_intents(ast)
    assert len(intents) == 3 and all(i.face == "front" and i.part_id == "front_0_" for i in intents)
    (mark,) = (i for i in intents if i.original_id == "front_0_top_mark")
    assert mark.depth_profile.z_bottom == -2
    source = tmp_path / "single.nest.yml"
    source.write_text(text)
    out = tmp_path / "one"
    _nest(source, "--catalog", order_library, "-o", out)
    assert json.loads((out / "order.json").read_text())["lines"]["front"]["design"] == preview.record()
    assert "front_0_top_mark" in (out / "single.svg").read_text()


def test_repeat_mixed_order_and_review_upgrade(order_library, tmp_path, machining_config):
    source = tmp_path / "mixed.nest.yml"
    source.write_text(MIXED.replace("demo:", "shop:"))
    original = tmp_path / "first"
    _nest(source, "--catalog", order_library, "-o", original)
    review = original / "order.json"
    record = json.loads(review.read_text())
    assert record["setup"]["machine"] == "Test router"
    assert record["setup"]["preset"] and record["setup"]["tools_used"]
    assert record["compiler"]["version"] and record["stock"]["material"] == "mdf"
    assert record["units"] == "mm"
    expected = {("upper", i) for i in range(4)} | {("tall", i) for i in range(2)}
    placements = record["placements"]
    assert len(placements) == 6 and {(p["line"], p["instance"]) for p in placements} == expected
    assert {p["sheet"] for p in placements} == {1, 2}
    assert {p["rotation_deg"] for p in placements} == {0, 90}
    for name, height in [("upper", 457), ("tall", 577)]:
        line = record["lines"][name]
        (pocket,) = (f for f in line["features"] if f["type"] == "pocket")
        assert (pocket["width_mm"], pocket["height_mm"], pocket["depth_mm"]) == (283, height, 6)
        assert all(f["face"] == "front" for f in line["features"])
    assert not list(original.glob("*back*"))
    for p in placements:
        svg = original / f"mixed_sheet_{p['sheet']}.svg"
        prefix = f"{p['line']}_{p['instance']}_"
        drawing = ElementTree.parse(svg)
        text = set(drawing.getroot().itertext())
        assert "Parts (3):" in text
        assert prefix[:-1] in text and f"• {prefix[:-1]}" in text
        labels = {element.get("id", "") for element in drawing.iter()}
        assert any(label.startswith(prefix) and "pocket" in label for label in labels)
    summary = json.loads((original / "machining_summary.json").read_text())
    assert sum(sheet["feature_counts"]["pocket"] for sheet in summary["sheets"]) == 6
    assert sum(sheet["feature_counts"]["profile"] for sheet in summary["sheets"]) == 6
    assert len(list(original.glob("*.release-*.nc"))) == 2
    assert set(record["outputs"]) == {path.name for path in original.iterdir() if path != review}
    assert {"manifest.json", "machining_summary.json", "metrics.json"} <= record["outputs"].keys()
    for name, sha in record["outputs"].items():
        assert hashlib.sha256((original / name).read_bytes()).hexdigest() == sha
    manifest = order_library / "catalog.yml"
    data = YAML(typ="safe").load(manifest)
    first = data["styles"][0]
    data["styles"].append({**first, "revision": 2, "locked": {**first["locked"], "rail_h": "80mm"}})
    YAML().dump(data, manifest)
    restored = order_library.rename(tmp_path / "restored")
    repeat = tmp_path / "repeat"
    _nest(source, "--catalog", restored, "--replay", review, "-o", repeat)
    assert json.loads((repeat / "order.json").read_text()) == record
    for name in record["outputs"]:
        assert (repeat / name).read_bytes() == (original / name).read_bytes()
    changed_record = tmp_path / "changed-program.json"
    changed_record.write_text(json.dumps({**record, "programs_sha256": "0" * 64}))
    assert "programs_sha256" in _nest(
        source, "--catalog", restored, "--replay", changed_record, "-o", tmp_path / "bad-replay", success=False
    )
    proposal = tmp_path / "proposal.nest.yml"
    proposal.write_text(source.read_text().replace("revision: 1", "revision: 2"))
    changes = _nest(proposal, "--catalog", restored, "--compare", review)
    assert '"rail_h": 80.0' in changes and '"height_mm": 437.0' in changes and '"height_mm": 557.0' in changes
    assert "source differs" in _nest(proposal, "--catalog", restored, "--replay", review, success=False)
    assert "unavailable shop:" in _nest(source, "--replay", review, "-o", tmp_path / "without", success=False)
    (restored / "shaker.pml.yml").unlink()
    error = _nest(source, "--catalog", restored, "--replay", review, "-o", tmp_path / "unavailable", success=False)
    assert "missing" in error and "shaker.pml.yml" in error


@pytest.mark.parametrize(
    ("source_text", "reason"),
    [
        (MIXED.replace("18mm", "19mm"), "thickness"),
        (MIXED.replace("mdf", "plywood"), "material"),
        (MIXED.replace("1220mm", "350mm"), "do not fit"),
        (MIXED.replace("  parts:", "  machining: {tools: {pocket: absent_bit}}\n  parts:"), "absent_bit"),
    ],
    ids=["thickness", "material", "fit", "missing-tool"],
)
def test_order_fails_without_partial_programs(source_text, reason, tmp_path, machining_config):
    job = tmp_path / "failure.nest.yml"
    job.write_text(source_text)
    out = tmp_path / "failed"
    assert reason in _nest(job, "-o", out, success=False)
    assert not list(out.glob("*.nc")) and not (out / "order.json").exists()


@pytest.mark.parametrize(
    "text",
    [
        MIXED.replace("revision: 1", "revision: latest"),
        MIXED.replace("revision: 1", "cost: 12"),
        MIXED.replace("revision: 1", "revision: 1, inputs: {width: 200mm}"),
        MIXED.replace("name: tall", "name: upper"),
        MIXED.replace("      product:", "      template: shaker\n      product:"),
    ],
    ids=["revision", "unknown-key", "inputs", "duplicate-name", "mixed-template"],
)
def test_bad_product_source(text):
    with pytest.raises(NestParseError):
        parse_nest_yaml(text)


def test_narrow_bead_cannot_be_skipped_for_a_large_tool(tmp_path, machining_config):
    source = tmp_path / "beaded.nest.yml"
    text = MIXED.replace("shaker/classic", "shaker/beaded").replace(
        "  parts:", "  machining: {tools: {pocket: test_pocket}}\n  parts:"
    )
    source.write_text(text)
    out = tmp_path / "beaded"
    error = _nest(source, "-o", out, success=False)
    assert "pocket" in error.lower() or "border" in error.lower()
    assert not list(out.glob("*.nc"))


def test_no_private_order_outputs_in_checkout(order_library, tmp_path, machining_config):
    from pathlib import Path

    job = tmp_path / "job.nest.yml"
    job.write_text(MIXED.replace("demo:", "shop:"))
    destination = tmp_path / "checkout"
    destination.symlink_to(Path.cwd(), target_is_directory=True)
    message = _nest(job, "--catalog", order_library, "-o", destination / "build" / "private-test", success=False)
    assert "outside the Mill UI checkout" in message
    message = _nest(job, "--catalog", order_library, "--prefix", "../escape", "-o", tmp_path / "new", success=False)
    assert "file stem" in message


def test_unsupported_turn_excluded_from_packing(order_library, machining_config):
    family = order_library / "shaker.pml.yml"
    family.write_text(
        family.read_text().replace(
            "              - Pocket:\n                  depth: ${panel_recess}",
            "              - RoundedRect:\n                  radius: 12mm\n                  id: field\n                  feature: {type: pocket, depth: '${panel_recess}'}",
        )
    )
    text = MIXED.split("    - name: tall")[0].replace("demo:", "shop:").replace("quantity: 4", "quantity: 1")
    catalog = Catalog([order_library])
    result, _ = nest_machining_job(parse_nest_yaml(text), catalog=catalog)
    (placement,) = result["nesting_result"].sheets[0].placements
    assert not placement.part_spec.allow_rotation and not placement.rotated
    too_short = text.replace("height: 1220mm", "height: 460mm")
    with pytest.raises(ValueError, match=r"do not fit.*upper"):
        nest_machining_job(parse_nest_yaml(too_short), catalog=catalog)
