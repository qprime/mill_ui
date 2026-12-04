# Repository Instructions

## Authority

- Follow the user's requirements and established architectural decisions. Raise conflicts before changing an affected design.
- Start with the [README](README.md#architecture) for product scope and pipeline entry points. Read the [system invariants](docs/invariants/README.md#subsystem-invariant-files) for every affected subsystem before changing behavior.
- Follow the [Python convention](docs/python_guidelines.md) and [project conventions](docs/dev_docs/project_conventions.md) when editing Python. For native code, start with the [C++ convention](docs/cpp/conventions.md) and its [C++20 guidance](docs/cpp/std/cpp20.md).

## Implementation

- Keep machining features expressible in [PML](pml/syntax_spec.md). Author layouts and nesting jobs through their [normal project workflows](docs/tasks.md#author-and-review-a-job).
- Preserve the `LayoutAST → RemovalIntent → Planner` boundary. Keep machining intent in the semantic layer and computed toolpath geometry in the planner.
- Make the smallest complete change through the normal entry points. Update the owning specification or invariant when behavior changes. Review and commit regenerated recipe artifacts with any change that affects them. [Recipe output rules](docs/recipe_outputs.md#the-rule)
- Use local compilation, artifact checks, and simulation for verification. Physical machine motion requires explicit operator authorization.

## Development workflows

- [Specify a change](docs/workflows/specify.md)
- [Implement a change](docs/workflows/implement.md)
- [Build and verify](docs/workflows/implement.md#verify-a-change)
- [Diagnose and measure](docs/workflows/diagnose-and-measure.md)
- [Review and close out a change](docs/workflows/review.md)
