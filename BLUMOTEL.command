#!/bin/bash
# =============================================================================
#  BLUMOTEL for macOS - double-click this file (first time: right-click > Open).
#  First time: installs FFmpeg (and Python with Tk if needed) with Homebrew,
#  downloads BLUMOTEL from GitHub into ~/Applications/BLUMOTEL, installs its
#  packages and creates ~/Applications/BLUMOTEL.app. After that it just opens
#  BLUMOTEL, which updates itself from GitHub every time it starts.
#  Or install from Terminal in one line (no download needed):
#    bash -c "$(curl -fsSL https://raw.githubusercontent.com/igotswaggr/BLUMOTEL/main/BLUMOTEL.command)"
#  Optional: put your credentials file next to this file, named  .env  (or _env).
# =============================================================================
REPO="igotswaggr/BLUMOTEL"
BRANCH="main"
DEST="$HOME/Applications/BLUMOTEL"
APP="$HOME/Applications/BLUMOTEL.app"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" 2>/dev/null && pwd)"
say() { printf '\n  %s\n' "$*"; }
fail() { say "[!] $*"; read -r -p "  Press Return to close." _ </dev/tty; exit 1; }
copy_env() {
  if [ -n "$HERE" ] && [ "$HERE" != "$DEST" ]; then
    if [ -f "$HERE/.env" ]; then cp "$HERE/.env" "$DEST/.env"; chmod 600 "$DEST/.env"
    elif [ -f "$HERE/_env" ] && [ ! -f "$DEST/.env" ]; then cp "$HERE/_env" "$DEST/.env"; chmod 600 "$DEST/.env"; fi
  fi
}

# ---- Already installed? Just open it (it checks GitHub for updates itself) ----
if [ -f "$DEST/launch.py" ] && [ -x "$DEST/.venv/bin/python" ]; then
  copy_env
  if [ -d "$APP" ]; then open "$APP"; else (cd "$DEST" && nohup .venv/bin/python launch.py >/dev/null 2>&1 &); fi
  exit 0
fi

say "Setting up BLUMOTEL in $DEST"

# ---- 1. Homebrew (used for FFmpeg and, if needed, Python + Tk)
BREW=""
for b in /opt/homebrew/bin/brew /usr/local/bin/brew; do [ -x "$b" ] && BREW="$b" && break; done
if [ -z "$BREW" ] && command -v brew >/dev/null 2>&1; then BREW="$(command -v brew)"; fi
if [ -z "$BREW" ]; then
  say "Homebrew is needed to install FFmpeg (and Python with Tk if your Mac lacks it)."
  read -r -p "  Install Homebrew now? It may ask for your Mac password. [y/N] " ans </dev/tty
  if [[ "$ans" =~ ^[Yy] ]]; then
    /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
    for b in /opt/homebrew/bin/brew /usr/local/bin/brew; do [ -x "$b" ] && BREW="$b" && break; done
  fi
fi
[ -n "$BREW" ] && eval "$("$BREW" shellenv)"

# ---- 2. Python 3.10+ that has Tk
ok_python() { "$1" -c "import sys, tkinter; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >/dev/null 2>&1; }
PY=""
for cand in python3 /opt/homebrew/bin/python3 /usr/local/bin/python3 /Library/Frameworks/Python.framework/Versions/Current/bin/python3; do
  c="$(command -v "$cand" 2>/dev/null || echo "$cand")"
  if [ -x "$c" ] && ok_python "$c"; then PY="$c"; break; fi
done
if [ -z "$PY" ] && [ -n "$BREW" ]; then
  say "[1/6] Installing Python with Tk..."
  "$BREW" install python@3.12 python-tk@3.12
  c="$("$BREW" --prefix)/bin/python3.12"
  [ -x "$c" ] && ok_python "$c" && PY="$c"
fi
[ -n "$PY" ] || fail "No Python 3.10+ with Tk was found. Install Python from https://www.python.org/downloads/macos/ (it includes Tk) and run this again."
say "[1/6] Python ready: $PY"

# ---- 3. FFmpeg
if command -v ffmpeg >/dev/null 2>&1 && command -v ffprobe >/dev/null 2>&1; then
  say "[2/6] FFmpeg ready."
elif [ -n "$BREW" ]; then
  say "[2/6] Installing FFmpeg..."
  "$BREW" install ffmpeg
else
  say "[2/6] FFmpeg was NOT installed (no Homebrew). Install it later with:  brew install ffmpeg"
fi

# ---- 4. BLUMOTEL files: from this folder, or downloaded from GitHub
mkdir -p "$DEST" || fail "Could not create $DEST"
if [ -n "$HERE" ] && [ -f "$HERE/blumotel_app.py" ]; then
  say "[3/6] Copying BLUMOTEL..."
  rsync -a --exclude '__pycache__' --exclude 'tests' --exclude 'tools' --exclude 'installer' --exclude '.git' \
        --exclude '.venv' --exclude '*.zip' "$HERE/" "$DEST/" || fail "Copying failed."
else
  case "$REPO" in *YOUR-GITHUB-USERNAME*) fail "This file does not know which GitHub repository to download from. Open it in TextEdit and set the REPO line (e.g. REPO=\"yourname/BLUMOTEL\").";; esac
  say "[3/6] Downloading BLUMOTEL from github.com/$REPO ..."
  TMP="$(mktemp -d)"
  curl -fsSL "https://codeload.github.com/$REPO/zip/refs/heads/$BRANCH" -o "$TMP/b.zip" || fail "Download failed. Check your internet connection and the REPO line."
  unzip -q "$TMP/b.zip" -d "$TMP/x" || fail "The download was damaged. Try again."
  TOP="$(find "$TMP/x" -mindepth 1 -maxdepth 1 -type d | head -n 1)"
  rsync -a --exclude 'tests' --exclude 'tools' --exclude 'installer' "$TOP/" "$DEST/" || fail "Copying failed."
  rm -rf "$TMP"
fi

# ---- 5. Credentials + Python packages
copy_env
if [ -f "$DEST/.env" ]; then say "[4/6] Credentials: $DEST/.env"; else say "[4/6] No .env yet - BLUMOTEL's \"Spotify setup\" button explains how to add one."; fi
say "[5/6] Installing Python packages (about a minute)..."
"$PY" -m venv "$DEST/.venv" || fail "Could not create the Python environment."
"$DEST/.venv/bin/python" -m pip install --disable-pip-version-check -q --upgrade pip >/dev/null 2>&1
"$DEST/.venv/bin/python" -m pip install --disable-pip-version-check -q -r "$DEST/requirements.txt" || fail "Package installation failed. Check your internet connection."

# ---- 6. BLUMOTEL.app (opens without a Terminal window; runs launch.py, which auto-updates)
say "[6/6] Creating BLUMOTEL.app..."
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cp "$DEST/assets/icon.icns" "$APP/Contents/Resources/icon.icns"
cat > "$APP/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleExecutable</key><string>BLUMOTEL</string>
  <key>CFBundleIconFile</key><string>icon</string>
  <key>CFBundleIdentifier</key><string>com.blumotel.app</string>
  <key>CFBundleName</key><string>BLUMOTEL</string>
  <key>CFBundleDisplayName</key><string>BLUMOTEL</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleVersion</key><string>4.0.0</string>
  <key>LSMinimumSystemVersion</key><string>10.13</string>
  <key>NSHighResolutionCapable</key><true/>
</dict></plist>
PLIST
cat > "$APP/Contents/MacOS/BLUMOTEL" <<'LAUNCH'
#!/bin/bash
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
cd "$HOME/Applications/BLUMOTEL" || exit 1
exec "$HOME/Applications/BLUMOTEL/.venv/bin/python" launch.py
LAUNCH
chmod +x "$APP/Contents/MacOS/BLUMOTEL" "$DEST/BLUMOTEL.command" 2>/dev/null
xattr -dr com.apple.quarantine "$DEST" "$APP" 2>/dev/null
osascript -e 'tell application "Finder" to make alias file to POSIX file "'"$APP"'" at desktop' >/dev/null 2>&1

say "Done! Opening BLUMOTEL... (next time open it from ~/Applications or the Desktop alias)"
open "$APP"
