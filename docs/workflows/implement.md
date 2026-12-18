# Implement a change

1. Follow the [repository instructions](../../AGENTS.md). Use the [architecture map](../contracts/architecture.md) and [invariant index](../invariants/README.md#subsystem-invariant-files) to find the affected code and contracts. Read the [Python policy](../../policy/python/index.md) or [C++ generation guide](../../policy/generation/index.md) for the languages in scope.
2. Reuse the current path from authored input to output. When adding a machining feature, update its PML syntax, parsing, formatting, resolution, and planning where applicable. Document the syntax and add or update a [recipe](../contracts/recipe_outputs.md#adding-a-recipe) that demonstrates it.
3. Start with the [area plans](testing.md#area-plans). Derive expected observations from the contract before reviewing existing checks. Exercise behavior at the IR level when it can prove the contract. Use the CLI and emitted artifacts when behavior depends on output or a handoff. Follow the [testing invariants](../invariants/testing.md) and use existing fixtures where they fit.
4. Update owning documentation. If recipe outputs or generated recipe docs change, [regenerate and review them](../contracts/recipe_outputs.md#commands), then run the recipe gate and include the affected outputs in the same commit.
5. Verify the change and [review the diff](review.md).

## Verify a change

Use the [repository rules](../../AGENTS.md#required-verification) to select the checks. The [GitHub workflow](../../.github/workflows/verify.yml) compares the entire push or pull request. It runs full verification when the comparison is unavailable. Use **Actions → Verify Mill UI → Run workflow** to request a full run manually.

### Documentation checks

For documentation-only edits, use a Python environment with `markdown-it-py==3.0.0`. Run these commands from the repository root.

```sh
git diff --check HEAD
python -B .github/check_docs.py
```

The checker verifies headings, fenced code blocks, local files and links to sections in the checked guides. Review edited commands, paths and agent instructions yourself. External URLs are outside this check. For a committed change, use `git diff --check BASE HEAD` with the revision before the change in place of `BASE`.

### Full verification

Run the [complete verification command](testing.md#verify-a-checkout) for final acceptance. Use individual wrappers below for focused diagnosis.

Use the [coverage review workflow](testing.md) to plan observations and reconcile added, moved and retired cases.

Run the relevant checks from the repository root with the environment from the [quick start](../../README.md#quick-start). Use the repository wrappers for tests, lint, formatting, and type checks.

```sh
.venv/bin/python tools/run_tests.py tests/integration/pml/test_compositional_pml.py -x -q
.venv/bin/python tools/run_tests.py
.venv/bin/python tools/run_ruff.py
.venv/bin/python tools/run_ruff.py --format --check
.venv/bin/python tools/run_mypy.py
.venv/bin/python -m cli.recipes
```

The first command illustrates a focused test run. Choose a file that exercises the change. Use `tools/run_tests.py -m shipped_configuration` for shipped machine, tool, and preset checks. For changes to the C++ CAM engine, see the [C++ unit tests](../cpp-build.md#6-tests) and [tooling gates](../cpp-build.md#tooling-gates). Use `tools/run_duplication.py` for duplication checks after refactors. The [pre-commit configuration](../../.pre-commit-config.yaml) applies mypy, C++ static checks for matching files, and the recipe gate.

Verify any changed C++ policy projection with `polc project check --root .`.

Run `git diff --check` on the final patch.
