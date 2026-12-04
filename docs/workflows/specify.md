# Specify a change

1. Read the request, the [architecture map](../contracts/architecture.md), the relevant [contracts](../contracts/README.md) and [invariants](../invariants/README.md), and the current implementation and tests. Check the [feature guide](../../recipes/feature_guide.md) and its recipes for existing capabilities.
2. Describe the desired behavior or the failure. For a bug, include a reproduction or the evidence that identifies the failing stage. Name the affected PML or nest inputs, machine configuration, artifact contracts, and sibling interfaces, as applicable.
3. Set observable acceptance criteria. Include relevant boundary cases such as unsafe feature geometry, rejected input, or a stale artifact. Identify what to verify at the IR, CLI, or artifact level and any evidence that requires simulation or supervised hardware.
4. Record lasting decisions in the owning specification or invariant and link it from the issue when applicable. Follow [Implement a change](implement.md) once the scope and acceptance criteria are clear.
