#!/bin/bash
set -e

repo_root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
exec "$repo_root/.venv/bin/python" "$repo_root/tools/run_tests.py" "$@"
