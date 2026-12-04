# Python and native CAM boundary

The Python planner calls [`src/python/cam/native/core.py`](../../src/python/cam/native/core.py). The facade supplies normalized inputs to the pybind11 extension and converts native move dictionaries into the Python [`Move` types](../../src/python/cam/moves.py). The C++ binding owns conversion between Python dictionaries and the value types used by native algorithms. [Bindings](../../src/cpp/bindings/py/cam_native_pybind.cpp) · [Native types](../../src/cpp/include/millui/native/types.hpp) · [Build and tests](../cpp-build.md)

| Boundary | Contract |
| --- | --- |
| Inputs | Python resolves project, machine, and tool context before calling native operations. Bindings check their input representation and required numeric arguments. Geometry uses millimeters and applicable feeds use millimeters per minute. |
| Moves | Python uses typed move values internally. Across the binding, dictionaries carry a `kind` discriminator and fields for that move. C++ uses a variant of move types. Optional values map between `None` and `std::nullopt`. |
| Failure | Python reports an unavailable extension at the facade. Invalid binding inputs raise errors through pybind11. Preserve the cause where it is reported and keep a failed operation visible to the calling planner. |
| Ownership | Transfer data by value for these calls. Keep Python objects at the binding seam and C++ algorithms independent of pybind11. |
| Schema changes | Update both encoders and decoders for any changed field or move kind, then exercise the round trip and verify applicable emitted artifacts. |
