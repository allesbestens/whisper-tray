#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")/.."
export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PWD"
export TMPDIR="${TMPDIR:-${RUNNER_TEMP:-/tmp}}"
for path in tests/*.sh scripts/*.sh; do bash -n "$path"; done
python3 scripts/check_sources.py
python3 tests/test_seams.py
