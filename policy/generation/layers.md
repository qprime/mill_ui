# Mill UI native layers

The [architecture map](https://github.com/qprime/mill_ui/blob/main/docs/contracts/architecture.md) defines ownership across the compiler. The [native contract](https://github.com/qprime/mill_ui/blob/main/docs/contracts/native-boundary.md) defines the Python and C++ handoff.

| Layer | Responsibilities | Dependencies |
| --- | --- | --- |
| Python | Authoring, machine and cutter selection, semantic validation, pass dispatch and artifact writing | Calls the extension through `src/python/cam/native/core.py` |
| Binding | Convert projected values, enforce binding input preconditions and expose errors through pybind11 | Native algorithms and pybind11 |
| Native algorithms | Geometry, selected 2D toolpaths, and G-code formatting | Native value types and the standard library |

- Use C++20 under `src/cpp/`. Keep public headers under `include/millui/native/`, operation code under `algo/`, and doctest coverage under `tests/`. Follow the [local build and tooling gates](https://github.com/qprime/mill_ui/blob/main/docs/cpp-build.md#tooling-gates) for the project's compiler flags, clang tools, and test layout.
- Keep operation names and units consistent at the language boundary. Use value types for geometry and moves. The binding handles Python objects and leaves file handling and job configuration with Python.
