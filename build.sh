#!/usr/bin/env bash
# One command from the downloaded file to the finished page.
#   CC_DATA_DIR=/path/to/data ./build.sh      (run ingest/load.py once first)
set -euo pipefail
: "${CC_DATA_DIR:?Set CC_DATA_DIR to the folder holding raw/ and the Python environment}"
export PYTHONIOENCODING=utf-8
BIN="$CC_DATA_DIR/.venv/Scripts"; [ -d "$BIN" ] || BIN="$CC_DATA_DIR/.venv/bin"
cd "$(dirname "$0")"
# The order is the point. Definitions are checked before any table is built, the alarm rule is tested
# before its alarms are quoted, and the page comes last so it can refuse to build on a claim that no
# longer holds.
echo "1/4 metric definitions"; "$BIN/python" metrics/compile.py --check
echo "2/4 models and tests";   (cd dbt && "$BIN/dbt" --quiet build --full-refresh --profiles-dir .)
echo "3/4 try to fool the scan"; "$BIN/python" checks/fool_the_scan.py
echo "4/4 claims and page";    "$BIN/python" export/export_site.py
