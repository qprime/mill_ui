# Repository Instructions

## Authority

- Follow the user's requirements and established architectural decisions. Raise conflicts before changing an affected design.
- Consult the [README](README.md) for project scope and the [architecture map](docs/contracts/architecture.md) for code ownership and entry points. Read the applicable [contracts](docs/contracts/README.md) and [invariants](docs/invariants/README.md#subsystem-invariant-files) before changing behavior.

## Development policy

- For Python, follow the [Python policy](policy/python/index.md) for implementation and review.
- For C++, read the [generation index](policy/generation/index.md) before implementing a change and the [review index](policy/review/index.md) when reviewing it. Update C++ policy inputs under `.polc/` and follow the [policy maintenance workflow](docs/cpp-build.md#c-policy).
- Apply both policies and the [Python and C++ interface contract](docs/contracts/native-boundary.md) when a change crosses between Python and C++.

## Implementation

Use **C++ CAM engine** for the geometry, toolpath planning and G-code components together. Use **C++ toolpath planner** for the code that computes cutting paths and **Python extension** for the compiled module that exposes the engine to Python. Preserve literal names such as `cam.native._native` in commands and code references.

- Keep machining features expressible in [PML](docs/contracts/pml_syntax.md). Author layouts and nesting jobs through their [normal project workflows](docs/tasks.md#author-and-review-a-job).
- Preserve the `LayoutAST → RemovalIntent → Planner` boundary. Keep machining intent in the semantic layer and computed toolpath geometry in the planner.
- Make the smallest complete change through the normal entry points. Update the owning specification or invariant when behavior changes. Review and commit regenerated recipe artifacts with any change that affects them. [Recipe output rules](docs/contracts/recipe_outputs.md#the-rule)
- Update the architecture map in the same change when code ownership or a handoff changes. Follow the [test plan](docs/workflows/testing.md) before changing tests. Update affected observations, ownership and reviewed case IDs with the change. Retire duplicate checks and unused fixtures in the same commit.
- Choose the [verification level](#required-verification) from the complete change, including renamed and deleted files.
- Use local compilation, artifact checks, and simulation for verification. Physical machine motion requires explicit operator authorization.

## Development workflows

- [Specify a change](docs/workflows/specify.md)
- [Implement a change](docs/workflows/implement.md)
- [Maintain the test plan](docs/workflows/testing.md)
- [Build and verify](docs/workflows/implement.md#verify-a-change)
- [Diagnose and measure](docs/workflows/diagnose-and-measure.md)
- [Review and close out a change](docs/workflows/review.md)

## Required verification

**Documentation only.** Use the [documentation checks](docs/workflows/implement.md#documentation-checks) when every changed file is Markdown under `docs/` or one of `README.md`, `ABOUT.md`, `AGENTS.md`, `machines/README.md` and `tooling/README.md`. Review changed instructions and command examples for accuracy. Skip the build, regression suite and project analysis for these changes.

**Full verification.** Use the [Linux setup](docs/workflows/testing.md#verify-a-checkout) and run `python tools/verify.py` and the [project analysis](tooling/README.md) for all other changes, mixed changes, uncertain scope or an explicit request for full verification. This includes code, dependencies, workflows, tests, machine settings and all files under `.polc/`, `policy/` and `recipes/`, including Markdown.

Report which checks ran. For full verification, compare the fresh decision with CI for the same revision. Record failures, missing evidence and the iteration path. Verify fixes with a fresh run. Require a demonstrated need and repeatable improvement on representative inputs before optimizing.
