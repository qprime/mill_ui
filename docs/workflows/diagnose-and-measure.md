# Diagnose and measure

1. Record the input, expected result, actual result, tool revision, and relevant machine, tool, and cutting preset. Reduce the case while preserving the setup that produces the failure.
2. Find the first stage where results diverge using the [architecture map](../contracts/architecture.md). Inspect the resolved layout, semantic intent, planner output, or posted G-code and preview at that boundary. Use the [validation examples](../tasks.md#task-4-validate-at-ir-level) and [recipe diagnostics](../contracts/recipe_outputs.md#what-the-gate-reports) as applicable.
3. Reproduce the issue through the same entry point. Write diagnostic artifacts to a separate output directory. After fixing the owning stage, rerun the reproduction and [applicable checks](implement.md#verify-a-change).

For performance work, measure a representative input at the affected stage. Record revisions, inputs, environment, configuration, run counts, and timings. Compare the baseline and changed revision under the same conditions and check artifact equivalence when the expected behavior is identical.

For a problem with repository guidance, trace the route from [AGENTS.md](../../AGENTS.md) to the workflow or reference used. Correct the missing or conflicting instruction in its owning document.
