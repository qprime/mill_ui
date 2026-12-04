# Mill UI native invariants

Read the affected entries in the [system invariant index](https://github.com/qprime/mill_ui/blob/main/docs/invariants/README.md#subsystem-invariant-files). The native extension operates on data prepared by the compiler. Preserve the `LayoutAST → RemovalIntent → Planner` flow and keep computed toolpath geometry in the planning layer.

- Preserve millimeter geometry, the addressed coordinate frame, and deterministic move ordering. Keep work-coordinate conversion and emitted precision aligned with the [G-code invariants](https://github.com/qprime/mill_ui/blob/main/docs/invariants/gcode.md).
- Preserve the distinction between rapid, marking or cutting, and retract moves, including optional axes and feed values. Use the [native boundary contract](https://github.com/qprime/mill_ui/blob/main/docs/contracts/native-boundary.md) for changes to fields or encodings.
- Verify edge and invalid-input cases in the native tests and check emitted artifacts through the [recipe gate](https://github.com/qprime/mill_ui/blob/main/docs/contracts/recipe_outputs.md) when output is affected.
