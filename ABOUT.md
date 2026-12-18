# About mill_ui

## Project Context

mill_ui was built solo over roughly three months as an AI-augmented engineering project. It serves a dual purpose: a production CAM tool used by TenneCNC LLC for real CNC work, and a worked demonstration of structured AI-collaborative software development.

The system is in active use. The recipes include real parts and shop workflows. IR checks and recipe regression checks catch design and compilation problems before they cost stock and machine time. [Recipe index](recipes/README.md)

## Why This Architecture

mill_ui uses explicit intermediate representations and targeted validation at each layer. Those boundaries give an assistant a way to diagnose a design problem before changing its source. [Architecture map](docs/contracts/architecture.md)

When an AI generates PML, the operator reviews the design in the SVG blueprint. The compiler checks machining intent and planned motion against the configured setup before emitting programs. The operator still verifies the physical setup and authorizes execution. [Architecture and handoff](docs/contracts/architecture.md#artifacts-and-execution-handoff)

## Development Methodology

The codebase enforces design discipline through documents and tooling rather than per-line code review:

- **Invariants** capture the guarantees each subsystem must preserve. Read the applicable entries before changing behavior. [System invariants](docs/invariants/README.md)
- **Repository instructions** link to the workflows for specifying, implementing, diagnosing, and reviewing changes. [AGENTS.md](AGENTS.md)
- **Contracts** document architecture, code ownership, and the interfaces the workflows verify. [Documentation map](docs/README.md)
- **Recipe verification** compares compiled artifacts with checked-in outputs. [Recipe output contract](docs/contracts/recipe_outputs.md)
- **PML-first principle** — Every machining capability must be expressible declaratively. Python-level generators without PML syntax are considered incomplete.

This approach scales human attention to the architectural and invariant level while AI handles the implementation level. The result is a codebase that demonstrates what AI-augmented engineering produces when architectural judgment and invariant discipline are treated as deliberate human contributions — every design decision, invariant, and validation rule in this system reflects that.

## Scope

What mill_ui does today:

- Single-sheet panel layouts via PML
- Multi-part nesting via `.nest.yml` (guillotine + maxrects)
- Full assembly system (boxes, carcasses, cubbies, beams) with interface-resolved joinery
- Multi-sheet partitioning when assemblies exceed a single sheet
- Nine machining feature types: profile (with tabs), pocket, surface facing, hole, engrave, bevel, chamfer, roundover, wave
- SVG and PDF blueprint export with dimensions
- Machine configuration (endmill library, feed rates, per-machine profiles)
- [C++ CAM engine](docs/cpp-build.md) for geometry calculations, toolpath planning and G-code generation. [Python bindings](docs/contracts/native-boundary.md)

What it deliberately doesn't do:

- General-purpose 3D CAM. [Supported heightfield relief carving](docs/contracts/heightfield.md)
- GUI editing (the input is declarative; visualization is read-only SVG)
- Adaptive clearing or trochoidal milling (the planner is geometric, not feed-optimized)

## Author

Stephen Quinlan — built mill_ui to run TenneCNC LLC's CNC operations and to explore what structured AI-collaborative development looks like when the goal is production-grade code, not demos.

Available for consulting on applied AI in industrial systems and AI-augmented engineering practice. See the repository owner profile for contact.
