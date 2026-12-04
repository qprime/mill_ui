# System Invariants

**Status:** Canonical Reference

Load this document before modifying core system behavior.

Use the [architecture map](../contracts/architecture.md) to find the code that owns each guarantee and the [verification workflow](../workflows/implement.md#verify-a-change) for applicable checks.

---

## What Invariants Are

An invariant is a rule that, if violated, breaks the system's correctness guarantees. Invariants are not style preferences — they are load-bearing contracts.

### Classification

| Type | Meaning |
|------|---------|
| HARD | Violation breaks the system |
| STRUCTURAL | Requires coordinated migration across multiple files to change |
| POLICY | Current default, can change with care |
| FALLBACK | Defensive behavior that signals an upstream bug |

Invariant IDs in subsystem files (`CS-1`, `PL-2`, `DS-8`, etc.) carry one of these classifications. Before modifying a subsystem, read its invariant file and respect the classification.

---

## Global Axioms

These invariants affect everything. Violating any one breaks the system.

| ID | Invariant | Rule |
|----|-----------|------|
| CS-1 | ALL_MILLIMETERS | All dimensions use millimeters. No unit conversions. |
| CS-7 | Z_POSITIVE_AWAY | Z positive away from material, negative into material. |
| DS-1 | FROZEN_DATACLASSES | All core dataclasses are frozen (immutable). |
| DS-2 | USE_REPLACE | Use `replace()` to modify frozen dataclasses, never mutate. |
| PL-1 | PIPELINE_ORDER | PML/nest → LayoutAST → RemovalIntent IR → CAM Planner → G-code |
| PL-2 | IR_LAYER_REQUIRED | All AST-to-CAM conversion MUST pass through RemovalIntent IR layer. |
| PL-5 | DETERMINISTIC | Pipeline is deterministic. Same input = same output. |

---

## Regression Traps

These invariants block common "improvements" that break the system. Do NOT refactor these patterns.

| ID | Invariant | Why It's a Trap |
|----|-----------|-----------------|
| DS-8 | NO_SHAPE_CLASSES | LLMs add type hierarchies; shape identity lives in Item.type + Geometry.data |
| PL-2 | IR_LAYER_REQUIRED | LLMs shortcut pipelines to "simplify"; IR is the validation checkpoint |
| PL-3 | SEMANTIC_NOT_SYNTAX | LLMs preserve formatting; only AST equality matters |
| GN-2 | NO_DOMAIN_MUTATION | LLMs mutate for "efficiency"; generators must be pure |
| DS-2 | USE_REPLACE | LLMs forget frozen semantics; mutation corrupts shared state |
| DS-9 | PARAMS_IN_GEOMETRY | LLMs create parameter classes; all shape params live in Geometry.data dict |
| DM-10 | OPERATIONS_RETURN_MULTIDOMAIN | LLMs return single Domain; algebraic ops always return MultiDomain |
| PL-8 | NO_PASSTHROUGH_GEOMETRY | LLMs thread computed geometry through semantic layers; Feature/RemovalIntent carry *what*, not *how* |

**Policy:** If a change "needs" to violate one of these, the invariant must be amended explicitly first—not worked around locally.

---

## Subsystem Invariant Files

Before modifying a subsystem, read the files for each affected area. A change can span several rows.

| Subsystem | Source or behavior | Invariants |
|-----------|--------------------|------------|
| Coordinates | All geometry, dimensions, and coordinate transforms in `src/python/core/`, `src/python/config/`, and `src/python/resolution/` | [Coordinates](coordinates.md) |
| Data structures | `src/python/layout_ast/` and shared dataclasses, tuples, and dicts | [Data structures](data_structures.md) |
| Pipeline | `src/python/cli/`, `src/python/adapters/`, `src/python/ir/`, `src/python/resolution/`, and CAM compilation | [Pipeline](pipeline.md) |
| Planner | `src/python/cam/planner/` and the RemovalIntent-to-planner adapter | [Planner](planner.md) |
| Bounds and geometry | `src/python/core/` shapes and bounds validation | [Bounds and geometry](bounds_geometry.md) |
| Domains | `src/python/domains/` algebra and boundaries | [Domains](domains.md) |
| Generators | `src/python/generators/` pattern generation | [Generators](generators.md) |
| Assembly | `src/python/assembly/` joinery, panels, and interfaces | [Assembly](assembly.md) |
| PML | `src/python/pml/` parsing, formatting, and syntax | [PML](pml.md) |
| Validation | `src/python/validation/` and removal checks | [Validation](validation.md) |
| G-code | `src/python/cam/` motion and machine output | [G-code](gcode.md) |
| Nesting | `src/python/nesting/` and the nesting CLI | [Nesting](nesting.md) |
| SVG | `src/python/export/`, `src/python/diagram_ir/`, and `src/python/diagram_render/` | [SVG](svg.md) |
| Testing | `tests/` structure, fixtures, and test boundaries | [Testing](testing.md) |
| Beams | `src/python/assembly/beam.py` and beam primitives, lamination, and splicing | [Beams](beams.md) |
| Beds | Bed and frame assemblies | [Beds](beds.md) |
| Components | `src/python/templates/` and reusable PML components | [Components](components.md) |
| Defaults | `machines/`, `src/python/config/`, and tools that set project defaults | [Defaults](defaults.md) |

---

## Core Principles (Quick Reference)

### Always Go Through RemovalIntent IR

**Wrong:**
```python
hints = convert_ast_to_hints_directly(ast)
```

**Correct:**
```python
intents = ast_to_removal_intents(ast)
hints = removal_intents_to_hints(intents)
```

### Don't Mutate Frozen Dataclasses

**Wrong:**
```python
item.geometry.data["w_mm"] = 100
```

**Correct:**
```python
new_item = replace(item, geometry=Geometry(data={**item.geometry.data, "w_mm": 100}))
```

### Semantic Equivalence, Not Syntax Preservation

**Wrong:**
```python
assert format_pml(parse_pml(pml_input)) == pml_input
```

**Correct:**
```python
assert parse_pml(format_pml(ast1)) == ast1
```

---

## Error Philosophy

| Category | Behavior | Use When |
|----------|----------|----------|
| Hard error | Raise exception | Invalid input, constraint violation |
| Soft failure | Return empty + flag | Optional operation, absence acceptable |
| Never allowed | Silent partial output | — |

Error messages MUST include: what failed, what constraint was violated, actual vs expected. See [error_conventions.md](../../policy/python/error-conventions.md) for format details.

---

## Safety-Critical Constraints

Some invariants protect against real-world harm — data loss, hardware damage, machined part rejected, tool collision. These get stricter treatment than ordinary invariants:

- **Hard error on violation** — never warn-and-continue. Pipeline halts.
- **Post-execution verification** — output is checked against the constraint, not just trusted from the generation logic. Belt and suspenders.
- **Labeled in invariants** — the subsystem invariant file marks the safety level explicitly so future maintainers understand the stakes.

Examples in this codebase: bounds containment (a removal intent outside the panel cuts the table), depth limits (cutting through clamps), tool/material compatibility, layer-collision checks in nested assemblies. When adding a new constraint, decide upfront whether it's safety-critical and label accordingly.

---

## Amendment Process

If a new feature "needs" to violate an invariant:

1. **STOP** — do not work around it locally
2. Determine if the invariant is wrong or the feature design is wrong
3. If invariant needs change: amend the subsystem invariant file explicitly
4. Update this README if it affects global axioms
5. Coordinate code changes with documentation update

**Invariant:** Any change that violates a subsystem invariant must update that invariant file in the same commit.

Invariant violations are design bugs, not implementation bugs.
