# C++ CAM engine test plan

Follow the [boundary contract](../contracts/native-boundary.md) and [C++ workflow](../cpp-build.md). The Python extension and C++ test executable compile separate copies of the engine source files. Review compiler commands from each target. Use a separate GCC build with `-DMILLUI_NATIVE_TESTS=ON -DCMAKE_CXX_FLAGS=--coverage`, CTest and the Python integration tests for the C++ bindings and planner. Check the imported module path against that build before executing tests. Keep ASan/UBSan in the separate test build.

| Source under src/cpp | C++ test executable | Python extension | Evidence |
| --- | --- | --- | --- |
| algo/format.cpp | 3/3 | 3/3 | Formatting, precision and error values in postprocessing and binding diagnostics |
| algo/geom2d.cpp | 11/11 | 11/11 | [Geometry](../../src/cpp/tests/test_geometry.cpp) and planner cases for degeneracy, loops, bounds and orientation |
| algo/plan_2d.cpp | 13/17 | 17/17 | [Planning](../../src/cpp/tests/test_plan_2d.cpp), [planner handoff](../../tests/integration/layout_to_native/test_planner.py) and [dispatch](planning-tests.md) cover spiral and raster, profiles, reversal, bore, drill, limits and failure propagation |
| algo/post_gcode.cpp | 7/11 | 11/11 | [Post](../../src/cpp/tests/test_post_gcode.cpp) and [move cases](../../tests/integration/native/test_moves.py) check every variant, modal words, feeds, precision, units and retracts |
| include/millui/native/algo/{format,geom2d}.hpp | 1/1 and 2/2 | 1/1 and 2/2 | Group repeated inline definitions by mangled symbol within each target. The remaining plan_2d, post_gcode and types headers supply declarations and value types observed by their consumers. |
| bindings/py/cam_native_pybind.cpp | Excluded by design | 28/29 | Exercise actual move dictionaries returned by each planner, malformed values, absent optionals, copied inputs and independent outputs. Python creates dwell moves. The C++ G-code emitter handles them even though the C++ toolpath planner never generates them. |

Counts are reached versus emitted production symbols from GCC 14 gcov JSON during the migration review. They include compiler-generated visitor call operators. Treat observations as the acceptance criteria. The CTest executable links three test translation units and the four core sources without pybind11. The verification runner checks individual doctest names, assertions, source freshness and the installed extension.

For the [move regression](https://github.com/qprime/mill_ui/issues/194), use a non-default safe Z of 7.25 mm. An omitted or null height must retract there before the next operation. Explicit zero must remain zero even though the footer subsequently retracts. Require nonempty values for each reachable field over real output, and distinct X and Y for a known drill location. Removing the cut feed assignment or emitting Y for rapid X must fail. The Python union, sparse encoder and dense C++ encoder have separate checks. The facade reports an unavailable extension without attempting an operation.
