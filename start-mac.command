#!/bin/bash
set -e
cd "$(dirname "$0")"
if ! command -v python3 >/dev/null; then echo "请先安装 Python 3.11 或更高版本"; exit 1; fi
[ -d .venv ] || python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r server/requirements.txt
python run_dev.py --open
