#!/usr/bin/env bash
# Usage: run_isolated.sh {quick|full|real} --ref COMMIT --out DIRECTORY
# Or:    run_isolated.sh COMMIT TEST_DIRECTORY OUTPUT_DIRECTORY [pytest arguments...]
set -eu
here="$(cd -- "$(dirname -- "$0")" && pwd)"
exec "${MEMORIVE_TEST_PYTHON:-python}" -E -s -B "$here/isolated_run.py" "$@"
