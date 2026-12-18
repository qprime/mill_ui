# Python interface to the C++ CAM engine

The [Python wrapper](../../src/python/cam/native/core.py) prepares geometry and tool settings for the C++ CAM engine. The [pybind11 bindings](../../src/cpp/bindings/py/cam_native_pybind.cpp) expose the engine as the Python extension `cam.native._native` and translate between Python dictionaries and C++ values.

The wrapper converts toolpath results into Python [`Move` objects](../../src/python/cam/moves.py). For G-code generation, the engine accepts a sequence of moves and returns a string.

[C++ types](../../src/cpp/include/millui/native/types.hpp) · [Build and tests](../cpp-build.md)

| Boundary | Contract |
| --- | --- |
| Inputs | Python resolves project, machine, and tool context before calling the C++ CAM engine. Bindings check their input representation and required numeric arguments. Geometry uses millimeters and applicable feeds use millimeters per minute. |
| Moves | Python uses typed move values internally. Across the binding, dictionaries carry a `kind` discriminator and fields for that move. C++ uses a variant of move types. Optional values map between `None` and `std::nullopt`. |
| Failure | Python reports an unavailable extension at the facade. Invalid binding inputs raise errors through pybind11. Preserve the cause where it is reported and keep a failed operation visible to the calling planner. |
| Ownership | Transfer data by value for these calls. Keep Python objects at the binding seam and C++ algorithms independent of pybind11. |
| Schema changes | Update both encoders and decoders for any changed field or move kind, then exercise the round trip and verify applicable emitted artifacts. |
