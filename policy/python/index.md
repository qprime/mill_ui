# Python policy

## Write or implement

- Read the [Python coding convention](standard.md) for the affected constructs and the [Mill UI conventions](project-conventions.md) for layer boundaries, dispatch, and deterministic geometry.
- Use the [error message convention](error-conventions.md) and [system invariants](../../docs/invariants/README.md) at affected validation boundaries.
- For a change that crosses into C++, read the [Python interface to the C++ CAM engine](../../docs/contracts/native-boundary.md) and the [C++ generation guide](../generation/index.md).

## Review

- Trace inputs and failures through the affected layer. Check immutable values, units, deterministic ordering, and preservation of the applicable invariants.
- Check that tests exercise the changed promise at the appropriate boundary. Run the applicable [verification commands](../../docs/workflows/implement.md#verify-a-change).
- For a cross-language change, apply the [C++ review guide](../review/index.md) as well.

## Maintain the policy

The Python policy lives in these tracked Markdown files. Update the owning convention and any affected examples together. If a rule is mechanically enforced, check its matching configuration in [`pyproject.toml`](../../pyproject.toml) and run the applicable wrapper.
