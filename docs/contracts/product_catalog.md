# Configurable front catalog

A catalog lists products by qualified style ID and integer revision. Each style binds a PML construction family to a name, stock, defaults, locked dimensions and permitted inputs. An order supplies **finished** width and height, never a cabinet opening. Quantity, holding, sheet layout and machinery belong to the job. A commercial system can map its own SKUs to these references and keep customer, pricing, installation and finishing data elsewhere.

## Try the demo offline

Use the [normal installation](../../README.md#quick-start). No project, recipe, credentials or shop checkout is required. Choose new output directories outside the compiler checkout.

```sh
python -m cli.catalog list
python -m cli.catalog inspect demo:doors/shaker/classic --revision 1
python -m cli.catalog preview demo:doors/shaker/classic --revision 1 --width 397mm --height 717mm -o /tmp/classic-preview
python -m cli.catalog preview demo:doors/two-panel --revision 1 --input divider=60mm -o /tmp/divided-preview
python -m cli.catalog collection --width 397mm --height 597mm -o /tmp/door-collection
```

Open the generated `index.html` locally. Select a style to inspect its dimensioned SVG. Without a size, each preview uses that style's representative dimensions. The drawings show resolved geometry in part coordinates. Compilation checks the actual setup. Neither step establishes a shop trial. The [recipe index](../../recipes/README.md) serves a separate purpose, showing worked machining examples with verified artifacts.

## Library format

Each directory contains one `catalog.yml`. See the [complete demonstration](../../src/python/templates/catalog.yml). Here is a preset for a library containing its own copy of [shaker.pml.yml](../../src/python/templates/shaker.pml.yml).

```yaml
format: 1
catalog: shop
styles:
  - id: doors/shaker/classic
    revision: 1
    name: Classic Shaker
    representative: {width: 397mm, height: 597mm}
    material: mdf
    thickness: 18mm
    family: {file: shaker.pml.yml, revision: 1}
    inputs:
      width: [200mm, 800mm]
      height: [250mm, 1200mm]
    locked: {stile_w: 57mm, rail_h: 70mm, panel_recess: 6mm}
    features: {profile: 1, pocket: 1}
```

- The stable reference is `shop:doors/shaker/classic`. Use lowercase letters, digits, hyphens and underscores in each segment, starting with a letter or digit. `demo` is reserved. Duplicate catalogs or style revisions fail. All revisions are positive integers. No search order or implicit latest revision applies.
- Dimensions are positive, finite millimeters with optional `mm`. Input limits are inclusive. Width and height are required when configuring a part. Each extra input requires its own range and a value under `defaults`. For example, [Two Panel](../../src/python/templates/demo/divided.pml.yml) exposes `divider`. Only the listed inputs can be ordered. `locked` binds other family dimensions. Unbound dimensions use PML defaults.
- `family.file` names a [PML Template](pml_syntax.md) with a body. It receives the local finished region, `outer_w` and `outer_h`. Use another style entry to bind the same construction differently. A different layout can use a different template.
- Optional `components` maps local names to file and revision pairs. Each file is an ordinary PML component definition with `body` and optional `params`. [Beaded Shaker](../../src/python/templates/demo/beaded.pml.yml) places a [reusable detail](../../src/python/templates/demo/bead.yml) inside the region supplied by its parent. The detail owns only its pattern. List external SVG dependencies under `assets`, e.g. `assets: [{file: art/mark.svg, revision: 2}]`. All references, including SVG paths in components, are relative to the catalog root and must stay within it.
- `features` declares exact required counts after expansion. Format 1 targets one-piece fronts with a full-size outside through profile and optional finite-depth front pockets, engravings and holes. A missing generated detail, incompatible stock or impossible field fails. Keep holding and feed overrides out of the design. Ordinary two-sided PML remains separate.

## Production orders

See [catalog products in nest jobs](nest_syntax.md#catalog-products) for a one-off build, mixed order, pinned replay and design comparison. Product nesting supports part-local shapes. Sheet keepouts, absolute island bounds, dogbones, rest machining and heightfields are outside this first format. Polygon interiors such as a beaded border travel with their outer loop.

## Private use and recovery

Keep each shop library outside Mill UI, in a local directory, a separate private Git checkout or a restored backup. The operator manages permissions, backups and synchronization. Pass paths from local configuration with repeated `--catalog` options before the action. For example, `python -m cli.catalog --catalog "$MY_DOORS" list` adds a shop to the demo. For an isolated library use `Catalog([Path("shop-library")])` in Python. The compiler builds an in-memory index. It writes no library cache or credentials. Keep job sources, previews, saved orders, machining outputs and any redirected logs in shop-controlled locations. Use a new or empty output directory for each review.

```python
from product_catalog.library import Catalog
from product_catalog.parts import configure

catalog = Catalog()
size = {"width": 397, "height": 597}
part = configure(catalog, "demo:doors/shaker/classic", 1, size)
pin = part.record()
replay = configure(catalog, "demo:doors/shaker/classic", 1, size, pinned=pin)
assert replay.layout == part.layout
```

The pin hashes the canonical style entry and the bytes of every declared family, component and asset. It also records resolved values and a digest of local items. Retain the manifest entry, exact dependency files with their relative names, authored job, saved pin and matching compiler and setup versions. A restored root can move. Publish changes as new revisions with distinct files for changed dependencies. Reopen the catalog to discover additions. A missing or altered pin fails replay. No automatic publication occurs. A future storefront export would require explicit selection of display fields, allowed choices and approved previews. Never publish internal paths, PML, job records or programs through that interface.
