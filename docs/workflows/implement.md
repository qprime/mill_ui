# Implement a change

1. Follow the [repository instructions](../../AGENTS.md). Use the [pipeline map](../../README.md#pipeline) and [invariant index](../invariants/README.md#subsystem-invariant-files) to find the affected implementation and contracts.
2. Reuse the current path from authored input to output. When adding a machining feature, update its PML syntax, parsing, formatting, resolution, and planning where applicable. Document the syntax and add or update a [recipe](../recipe_outputs.md#adding-a-recipe) that demonstrates it.
3. Exercise behavior at the IR level when it can prove the contract. Use the CLI and emitted artifacts when behavior depends on output or a handoff. Follow the [testing invariants](../invariants/testing.md) and use existing fixtures where they fit.
4. Update owning documentation. If recipe outputs or generated recipe docs change, [regenerate and review them](../recipe_outputs.md#commands), then run the recipe gate and include the affected outputs in the same commit.
5. Verify the change and [review the diff](review.md).

## Verify a change

Run the relevant checks from the repository root with the environment from the [quick start](../../README.md#quick-start). Use the repository wrappers for tests, lint, formatting, and type checks.

```sh
.venv/bin/python tools/run_tests.py tests/test_compositional_pml.py -x -q
.venv/bin/python tools/run_tests.py
.venv/bin/python tools/run_ruff.py
.venv/bin/python tools/run_ruff.py --format --check
.venv/bin/python tools/run_mypy.py
.venv/bin/python -m cli.recipes
```

The first command illustrates a focused test run. Choose a file that exercises the change. Use `tools/run_tests.py -m shipped_configuration` for shipped machine, tool, and preset checks. For native changes, see the [native tests](../../cam/native/README.md#6-tests) and [tooling gates](../../cam/native/README.md#tooling-gates). Use `tools/run_duplication.py` for duplication checks after refactors. The [pre-commit configuration](../../.pre-commit-config.yaml) applies mypy, native static checks for matching files, and the recipe gate.

For documentation changes, check links and verify the command examples and their paths. Run `git diff --check` on the final patch.
