# C++ build and policy

The C++ CAM engine is in `src/cpp/`. The Python wrapper is in `src/python/cam/native/`.

## 1. What this is

The engine uses C++20 for geometry calculations, toolpath planning and G-code generation. CMake builds the engine and its pybind11 bindings into a Python extension named `cam.native._native`.

`core.py` prepares the inputs for the C++ toolpath planner and converts the returned moves into `cam.moves` dataclasses. The G-code emitter converts the move sequence to text.

See the [Python interface contract](contracts/native-boundary.md) for ownership, units, and the move schema.

## 2. When to use it

- Produce pocket, profile, drilling, or bore toolpaths.
- Validate the C++ CAM engine build on a new platform or toolchain.
- Extend the C++ CAM engine with additional planners or geometry primitives.

## 3. How to build

Install the editable Python packages and pybind11 through the [quick start](../README.md#quick-start). Build and install the extension into the checkout with CMake. The shared library is gitignored.

```bash
source .venv/bin/activate
PYBIND11_DIR=$(python -c "import pybind11; print(pybind11.get_cmake_dir())")
cmake -S src/cpp -B build/cpp -Dpybind11_DIR="$PYBIND11_DIR"
cmake --build build/cpp
cmake --install build/cpp --prefix "$PWD/src/python"
```

`core.is_native_available()` returns `False` until the `.so` sits next to
`core.py`; every wrapper raises `RuntimeError` if called before then.

## 4. Layout

- [`geom2d.cpp`](../src/cpp/algo/geom2d.cpp) and [`geom2d.hpp`](../src/cpp/include/millui/native/algo/geom2d.hpp) — geometry primitives (convex
  inset, winding, z-levels). No planner or emission logic.
- `src/cpp/algo/plan_2d.cpp` — pocket / profile / drill / bore
  planners; consumes `geom2d`.
- `src/cpp/algo/post_gcode.cpp` — the G-code emitter (`std::visit`
  over the move variant).
- `src/cpp/include/millui/native/types.hpp` — shared FFI types and
  the `Move` variant.
- `src/cpp/bindings/py/cam_native_pybind.cpp` — dict ↔ struct
  conversion and module init.
- `src/python/cam/native/core.py` — Python wrapper for the C++ CAM engine.

## 5. Public surface

- `is_native_available()` — detect whether the extension loaded.
- `pocket_raster(shape, setup, ...)` — plan a pocket: spiral for a convex outline (a concave one raises `ValueError`), or a bounding-box raster.
- `profile_outline(shape, setup, ...)` — plan profile passes. Closed contours ramp
  along the boundary and retrace the ramp segments to the start at depth, then
  traverse the contour. Entry never shortcuts across a polygon corner.
- `drill_peck(points, setup, ...)` — plan peck drilling.
- `bore_helical(center, hole_d, setup, ...)` — plan a helical bore.
- `post_gcode(moves, ...)` — emit G-code from a move-dict sequence.

## 6. Tests

C++ unit tests use doctest (fetched via CMake `FetchContent`) and run
under CTest:

```bash
python tools/run_native_tests.py
```

This configures with `-DMILLUI_NATIVE_TESTS=ON`, builds the `native_tests`
target, and runs CTest. `src/cpp/tests/test_geometry.cpp` covers the `geom2d`
primitives; `src/cpp/tests/test_post_gcode.cpp` covers emitter behavior. The
end-to-end equivalence gate is the Python recipe suite
(`python -m cli.recipes`), which byte-compares every recipe's `.nc`
output.

## 7. Invariants & guardrails

- Requires a C++20 compiler and pybind11 headers.
- The Python wrapper raises `RuntimeError` if the extension is unavailable.
  Callers can check `is_native_available()` before invoking the engine.
- All geometry is in millimetres.
- Bindings are deterministic; no randomised behaviour inside C++ code.
- The build compiles clean under `-Wall -Wextra -Wpedantic -Werror`.

### Tooling gates

Formatting and static analysis run as pre-commit hooks, so a violation is
rejected at commit time. Both are pinned to clang 18 — a different major
version reformats correctly-formatted code and reports `--check` failures.
The wrappers enforce the pin: they prefer the version-suffixed binary
(`clang-format-18`) and exit with a version-mismatch error rather than
running an unpinned one.

| Gate | Config | Command |
|------|--------|---------|
| Formatting | [`src/cpp/.clang-format`](../src/cpp/.clang-format) (Google, IndentWidth 4, ColumnLimit 100) | `python tools/run_clang_format.py --check` |
| Static analysis | [`src/cpp/.clang-tidy`](../src/cpp/.clang-tidy) (`bugprone-*`, `cert-*`, `cppcoreguidelines-*`, `performance-*`, `readability-*`) | `python tools/run_clang_tidy.py` |
| Sanitizers | `-DMILLUI_NATIVE_SANITIZE=ON` (ASan + UBSan on `native_tests`) | `python tools/run_native_tests.py --sanitize` |

Sanitizers are on-demand rather than pre-commit; an instrumented build on
every commit is disproportionate for a tree this size. Every `.clang-tidy`
disable carries a one-line comment explaining it, per the guidelines.

## C++ policy

Mill UI uses the same neutral policy compiler as SentinelSender, with a C++20 / GCC / application profile and Mill UI's own layer and invariant context. The profile selects guidance for the C++ CAM engine and its bindings. See the [generation index](../policy/generation/index.md) before editing C++ and the [review index](../policy/review/index.md) before reviewing it.

From the repository root, install the pinned compiler into an isolated environment. It requires Git and Python 3.12 or later.

```sh
python3 -m venv build/polc-venv
build/polc-venv/bin/python -m pip install \
  'git+https://github.com/qprime/cpp-policy-compiler.git@50c974060401916ad8a3dacc658496fb2295f453'
build/polc-venv/bin/polc project build --root .
build/polc-venv/bin/polc project check --root .
```

Edit the authored [profile](../.polc/project.md), [layer rules](../.polc/context/layers.md), or [C++ invariants](../.polc/context/invariants.md) to change the C++ guidance. Regenerate both projections with `project build`. `project check` compares the checked-in projections with the locked inputs without writing files. Commit the context and generated changes together. Each projection includes a copy of the profile. [Generation profile](../policy/generation/configuration.md) · [Review profile](../policy/review/configuration.md)

To evaluate a compiler upgrade, install the candidate in a separate environment and run its `polc project diff --root .`. After reviewing the diff, `polc project accept --root .` updates the lock and both projections. Update the source pin in the profile and installation command in the same change.
