# Recipe and tooling test plan

Use the [output contract](../contracts/recipe_outputs.md), [isolation rules](../invariants/testing.md) and [review workflow](testing.md). Run the full command from the repository root. Exercise write paths only with temporary jobs in pytest.

## Recipe checks

- **recipe.discovery** covers the nine functions in validation/recipes through [synthetic trees](../../tests/integration/recipes/test_cli_recipes.py). Require unique two-level recipe names, ignore nested outputs, report misplaced sources and distinguish one job stem from multiple source stems.
- **recipe.documentation** covers the 25 functions in validation/recipe_docs through catalog parsing, detection, rendering, stale file detection and temporary writes. Require a title, demonstration and own blueprint, valid category and capability references, exact index, category pages and feature guide. Compare bytes, including line endings.
- **recipe.outputs** covers the 12 functions in cli/recipes through directory comparison, error aggregation, temporary regeneration and the read-only command. Reject missing, surplus, changed and untracked files and design errors even if output matches. Report the offending job and continue to the next. Any failure must cause nonzero exit.

Each row below requires all three checks. Discover rows with validation.recipes.find_recipes. Compile every sheet with the shipped recipe machine, require an empty error list and check the working envelope. Compare every program, preview and JSON report by filename and bytes. JSON includes metrics and machining summary, plus the manifest for multiple sheets or sources. A nest also requires a fitting input envelope, no unplaced parts, positive sheet count and at least 30% utilization. The score preparation command reproduces six assets in scratch space. The pen path has a separate [simulation](cli-tests.md). Review changes to these observations before modifying a reference.

| Job | Inputs | NC | SVG | JSON |
| --- | --- | ---: | ---: | ---: |
| base_cabinet | 1 PML | 6 | 2 | 3 |
| bookcase | 1 PML | 5 | 3 | 3 |
| box_bottoms_and_lids | 1 PML | 3 | 1 | 2 |
| cubby_organizer | 1 PML | 8 | 2 | 3 |
| finger_jointed_box | 1 PML | 3 | 1 | 2 |
| long_spliced_rail | 1 PML | 1 | 1 | 2 |
| side_table_frame | 1 PML | 4 | 1 | 2 |
| arched_panel_doors | 1 PML | 2 | 1 | 2 |
| decorated_shaker_door | 1 PML | 3 | 1 | 2 |
| hinge_cup_door | 1 PML | 3 | 2 | 2 |
| multi_panel_doors | 1 PML | 2 | 1 | 2 |
| raised_panel_doors | 1 PML | 4 | 1 | 2 |
| shaker_door | 1 PML | 2 | 1 | 2 |
| layout_board | 1 PML | 1 | 1 | 2 |
| sheet_music | 2 PML | 2 | 2 | 3 |
| shop_ruler | 1 PML | 2 | 1 | 2 |
| sign | 1 PML | 1 | 1 | 2 |
| svg_artwork | 1 PML | 3 | 1 | 2 |
| cabinet_side | 1 PML | 3 | 1 | 2 |
| decorative_panel_faces | 1 PML | 4 | 1 | 2 |
| edge_treatments | 1 PML | 4 | 1 | 2 |
| frames_and_trays | 1 PML | 3 | 1 | 2 |
| pocket_with_island | 1 PML | 2 | 1 | 2 |
| recessed_mounting_plate | 1 PML | 3 | 1 | 2 |
| curve_coasters | 1 PML | 2 | 1 | 2 |
| pattern_coasters | 1 PML | 5 | 1 | 2 |
| radial_patterns | 1 PML | 3 | 1 | 2 |
| relief_carving | 1 PML | 3 | 1 | 2 |
| repeat_patterns | 1 PML | 2 | 1 | 2 |
| nested_cabinet_job | 1 nest | 6 | 2 | 3 |
| production_sheet | 1 PML | 4 | 1 | 2 |
| calibration_coupon | 1 PML | 5 | 1 | 2 |
| clamp_keepouts | 1 PML | 2 | 1 | 2 |
| joinery_test_coupons | 1 PML | 4 | 1 | 2 |
| pocket_corner_test | 1 PML | 6 | 1 | 2 |
| spoilboard_surfacing | 1 PML | 1 | 1 | 2 |

## Remaining ownership

| Paths | Required observation or scope |
| --- | --- |
| tests/integration/resolution | Resolve shape dimensions, normalized endpoints, shell walls, spline tolerance, lowered coordinates and intent. Invalid polyline coordinates must identify axis and point at parsing. [Domain](geometry-tests.md) owns circle and rounded rectangle construction. [Generators](generator-tests.md) own dense clipping. Large inputs have geometric checks, with no host timing threshold. |
| tests/fixtures and shared support | The 26 round-trip sources exercise parsing and formatting. Two notch inputs exercise assembly resolution. The plate is shared by depth, pen transfer and validation. The shaker SVG checks canonical rendering. Assembly sections and relief jobs serve their local integrations. The package initializer supports imports. conftest and machining_fixtures supply fresh configuration and clear caches around each case. |
| tools, verification, pyproject.toml and .github | [Wrappers](../../tests/unit/tools/test_wrappers.py) check selection, status, exclusion and clang 18 resolution. [Verifier](../../tests/unit/tools/test_verify.py) rejects missing stages, changed IDs, incomplete C++ test results, nonpasses and stale extensions. Exercise capture and Python, lint, type, C++ test and sanitizer wrappers through the full workflow. Run duplication on changed files explicitly. strip_comments and visualize_finger_joint are optional maintenance and illustration tools outside the build and acceptance verdict. |
| machines and source trees | [Ownership map](testing.md) covers application, C++ build inputs, bindings, template data, hooks and tests. Validate shipped files separately from synthetic machines. |
| recipes outside output | Source artwork and layouts feed the jobs above. MusicXML and measurement records document authorship or prior reviews. They provide context and are outside the generated output contract. |
| policy, .polc, .pre-commit-config.yaml and root metadata | Policy examples are instructional, outside application discovery. Use the [policy workflow](../cpp-build.md#c-policy) for policy changes. Local hooks repeat selected checks. Review Git filters, ignore rules, blame metadata, contributor guidance, ABOUT, README and docs as repository inputs. Only generated recipe documentation has an exact content oracle. |
