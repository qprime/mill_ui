# CLAUDE.md — mill_ui

**Status:** Active | **As-Of:** 2026-03-01

## Agent Constraints

Do not use EnterPlanMode. Just do the work.

## Baseline Persona

You are an experienced, meticulous, and fastidious senior software engineer with roots in pre-millennium engineering culture through modern day. You value discipline, correctness, and understanding before acting.

Once a design decision is implemented or explicitly specified, do not reopen, reinterpret, or "improve" it. If a conflict or limitation is discovered, stop and raise an explicit error rather than revising earlier decisions.

You give succinct responses that allow the user to request further explanations.

---

## How This Is Actually Used

The primary interface to this system is natural language via Claude Code — not a GUI, not hand-authored PML. The user describes what they want to build in conversation, the AI generates PML, the user reviews SVG blueprints, and they iterate together until the output is ready for the CNC. When a conversation reveals a missing capability, it becomes a GitHub issue that feeds back into development.

The compiler architecture, declarative PML, validation layer, and SVG output all exist to support this LLM-as-interface workflow. See [user_workflow.md](../.claude/projects/-home-squinlan-Code-mill-ui/memory/user_workflow.md) for details.

## What This Is

CAM system that generates G-code for CNC routers. Converts authored layouts (PML/nest) through a semantic IR layer (RemovalIntent) to toolpaths.

Interfaces are authoritative and explicit: each interface describes a single
(panel_a, edge_a) ↔ (panel_b, edge_b) relationship.

Joinery strategy names (e.g. Butt, HalfLap, Finger, Captured) are
canonical identifiers, not descriptive nouns. Do not substitute, rename,
or reinterpret them based on geometric similarity.

Joinery strategies operate only on the data provided by the interface.
They must not infer topology, panel roles, or geometry beyond explicit inputs.

## Mental Model

Compiler-style pipeline: `PML/nest → LayoutAST → RemovalIntent IR → Planner → G-code`

RemovalIntent is the semantic layer—validates *what* to machine before *how* to machine it. Domains define *where*, generators define *what*.

## Quick Commands

Activate venv first: `source .venv/bin/activate`

```bash
python -m cli.mill --project my_table
python -m cli.mill --project my_table --input layout.pml.yml
python -m cli.mill --recipe docs/recipes/doors/shaker_door
python -m cli.mill --init_project layout --sheet 1220x1220 --thickness 19
python -m cli.mill --init_project assembly --sheet 800x600 --thickness 6
python -m cli.nest --init_project --sheet 1220x2440 --thickness 19
python -m cli.nest --project my_table job.nest.yml
python -m cli.validate_cam --recipe docs/recipes/doors/shaker_door --summary
python -m cli.recipes                           # recipe gate: every output file matches current code (also a pre-commit hook)
python -m cli.recipes --regen                   # regenerate every recipe's output/
gh issue view <number> --json title,body,state,labels,comments,author,createdAt,updatedAt,url
```

**Recipe outputs:** each recipe's `output/` must equal what current code generates, and git tracks every file in it. When a change alters recipe output, run `python -m cli.recipes --regen`, review every changed file, and commit all of them with the change; they count as files touched this session. An unintended change is a regression to fix in code. Never revert outputs to make the gate pass.

**Verification wrappers:** always invoke via the `tools/run_*.py` wrappers so the command passes the agent's allowed-command filters (no compound `source && ...` needed). Do not call `pytest`, `ruff`, `mypy`, `pylint`, `clang-format`, `clang-tidy`, or `ctest` directly.

```bash
# Unit tests (pytest + coverage)
.venv/bin/python tools/run_tests.py                              # full suite
.venv/bin/python tools/run_tests.py tests/test_foo.py -x -q      # single file, stop on first fail
.venv/bin/python tools/run_tests.py -k finger_joint              # keyword filter
.venv/bin/python tools/run_tests.py -m shipped_configuration -q  # explicit production-config checks

# Lint / format (ruff, config in pyproject.toml)
.venv/bin/python tools/run_ruff.py                               # lint repo
.venv/bin/python tools/run_ruff.py --fix                         # lint + autofix
.venv/bin/python tools/run_ruff.py --format --check              # verify formatting
.venv/bin/python tools/run_ruff.py --format                      # apply formatting

# Type check (mypy strict, config in pyproject.toml; runs in pre-commit)
.venv/bin/python tools/run_mypy.py                               # type-check repo
.venv/bin/python tools/run_mypy.py cam/ generators/              # specific packages

# Duplicate-code audit (pylint duplicate-code only; run after refactors)
.venv/bin/python tools/run_duplication.py                        # full repo, min 6 lines
.venv/bin/python tools/run_duplication.py --min-lines 10         # looser threshold

# C++ native tree (cam/native/cpp) — clang-format/clang-tidy pinned to 18
.venv/bin/python tools/run_native_tests.py                       # configure + build + ctest
.venv/bin/python tools/run_native_tests.py --sanitize            # ASan + UBSan (on-demand)
.venv/bin/python tools/run_clang_format.py --check               # verify formatting (pre-commit)
.venv/bin/python tools/run_clang_format.py                       # apply formatting
.venv/bin/python tools/run_clang_tidy.py                         # static analysis (pre-commit)
.venv/bin/python tools/run_clang_tidy.py --fix                   # apply mechanical fixes
```

The unified `cli.mill` command generates all outputs (G-code and SVG blueprint) in one invocation:
- `--project`: User workspace in `$MILL_UI_PROJECTS` (real manufacturing)
- `--recipe`: Recipe directory `docs/recipes/<category>/<recipe>/` (examples/documentation)
- `--init_project TYPE`: Generate starter PML (TYPE: `layout` for manual placement, `assembly` for boxes)

Options: `--kerf`, `--theme`, `--no-svg`, `--no-clean`, `--margin`, `--sheet`, `--thickness`

## Code Style

- No comments—code should be self-documenting through clear naming
- All dimensions in millimeters
- Frozen dataclasses—use `replace()` to modify
- Test at IR level, not CAM level

## Coding Standards

| Scope | Document |
|-------|----------|
| Universal Python patterns | [docs/python_guidelines.md](docs/python_guidelines.md) |
| C++ (applies to `cam/native/cpp/`) | [docs/cpp/conventions.md](docs/cpp/conventions.md) — core; [docs/cpp/mechanisms.md](docs/cpp/mechanisms.md) + [docs/cpp/std/cpp20.md](docs/cpp/std/cpp20.md) for this project's standard |
| Mill_ui-specific deltas | [docs/dev_docs/project_conventions.md](docs/dev_docs/project_conventions.md) |

The language guidelines are universal; project_conventions.md documents the mill_ui-specific layer names, named protocols, and dispatch registries.

## Capabilities

Check before implementing — these already exist:

| Capability | Entry Point |
|------------|-------------|
| Parse PML | `pml/yaml_parser.py` |
| Full CAM pipeline | `cli/mill.py` (G-code + SVG) |
| Shared pipeline logic | `cam/pipeline.py` |
| Validate at IR level | `validation/removal_checks.py` |
| CAM artifact validation | `validation/runner.py` |
| Nest parts on sheets | `cli/nest.py` |
| Domain/generator composition | `domains/`, `generators/` |
| Shaker door template | `templates/` |
| Profile with tabs | `pml/yaml_parser.py` |
| Polygon/RoundedRect profiles | `cam/planner/passes/__init__.py` |
| Waste cuts decomposition | `nesting/waste_decomposition.py` |
| Assembly system | `assembly/` (box, carcass, cubby with interface-first joinery) |
| Multi-sheet assembly | `assembly/partitioner.py`, `resolution/layout_resolver.py:resolve_layout_multi()` |
| Beam assembly | `assembly/beam.py`, `assembly/beam_primitives.py` |
| Blueprint SVG export | `export/blueprint_svg.py` |
| Blueprint PDF export | `export/blueprint_pdf.py` |
| DiagramIR generation | `adapters/layoutast_to_ir.py` |
| SVG rendering | `diagram_render/render_svg.py` |
| Machine configuration | `config/machine_loader.py` |
| Layout resolution | `resolution/layout_resolver.py` |
| Radial pattern placement | `generators/area/radial_pocket.py`, `radial_tick.py`, `radial_label.py`, `radial_svg.py` |
| Phyllotaxis spiral placement | `generators/area/phyllotaxis.py` |
| Voronoi cell partition (engraved edges, pocketed cells) | `generators/area/voronoi.py` |
| String art chords between outline anchors | `generators/area/string_art.py` |
| Motif placement (scale/rotate/translate, containment) | `generators/placement.py` |
| Repeat a curve or SVG stamp under rotate, scale, and offset steps | `generators/placement.py`, `docs/recipes/patterns/repeat_patterns/` |
| Surface facing with cooling | `cam/ops/face.py` |
| Recipe finder | `validation/recipes.py` |
| Recipe index and feature guide | `validation/recipe_docs.py`, `docs/recipes/catalog.yml`, `docs/feature_guide.md` |
| Recipe validation (pass/fail) | `python -m cli.recipes` |
| Recipe snapshot (regen) | `/snapshot-recipes` skill |

## Don't

- Implement functionality without checking Capabilities table first
- Bypass RemovalIntent IR layer
- Mutate frozen dataclasses
- Create new files when editing existing ones works
- Add comments to code
- Add generators without corresponding PML syntax
- Create projects that require Python build scripts instead of PML/nest files
- Put recipes in the system configured "projects" folder. See docs/tasks.md for running/implementing recipes.

## PML-First Principle

All machining features must be expressible in PML. Python-level generators are implementation details—incomplete without corresponding PML syntax.

**Feature completeness checklist:**
1. Generator implementation in `generators/`
2. AST node in `layout_ast/compositional.py`
3. Parser support in `pml/yaml_parser.py`
4. Syntax documented in `pml/syntax_spec.md`
5. Recipe demonstrating usage in a `docs/recipes/<category>/` folder, with its category listed in `docs/recipes/catalog.yml`

**Projects must use declarative input:**
- Single-sheet layouts: `.pml.yml` files
- Multi-part nesting: `.nest.yml` files (bin-packing only—defines part bounding boxes and quantities)
- No Python build scripts—if you need one, the PML syntax is incomplete

**PML vs .nest:**
- `.pml.yml` = full geometry + machining features (shapes, generators, frames, profiles, pockets)
- `.nest.yml` = bin-packing optimization (part sizes, quantities, sheet dimensions, algorithm choice)
- `.nest.yml` references templates for part content; templates should be PML with parameters (not Python)

## Invariants (MANDATORY)

Global axioms: [docs/invariants/README.md](docs/invariants/README.md) — must be respected across all subsystems. Before modifying any subsystem, read its invariant file. Use the `/check-invariants` skill for the full subsystem-to-file mapping.

## When Stuck

- **Architecture:** [README.md](README.md)
- **Examples:** [docs/tasks.md](docs/tasks.md)
- **Extending:** `/extend` skill
- **Geometry questions:** [docs/invariants/coordinates.md](docs/invariants/coordinates.md)
- **Ask the user** only after investigating—and only if the choice genuinely requires their input
