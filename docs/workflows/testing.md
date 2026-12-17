# Reviewing test coverage

Use this workflow for new behavior and when converting an existing area under [#270](https://github.com/qprime/mill_ui/issues/270). Keep the [testing invariants](../invariants/testing.md) in force.

## Plan before reading the tests

Start with the [architecture map](../contracts/architecture.md), contracts, invariants and production code. Use the relevant decisions and history to settle ambiguous cases. Record unresolved decisions in the owning issue. For each requirement, write the input, expected observation, reason and closest boundary that can prove it. Derive the expected result independently of the implementation.

| Level | Review |
| --- | --- |
| Domain | Which rules, units, physical constraints and general properties must hold? |
| Interface | Check valid and invalid partitions, limits and neighboring values, defaults, side effects, errors and resulting state. |
| Control flow | Inventory functions, meaningful decisions, exceptional exits, loop counts including zero and one, state transitions and recovery. |
| Data flow | Trace identities, units and values across transformations and at the real receiver, including native ownership and representation. |
| System | Check representative workflows, failures and final artifacts in simulation. Include negative controls for high-risk checks and run applicable native sanitizers. |

For each function, record direct proof, proof through a caller, a gap, or an exclusion with a reviewed reason. Link the requirement to its assertion and run result. Treat dynamic dispatch, overload signatures, headers compiled in different configurations and generated paths explicitly. A line hit alone proves no output. Revisit affected plans whenever inputs, behavior or dependencies change.

## Place and reconcile checks

Group pytest cases by purpose under `tests/{unit,component,integration,system}/<owner>/` as each area moves. Keep native cases in `src/cpp/tests`. The shipped marker and recipe gate remain separate. Give a requirement a stable name such as `domain.offset.bounds` independent of the pytest path. Keep parameter IDs deterministic. Record moves, splits and merges in the issue with the previous and current case IDs and the assertions they protect.

Compare planned observations with the old tests. For example, two rectangle expansion cases using identical inputs and checking only area can become one that checks area, exact bounds and input preservation. A separate check for shrinking a hole must survive unless the replacement also proves that behavior. A translation can preserve area while changing every edge. Demonstrate detection with a temporary fault and rerun clean.

Delete superseded tests, unused fixtures and old discovery rules in the same change. Review changes to the current inventory against the plan. Lower counts are acceptable. Explain each removed protection, including any superseded contract. Keep the original source in Git only.

## Ownership during conversion

Paths below are relative to `src/python/` unless specified. Assign new paths to an owner in the same change.

| Issues | Scope |
| --- | --- |
| #273 | core, domains, cam/{primitives,shape,transforms,types}.py |
| #274 | pml, layout_ast, templates including template data, product_catalog, tests/fixtures/pml_round_trip |
| #275–277 | generators, assembly, resolution, nesting, tests/fixtures/assemblies |
| #278–279 | machines/, config, cam/{model,config.py,compilation.py,pipeline.py}, ir, adapters except layoutast_to_ir, validation except recipe and artifact checks |
| #280–282 | remaining cam except plots, src/cpp including headers, binding, algorithms, CMake and native tests, G-code and toolpath validators |
| #283–284 | diagram_ir, diagram_render, export, adapters/layoutast_to_ir.py, cam plots, SVG validation, tests/fixtures/blueprint_golden, cli except recipe verification |
| #285 | tools/, recipes/ including preparation, outputs and catalog, cli/recipes.py, validation/{recipe_docs,recipes}.py, shared fixtures, test configuration and hooks |

The owner of the observed behavior reviews each existing test and any associated helpers. Review policy exemplars separately as instructional material. They are outside the application build. Account for changes since the starting tag with `git diff --name-status pre-test-migration-d902a264`.

## Complete the change

Run the [full verification workflow](implement.md#verify-a-change) after every completed change. Compare complete selections, attempts, errors, skips and results against reviewed expectations. Compare coverage only across matching builds and source scopes. A successful regression run leaves any unassessed behavior open. Report the commit, observations gained or retired, outstanding decisions and verification evidence in the issue.

To inspect a removed test without restoring a legacy suite, use `git show pre-test-migration-d902a264:tests/test_domain.py`. For an immediate rollback, revert the relevant commits in reverse order and verify again.

## Reviewed selections

[The current selection](../../verification/cases.json) lists native case names and recipe directories. Each pytest module has a case count and SHA-256 of its sorted full node IDs, including parameters, joined with a newline and no trailing newline (UTF-8). Default and shipped selections are disjoint. Retain the individual IDs and outcomes in each run. Review the changed IDs before updating the corresponding entries. Never refresh expectations automatically after a failure.

## Verify a checkout

Use CPython 3.12 on Linux with Git, GCC 14, CMake 3.21 or newer, Cairo, clang-format 18 and clang-tidy 18. From the repository root, create and activate the virtual environment from the [quick start](../../README.md#quick-start). Install the verification dependencies before configuring the extension.

```sh
python -m pip install -c verification/constraints.txt -e '.[dev]'
cmake -S src/cpp -B build/cpp -Dpybind11_DIR="$(python -m pybind11 --cmakedir)"
cmake --build build/cpp
cmake --install build/cpp --prefix "$PWD/src/python"
python tools/verify.py
```

Run the same verification command after every completed change. After modifying native sources, rebuild and reinstall first. A fresh verification rebuilds the native target, compares its digest to the extension loaded by pytest, runs a separate sanitizer configuration and checks CTest plus individual doctest results. Doctest 2.4.11 is fetched by CMake. The [native policy workflow](../cpp-build.md#c-policy) applies when policy inputs change. After a refactor run `python tools/run_duplication.py` on the affected files and review the findings.

Each invocation prints a new directory under `build/verification`. Read the stage logs, both pytest reports including assertion failures in the logs, native XML, observed selections and decision together. Check the command's exit status and the current decision. An interrupted run or missing decision provides no approval. The verdict covers regressions only. During migration, track unresolved requirements in the area issue.

For a deliberate inventory change compare the full IDs against the previous run, explain the change in the issue and update only the affected entries in `verification/cases.json` from `observed.json`. Review and rerun. Never replace the manifest with an unreviewed discovery result. The last two pytest selections must partition the same suite. All phases must pass exactly once.
