import shutil
import subprocess
import sys
from pathlib import Path
from xml.etree import ElementTree

import pytest
from ruamel.yaml import YAML

from cli.catalog import write_previews
from product_catalog.library import DEMO, Catalog
from product_catalog.parts import configure

CLASSIC = "demo:doors/shaker/classic"
SIZE = {"width": 397, "height": 597}


def _pockets(part):
    return [
        (i.geometry.data, i.feature.depth_mm)
        for i in part.layout.items
        if i.geometry and i.feature and i.feature.type == "pocket"
    ]


@pytest.fixture
def library(tmp_path):
    root = tmp_path / "independent"
    root.mkdir()
    for path in DEMO.rglob("*.yml"):
        destination = root / path.relative_to(DEMO)
        destination.parent.mkdir(exist_ok=True)
        shutil.copyfile(path, destination)
    manifest = root / "catalog.yml"
    data = YAML(typ="safe").load(manifest)
    data["catalog"] = "shop"
    data["styles"][0]["locked"] = {"stile_w": "48mm", "rail_h": "62mm", "panel_recess": "4mm"}
    data["styles"].append({**data["styles"][0], "id": "another", "name": "Additional preset"})
    YAML().dump(data, manifest)
    return root


def test_collection_and_data_only_preset(library, tmp_path):
    catalog = Catalog([DEMO, library])
    assert catalog.inspect("shop:another", 1).name == "Additional preset"
    demo = [style for style in catalog.styles() if style.reference.startswith("demo:")]
    parts = [configure(catalog, style.reference, style.revision, SIZE) for style in demo]
    assert len(parts) == 4
    index = write_previews(parts, tmp_path / "review")
    for number, part in enumerate(parts, 1):
        assert part.style.name in index.read_text()
        svg = index.parent / f"part-{number}.svg"
        labels = set(ElementTree.parse(svg).getroot().itertext())
        assert {"397.0mm", "597.0mm"} <= labels
        assert str(library) not in svg.read_text()
        if part.style.reference.endswith("/beaded"):
            dimensions = ElementTree.parse(svg).find(".//*[@id='DIMENSIONS']")
            assert dimensions is not None
            labels_xy = [(float(node.attrib["x"]), float(node.attrib["y"])) for node in dimensions.findall("{*}text")]
            assert len(labels_xy) == 6
            for position, (x, y) in enumerate(labels_xy):
                assert all(abs(x - u) > 10 or abs(y - v) > 10 for u, v in labels_xy[position + 1 :])
    classic = configure(catalog, CLASSIC, 1, SIZE)
    slim = configure(catalog, "demo:doors/shaker/slim", 1, SIZE)
    assert classic.pins == slim.pins
    assert _pockets(slim) == [({"w_mm": 327, "h_mm": 527}, 6)]
    assert _pockets(classic) == [({"w_mm": 283, "h_mm": 457}, 6)]
    assert _pockets(configure(catalog, CLASSIC, 1, {"width": 417, "height": 717})) == [({"w_mm": 303, "h_mm": 577}, 6)]
    with pytest.raises(ValueError, match=r"outside"):
        write_previews(parts, Path.cwd() / "build" / "forbidden")


@pytest.mark.parametrize("external_first", [True, False])
def test_isolation_disappearance_and_offline_restore(library, tmp_path, external_first):
    private = CLASSIC.replace("demo:", "shop:")
    catalog = Catalog([library, DEMO] if external_first else [DEMO, library])
    for _ in range(2):
        assert _pockets(configure(catalog, private, 1, SIZE)) == [({"w_mm": 301, "h_mm": 473}, 4)]
        assert _pockets(configure(catalog, CLASSIC, 1, SIZE)) == [({"w_mm": 283, "h_mm": 457}, 6)]
    ref = "shop:doors/shaker/beaded"
    part = configure(catalog, ref, 1, SIZE)
    pin = part.record()
    restored = library.rename(tmp_path / "restored")
    with pytest.raises(ValueError, match=r"manifest"):
        configure(catalog, ref, 1, SIZE, pinned=pin)
    with pytest.raises(ValueError, match=r"unavailable shop:doors"):
        configure(Catalog(), ref, 1, SIZE, pinned=pin)
    after = Catalog([restored])
    replay = configure(after, ref, 1, SIZE, pinned=pin)
    assert replay.record() == pin and replay.layout == part.layout
    component = restored / "demo" / "bead.yml"
    definition = YAML(typ="safe").load(component)
    definition["params"]["inset"] = "20mm"
    YAML().dump(definition, component)
    with pytest.raises(ValueError, match=r"changed pinned component:bead"):
        configure(after, ref, 1, SIZE, pinned=pin)
    component.unlink()
    with pytest.raises(ValueError, match=r"missing.*component:bead"):
        configure(after, ref, 1, SIZE, pinned=pin)


def test_asset_belongs_to_library(library):
    manifest = library / "catalog.yml"
    data = YAML(typ="safe").load(manifest)
    style = data["styles"][2]
    style["features"] = {"profile": 1, "pocket": 1, "engrave": 1}
    style["assets"] = [{"file": "mark.svg", "revision": 3}]
    YAML().dump(data, manifest)
    (library / "demo" / "bead.yml").write_text(
        "body: {Frame: {width: 12mm, children: [{SvgStamp: {path: mark.svg, feature: engrave, depth: 1mm}}]}}"
    )
    svg = library / "mark.svg"
    svg.write_text('<svg><path d="M0 0 L10 5 L20 0"/></svg>')
    catalog = Catalog([library])
    ref = "shop:doors/shaker/beaded"
    part = configure(catalog, ref, 1, SIZE)
    assert part.pins["asset:mark.svg"]["revision"] == 3
    assert any(i.feature and i.feature.type == "engrave" for i in part.layout.items)
    svg.unlink()
    svg.symlink_to(DEMO / "catalog.yml")
    with pytest.raises(ValueError, match=r"external asset:mark.svg"):
        configure(catalog, ref, 1, SIZE)


def test_identities_and_limits(library):
    with pytest.raises(ValueError, match=r"duplicate"):
        Catalog([library, library])
    catalog = Catalog([library])
    with pytest.raises(ValueError, match=r"ambiguous"):
        catalog.inspect("doors/shaker/classic", 1)
    with pytest.raises(ValueError, match=r"unavailable"):
        catalog.inspect("shop:doors/shaker/classic", 2)
    manifest = library / "catalog.yml"
    data = YAML(typ="safe").load(manifest)
    data["styles"].append(data["styles"][0])
    YAML().dump(data, manifest)
    with pytest.raises(ValueError, match=r"duplicate style"):
        Catalog([library])


@pytest.mark.parametrize(
    ("key", "value"),
    [("stile_w", 57), ("price", 15), ("height", 1200.01), ("width", 199.99), ("width", float("nan")), ("width", False)],
)
def test_invalid_customer_inputs(key, value):
    with pytest.raises(ValueError, match=r"locked|must be|positive"):
        configure(Catalog(), CLASSIC, 1, {**SIZE, key: value})


def test_stock_and_input_boundaries():
    catalog = Catalog()
    for value in ({"material": "oak"}, {"thickness_mm": 19}):
        with pytest.raises(ValueError, match=r"material|thickness"):
            configure(catalog, CLASSIC, 1, SIZE, **value)
    for style in catalog.styles():
        for edge in (0, 1):
            configure(catalog, style.reference, 1, {key: pair[edge] for key, pair in style.inputs.items()})
    for divider in (35, 50, 70):
        part = configure(catalog, "demo:doors/two-panel", 1, {**SIZE, "divider": divider})
        assert _pockets(part) == [({"w_mm": 283, "h_mm": (457 - divider) / 2}, 6)] * 2
    with pytest.raises(ValueError, match=r"divider"):
        configure(catalog, "demo:doors/two-panel", 1, {**SIZE, "divider": 70.01})


def test_bad_field_or_lost_detail_fails(library):
    manifest = library / "catalog.yml"
    data = YAML(typ="safe").load(manifest)
    data["styles"][0]["locked"]["rail_h"] = "300mm"
    YAML().dump(data, manifest)
    with pytest.raises(ValueError, match=r"positive field"):
        configure(Catalog([library]), "shop:doors/shaker/classic", 1, SIZE)
    (library / "demo" / "bead.yml").write_text("body: {Panel: {children: []}}")
    with pytest.raises(ValueError, match=r"expected features"):
        configure(Catalog([library]), "shop:doors/shaker/beaded", 1, SIZE)


def test_external_preview_cli(library, tmp_path):
    output = tmp_path / "shop-preview"
    subprocess.run(
        [
            sys.executable,
            "-m",
            "cli.catalog",
            "--catalog",
            str(library),
            "preview",
            "shop:another",
            "--revision",
            "1",
            "--width",
            "397mm",
            "--height",
            "597mm",
            "-o",
            str(output),
        ],
        check=True,
    )
    assert "301.0mm" in (output / "part-1.svg").read_text()
