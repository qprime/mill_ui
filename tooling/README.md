# Project verification

The [pin](pin.json) locks the Analysis Profiles revision and contents. The project
owns the [plan](default.json) and local evidence. Run from the project root.
Read the command exit status and `build/tooling/default.latest`, which names the
directory inside `build/tooling/` containing `iteration.json`, `collection.log`,
and each bundle's report and evidence. Exit 1 indicates a failed check, 2 a gap
or invalid run. An interrupted or invalid run can leave an older pointer. Check the
printed directory and revision. Keep curated runs separately and prune unused
directories. No viewer or network service is needed for local verification.

To restore a missing profile cache, use Python 3.11+ and run
`python3 -B tooling/verify.py --install-from /path/to/analysis-profiles`
with [qprime/analysis-profiles](https://github.com/qprime/analysis-profiles)
checked out at the pinned SHA. Verification requires jsonschema 4.

## Skytech · Ubuntu Linux x86-64

For changes requiring [full verification](../AGENTS.md#required-verification), run
`python3 -B tooling/verify.py` from a clean checkout after the local commit.
Documentation-only changes skip project analysis. The full command runs the [collector](collect.sh)
using python-uv reporting for src/python with the existing CPython 3.12 .venv
and cpp-cmake for src/cpp with GCC, C++20, pybind11, CTest and doctest.
Keep the [existing wrappers](../docs/workflows/implement.md#verify-a-change),
Clang 18, policy environment and C++ dependencies. The build wrapper compiles
the C++ CAM engine and its Python bindings and CMake installs it under ignored src/python/cam/native.
Use the optional sheet music recipe pins in build/tools/optional and the
py-spy 0.4.4 executable at build/tools/py-spy. Version 0.4.1 intermittently
failed to detach during shutdown on this host. Keep sampler exit checks
enabled. To stage it, run `uv pip install --target build/tools/sampler py-spy==0.4.4`
then `install -m 0755 build/tools/sampler/bin/py-spy build/tools/py-spy`. Install the missing
svgelements and tinycss2 pins there using pip --target. Keep the existing
coverage settings and run the default and shipped selections separately.

Inspect the C++ test suite, sanitizers, policy, static checks, recipe outputs,
both pytest suites, CLI startup, two door recipes and parallel batches. Profiling
runs in an isolated source archive. No controller access or motion is involved.
