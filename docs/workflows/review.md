# Review and close out a change

## Review

1. Read the request or issue, the diff, and the affected [contracts](../contracts/README.md) and [invariants](../invariants/README.md). Apply the [Python review guidance](../../policy/python/index.md#review) or [C++ review guide](../../policy/review/index.md) for the changed code. For a specification, check that responsibility, scope, and acceptance criteria are clear.
2. Trace the normal and error paths through the changed entry points. Check the PML and artifact contracts, geometry and coordinate conventions, and preservation of safety checks as applicable. For intended recipe changes, compare the new SVG, NC, and metrics with the previous artifacts and account for the differences.
3. Report findings with the location, evidence, and consequence. Recheck substantive fixes and run the [applicable verification](implement.md#verify-a-change).

## Closeout

Summarize the outcome, checks run, and any outstanding integration or hardware evidence. Keep the commit scoped to the task and include affected specifications and generated outputs. Before closing a tracked issue, [reconcile the plan and results](testing.md#accept-a-revision). Include the commit SHA, verification results, any retired protections and outstanding limitations.
