#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")/.."
PYTHON="${AI4SWE_PYTHON:-python3}"
"$PYTHON" -c 'import sys; assert sys.version_info >= (3,11), "Python 3.11+ is required"'
"$PYTHON" -m venv .venv
.venv/bin/python -m pip install -e '.[tools,dev,sandbox]'
.venv/bin/python -m ai4swe sandbox prepare
.venv/bin/python -m playwright install chromium
.venv/bin/python -m pip freeze > requirements-lock.txt
