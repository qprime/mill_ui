# Reviewing test coverage

Use this workflow for changes that require [full verification](../../AGENTS.md#required-verification). For documentation alone, follow the [documentation checks](implement.md#documentation-checks). Keep the [testing invariants](../invariants/testing.md) in force.

## Plan before reading the tests

Start with the [architecture map](../contracts/architecture.md), contracts, invariants and production code. Use the relevant decisions and history to settle ambiguous cases. Record unresolved decisions in the owning issue. For each requirement, write the input, expected observation, reason and closest boundary that can prove it. Derive the expected result independently of the implementation.

| Level | Review |
| --- | --- |
| Domain | Which rules, units, physical constraints and general properties must hold? |
| Interface | Check valid and invalid partitions, limits and neighboring values, defaults, side effects, errors and resulting state. |
| Control flow | Inventory functions, meaningful decisions, exceptional exits, loop counts including zero and one, state transitions and recovery. |
| Data flow | Trace identities, units and values across transformations and at the real receiver, including ownership and representation in C++. |
| System | Check representative workflows, failures and final artifacts in simulation. Include negative controls for high-risk checks and run applicable C++ sanitizers. |

For each function, record direct proof, proof through a caller, a gap, or an exclusion with a reviewed reason. Link the requirement to its assertion and run result. Treat dynamic dispatch, overload signatures, headers compiled in different configurations and generated paths explicitly. A line hit alone proves no output. Revisit affected plans whenever inputs, behavior or dependencies change.

## Place and reconcile checks

Group pytest cases by purpose under `tests/{unit,component,integration,system}/<owner>/`. Keep C++ unit tests in `src/cpp/tests`. The shipped marker and recipe gate remain separate. Give a requirement a stable name such as `domain.offset.bounds` independent of the pytest path. Keep parameter IDs deterministic. Record moves, splits and merges in the issue with the previous and current case IDs and the assertions they protect.

Compare planned observations with the old tests. For example, two rectangle expansion cases using identical inputs and checking only area can become one that checks area, exact bounds and input preservation. A separate check for shrinking a hole must survive unless the replacement also proves that behavior. A translation can preserve area while changing every edge. Demonstrate detection with a temporary fault and rerun clean.

Delete superseded tests, unused fixtures and old discovery rules in the same change. Review changes to the current inventory against the plan. Lower counts are acceptable. Explain each removed protection, including any superseded contract. Keep the original source in Git only.

## Area plans

Paths below are relative to `src/python/` unless specified. Assign new paths to an owner in the same change.

| Area | Owners and required observations |
| --- | --- |
| A | [Geometry and transforms](geometry-tests.md) |
| B | [Authored inputs, templates and catalog](input-tests.md) |
| C | [Generators](generator-tests.md), [assembly and resolution](assembly-tests.md), [nesting](nesting-tests.md) |
| D | [Configuration](configuration-tests.md), [intent, validation and compilation](intent-tests.md) |
| E | [Planning](planning-tests.md), [C++ CAM engine and bindings](native-tests.md), [G-code](gcode-tests.md) |
| F | [Previews and exports](export-tests.md), [CLI and job artifacts](cli-tests.md) |
| G | [Recipes, verification tools and shared inputs](tooling-tests.md) |

The owner of the observed behavior reviews each existing test and any associated helpers. Review policy exemplars separately as instructional material. They are outside the application build. Check the diff against the last accepted revision for new or unowned paths.

## Complete the change

For changes requiring full verification, follow the [implementation workflow](implement.md#full-verification). Compare complete selections, attempts, errors, skips and results against reviewed expectations. Compare coverage only across matching builds and source scopes. A successful regression run leaves any unassessed behavior open. Report the commit, observations gained or retired, outstanding decisions and verification evidence in the issue.

To inspect a removed test without restoring a legacy suite, use `git show pre-test-migration-d902a264:tests/test_domain.py`. For an immediate rollback, revert the relevant commits in reverse order and verify again.

## Reviewed selections

[The current selection](../../verification/cases.json) lists C++ test case names and recipe directories. Each pytest module has a case count and SHA-256 of its sorted full node IDs, including parameters, joined with a newline and no trailing newline (UTF-8). Default and shipped selections are disjoint. Retain the individual IDs and outcomes in each run. Review the changed IDs before updating the corresponding entries. Never refresh expectations automatically after a failure.

## Verify a checkout

Use CPython 3.12 on Linux with Git, GCC 14, CMake 3.21 or newer, Cairo, clang-format 18 and clang-tidy 18. Start in the checkout root. Use the same compiler for configuration and subsequent builds. Git and network access are required to fetch doctest on the first run.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
export CXX=g++-14
python -m pip install -c verification/constraints.txt -e '.[dev]'
cmake -S src/cpp -B build/cpp -Dpybind11_DIR="$(python -m pybind11 --cmakedir)"
cmake --build build/cpp
cmake --install build/cpp --prefix "$PWD/src/python"
python tools/verify.py
```

After modifying C++ sources, rebuild and reinstall the extension before running the verifier. A fresh verification rebuilds the Python extension, compares its digest to the extension loaded by pytest, runs a separate sanitizer configuration and checks CTest plus individual doctest results. Doctest 2.4.11 is fetched by CMake. The [C++ policy workflow](../cpp-build.md#c-policy) applies when policy inputs change. After a refactor run `python tools/run_duplication.py` on the affected files and review the findings.

Each invocation prints a new directory under `build/verification`. Read the stage logs, both pytest reports including assertion failures in the logs, the C++ test results in XML, observed selections and decision together. Check the command's exit status and the current decision. An interrupted run or missing decision provides no approval. The verdict covers regressions only. Track unresolved requirements in the owning issue.

For a deliberate inventory change compare the full IDs against the previous run, explain the change in the issue and update only the affected entries in `verification/cases.json` from `observed.json`. Review and rerun. Never replace the manifest with an unreviewed discovery result. The last two pytest selections must partition the same suite. All phases must pass exactly once.

## Worked changes

**Tighten a parser rule.** For [#289](https://github.com/qprime/mill_ui/issues/289) trace both forms of a profile through parsing and formatting to the intent. An attached feature may omit the side and default to outside. A generator must supply one. An explicit invalid value must fail at its own field path. Check all three valid sides against a 2 mm cut after round-trip and exercise the invalid values in [profile side](../../tests/integration/pml/test_profile_side.py). Confirm the old parser accepts the bad example, fix the parser, update the input plan and review the changed IDs. Run full verification, inspect the new decision and link the passing CI run for that revision.

**Retire a duplicate.** The former shell tests repeated six domain factory examples. [Domain factories](../../tests/unit/domains/test_domain.py) already checked default circle size and area and the rounded and square corners. Move the custom 16-segment check and asymmetric center there. Check the area with just the two top corners rounded against the two missing circular segments. Keep the shell parsing and wall geometry in [resolution](../../tests/integration/resolution/test_shell.py). Delete the duplicate class. Review both selections and confirm the retained assertions in a fresh run.

## Accept a revision

For the same revision compare the local decision with [the clean CI workflow](../../.github/workflows/verify.yml). Confirm the checkout has no additional changes and the decision records the intended commit and unchanged inputs. A decision from a pre-commit run names its base commit. Rerun on the committed tree for release acceptance. Record suite totals, duration, exclusions, newly exposed failures and the evidence links in the issue. A partial run or an unexplained change in protection blocks acceptance.

Review simulation outputs through the [CLI checks](cli-tests.md) for milling, nesting and pen jobs. Check the selected machine, working origin, depths, sheet and tool associations, motion, previews and review records. The shipped selection validates installed defaults separately. Physical setup and operator approval remain necessary before machining.
