#!/bin/bash
# Build dist/BLUMOTEL.app with PyInstaller (windowed, custom icon). Double-click; first time right-click > Open.
cd "$(dirname "$0")" || exit 1
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
ok_python() { "$1" -c "import sys, tkinter; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >/dev/null 2>&1; }
PY=""
for cand in python3 /opt/homebrew/bin/python3 /usr/local/bin/python3; do
  c="$(command -v "$cand" 2>/dev/null || echo "$cand")"; if [ -x "$c" ] && ok_python "$c"; then PY="$c"; break; fi
done
[ -n "$PY" ] || { echo "Python 3.10+ with Tk not found. Run BLUMOTEL.command first."; read -r -p "Press Return." _; exit 1; }
"$PY" -m venv .build-venv || exit 1
.build-venv/bin/python -m pip install --upgrade pip
.build-venv/bin/python -m pip install --upgrade -r requirements.txt -r requirements-build.txt || { echo "Package install failed."; read -r -p "Press Return." _; exit 1; }
.build-venv/bin/python -m PyInstaller --noconfirm --clean BLUMOTEL_mac.spec || { echo "Build failed."; read -r -p "Press Return." _; exit 1; }
# the app looks for its credentials file next to BLUMOTEL.app
if [ -f .env ]; then cp .env dist/.env; elif [ -f _env ]; then cp _env dist/.env; fi
echo; echo "Built: dist/BLUMOTEL.app  (keep your .env next to it, in dist/)"
read -r -p "Press Return to close." _
