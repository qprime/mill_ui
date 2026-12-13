#!/usr/bin/env bash
# Invoked by verify.py. Keep independent checks running on failure.
set -uo pipefail
root=$PWD
py=$root/.venv/bin/python
profiles=$TOOLING_PROFILES/profiles/build
export CMAKE_BUILD_PARALLEL_LEVEL=3
export PYTHONPATH="$root/src/python:$root/build/tools/optional"
export PATH="$root/.venv/bin:$PATH"
export PYTHONDONTWRITEBYTECODE=1

/usr/bin/python3 -B - "$profiles/cpp-cmake" <<'PY'
import json, os, sys
from pathlib import Path
sys.path.insert(0,sys.argv[1])
from review import Review
run=Path(os.environ["RUN"])
runtime=json.loads(Path("tooling/default.json").read_text())["runtime"]
def run_group(folder, operation, checks):
    r=Review("Mill UI", ".", run/folder, runtime)
    if folder=="quality":
        r.data["profile"]="python-uv"
    for tool in (["cmake","c++","clang-format-18","clang-tidy-18"] if folder=="native" else ["ruff","mypy"]):
        r.version(tool)
    for key,area,cmd in checks:
        commands=[cmd]
        if key=="native":
            commands.extend([["build/cpp-tests/native_tests","--reporters=junit","--out="+str(r.raw/"native.xml")],
                             ["cmake","--install","build/cpp-tests","--prefix",str(Path("src/python").resolve())]])
        r.check(key,area,commands,"Project command succeeded.","Inspect the command log and rerun after correction.",junit=key=="native")
    (r.output/"views.json").write_text(json.dumps({"report.json":{"operation":operation,"scenario":"Tests"}}))
    r.finish()
py=".venv/bin/python"
run_group("native","Native C++ tests",[
    ("native","Native C++ tests",[py,"tools/run_native_tests.py"]),
    ("sanitize","ASan and UBSan",[py,"tools/run_native_tests.py","--sanitize"]),
    ("format","Clang format",[py,"tools/run_clang_format.py","--check"]),
    ("tidy","Clang tidy",[py,"tools/run_clang_tidy.py"]),
    ("policy","Policy freshness",["build/polc-venv/bin/polc","project","check","--root","."])])
run_group("quality","Python quality checks",[
    ("lint","Ruff lint",[py,"tools/run_ruff.py"]),
    ("format","Ruff format",[py,"tools/run_ruff.py","--format","--check"]),
    ("types","Mypy",[py,"tools/run_mypy.py"]),
    ("recipes","Recipe outputs",[py,"-m","cli.recipes"])])
PY
common=(--project "Mill UI" --target Skytech --revision "$REVISION")
suite=("$py" -B "$profiles/python-uv/pytest_review.py" "${common[@]}" --wrapper tools/run_tests.py)
"${suite[@]}" --suite "Default Python suite" --output "$RUN/default"
"${suite[@]}" --suite "Shipped configuration" --output "$RUN/shipped" -- -m shipped_configuration

# Each profiling job writes beside its input. Work from a fresh archive.
stage=$(mktemp -d) || exit 2
trap 'rm -rf -- "$stage"' EXIT
git archive "$REVISION" src machines pyproject.toml recipes/doors/{shaker_door,multi_panel_doors} |
    tar -x -C "$stage" || exit 2
cmake --install build/cpp-tests --prefix "$stage/src/python" || exit 2
cd "$stage" || exit 2
export PYTHONPATH=$stage/src/python
"$py" -B -c 'import cam.native._native as n, pathlib; assert pathlib.Path(n.__file__).is_relative_to(pathlib.Path.cwd())' || exit 2
label="$(c++ -dumpfullversion) GCC C++20 · default CMake build · pybind11 $("$py" -c 'import pybind11; print(pybind11.__version__)')"
"$py" -B "$profiles/python-uv/startup.py" cli.mill "${common[@]}" --compare-openblas --output "$RUN/startup"
for recipe in shaker_door multi_panel_doors; do
    if [[ $recipe == shaker_door ]]; then dest=shaker; name="Shaker door"; else dest=panels; name="Multi-panel doors"; fi
    dir="recipes/doors/$recipe"
    mv "$dir/output" "$stage/$dest-expected" || continue
    "$py" -B "$profiles/python-uv/diagnose.py" "${common[@]}" --include-source --import-control \
        --workload "$recipe-v1" --operation "$name" --focus cam/native/core.py:_dict_to_move \
        --scope "Compile $name from PML through Python and C++ to five output files." --source src/python \
        --output "$RUN/$dest" --build "$label" --extension cam.native._native --native \
        --py-spy "$root/build/tools/py-spy" --compare-output "$dir/output" "$stage/$dest-expected" cli.mill --recipe "$dir"
done
"$py" -B "$TOOLING_PROFILES/examples/mill-ui/batches.py" --build "$label" --target Skytech \
    --revision "$REVISION" --expected "$stage/panels-expected" --output "$RUN/batches"
