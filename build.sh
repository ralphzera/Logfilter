#!/usr/bin/env bash
# Gera dist/LogFilter (Linux/macOS). Para Windows use build.bat.
set -euo pipefail
cd "$(dirname "$0")"
python3 -m venv .venv-build
. .venv-build/bin/activate
pip install -q -r requirements-build.txt
pyinstaller --noconfirm --clean LogFilter.spec
echo "Pronto: $(pwd)/dist/LogFilter"
