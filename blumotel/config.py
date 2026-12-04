"""Per-user configuration.

Settings: %APPDATA%\\BLUMOTEL\\preferences.json.  Credentials: a ``.env`` file in the BLUMOTEL application folder
(next to BLUMOTEL.exe). Secrets live only in that file on the user's own machine - never in the source or the EXE.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Dict, Optional

from .custom_palettes import sanitize_custom
from .metadata import DEFAULT_SUFFIX, MAX_SUFFIX_LEN
from .themes import ALL_PALETTE_NAMES, DEFAULT_PALETTE, MODE_SYSTEM, MODES, SPECIAL_PALETTES

ENV_KEYS = ("SPOTIFY_CLIENT_ID", "SPOTIFY_CLIENT_SECRET", "YOUTUBE_API_KEY")
EXPORT_MODES = ("Cover + audio", "Trim source video")
DEFAULT_EXPORT_MODE = EXPORT_MODES[0]

APP_DIR_NAME = "BLUMOTEL"
LEGACY_DIR_NAME = "BlumotelStudio"      # older versions stored settings here; preferences are migrated
ENV_FILENAMES = (".env", "_env")        # "_env" is accepted too (some browsers refuse to save dot-files)

ENV_TEMPLATE = """# BLUMOTEL credentials (stays on this computer - never share this file)
SPOTIFY_CLIENT_ID=
SPOTIFY_CLIENT_SECRET=
# Optional. Leave empty to search YouTube with yt-dlp instead (up to 100 results).
YOUTUBE_API_KEY=
"""


def _appdata_root(platform: Optional[str] = None) -> Path:
    """Per-user settings root: %APPDATA% (Windows), ~/Library/Application Support (macOS), ~/.config (Linux)."""
    if (platform or sys.platform) == "darwin":
        return Path.home() / "Library" / "Application Support"
    appdata = os.environ.get("APPDATA")
    return Path(appdata) if appdata else Path.home() / ".config"


def app_data_dir(base: Optional[str] = None, platform: Optional[str] = None) -> Path:
    """%APPDATA%\\BLUMOTEL on Windows, ~/Library/Application Support/BLUMOTEL on macOS, ~/.config/BLUMOTEL elsewhere."""
    return Path(base) if base else _appdata_root(platform) / APP_DIR_NAME


def frozen_app_folder(exe: Path, platform: Optional[str] = None) -> Path:
    """Folder that holds the app: next to BLUMOTEL.exe, or - on macOS - next to the BLUMOTEL.app bundle."""
    exe = Path(exe)
    if (platform or sys.platform) == "darwin":
        for i, part in enumerate(exe.parts):
            if part.endswith(".app"):
                return Path(*exe.parts[:i])
    return exe.parent


def app_dir() -> Path:
    """Folder the application lives in (next to BLUMOTEL.exe / BLUMOTEL.app when built, else the project folder)."""
    if getattr(sys, "frozen", False):
        return frozen_app_folder(Path(sys.executable).resolve())
    return Path(__file__).resolve().parent.parent


def migrate_legacy_settings() -> bool:
    """Copy preferences from the old BlumotelStudio folder the first time the new one is used."""
    new, old = app_data_dir(), _appdata_root() / LEGACY_DIR_NAME
    try:
        if (old / "preferences.json").exists() and not (new / "preferences.json").exists():
            new.mkdir(parents=True, exist_ok=True)
            (new / "preferences.json").write_bytes((old / "preferences.json").read_bytes())
            return True
    except OSError:
        pass
    return False


def resource_path(*parts: str) -> Path:
    """Locate bundled assets both from source and inside a PyInstaller bundle."""
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return root.joinpath(*parts)


def default_output_dir(platform: Optional[str] = None) -> str:
    return str(Path.home() / ("Movies" if (platform or sys.platform) == "darwin" else "Videos") / "BLUMOTEL")


def parse_env_text(text: str) -> Dict[str, str]:
    values: Dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip().lstrip("\ufeff")
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        v = v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
            v = v[1:-1]
        values[k.strip()] = v
    return values


def load_env(directory: Optional[Path] = None, environ=None, app_folder: Optional[Path] = None) -> Dict[str, str]:
    """Credentials, first match wins: real environment variables, then the .env in the application
    folder, then a .env in the per-user settings folder (legacy location)."""
    environ = os.environ if environ is None else environ
    app_folder = app_folder if app_folder is not None else app_dir()
    directory = directory if directory is not None else app_data_dir()
    values: Dict[str, str] = {}
    for folder in (app_folder, directory, _appdata_root() / LEGACY_DIR_NAME):
        for name in ENV_FILENAMES:
            f = Path(folder) / name
            try:
                if f.is_file():
                    for k, v in parse_env_text(f.read_text(encoding="utf-8", errors="replace")).items():
                        values.setdefault(k, v) if v else None
            except OSError:
                pass
    for k in ENV_KEYS:
        if environ.get(k):
            values[k] = environ[k]
    return {k: v for k, v in values.items() if k in ENV_KEYS and v}


def env_file_path() -> Path:
    """The credentials file in the application folder (``.env``, or ``_env`` if that is what exists)."""
    for name in ENV_FILENAMES:
        p = app_dir() / name
        if p.is_file():
            return p
    return app_dir() / ".env"


def ensure_env_template(directory: Optional[Path] = None) -> Path:
    directory = directory or app_dir()
    directory.mkdir(parents=True, exist_ok=True)
    p = directory / ".env"
    if not p.exists():
        p.write_text(ENV_TEMPLATE, encoding="utf-8")
    return p


# ------------------------------------------------------------------ preferences
DEFAULT_PREFS = {
    "palette": DEFAULT_PALETTE,
    "mode": MODE_SYSTEM,
    "suffix": DEFAULT_SUFFIX,
    "output_dir": "",
    "export_mode": DEFAULT_EXPORT_MODE,
    "fine_step_ms": 100,
    "custom_palettes": [],
    "animations": True,
    "export_sound": True,
    "auto_search": True,
    "auto_copy": True,
    "recent_exports": [],
    "clipped_ids": [],
}
MAX_RECENT = 5
MAX_CLIPPED = 5000


def sanitize_prefs(raw) -> dict:
    """Validate loaded preferences; anything invalid falls back to its default."""
    prefs = dict(DEFAULT_PREFS)
    prefs["custom_palettes"] = []
    if not isinstance(raw, dict):
        return prefs
    customs = sanitize_custom(raw.get("custom_palettes"))
    prefs["custom_palettes"] = [c.to_json() for c in customs]
    if raw.get("palette") in ALL_PALETTE_NAMES or raw.get("palette") in SPECIAL_PALETTES or raw.get("palette") in {c.name for c in customs}:
        prefs["palette"] = raw["palette"]
    if raw.get("mode") in MODES:
        prefs["mode"] = raw["mode"]
    if isinstance(raw.get("suffix"), str):
        prefs["suffix"] = raw["suffix"][:MAX_SUFFIX_LEN]   # empty string is a valid choice (no suffix)
    if isinstance(raw.get("output_dir"), str):
        prefs["output_dir"] = raw["output_dir"]
    if raw.get("export_mode") == "Spotify cover + audio":      # name used by earlier versions
        raw = {**raw, "export_mode": EXPORT_MODES[0]}
    if raw.get("export_mode") in EXPORT_MODES:
        prefs["export_mode"] = raw["export_mode"]
    if isinstance(raw.get("animations"), bool):
        prefs["animations"] = raw["animations"]
    if isinstance(raw.get("export_sound"), bool):
        prefs["export_sound"] = raw["export_sound"]
    for key in ("auto_search", "auto_copy"):
        if isinstance(raw.get(key), bool):
            prefs[key] = raw[key]
    rec = raw.get("recent_exports")
    if isinstance(rec, list):
        prefs["recent_exports"] = [r for r in rec if isinstance(r, dict) and isinstance(r.get("name"), str)
                                   and isinstance(r.get("time"), (int, float))][:MAX_RECENT]
    ids = raw.get("clipped_ids")
    if isinstance(ids, list):
        prefs["clipped_ids"] = [i for i in ids if isinstance(i, str) and i][-MAX_CLIPPED:]
    if raw.get("fine_step_ms") in (1, 10, 100, 1000):
        prefs["fine_step_ms"] = raw["fine_step_ms"]
    return prefs


class Preferences:
    def __init__(self, directory: Optional[Path] = None):
        self.dir = directory or app_data_dir()
        self.path = self.dir / "preferences.json"
        self.data = self.load()

    def load(self) -> dict:
        try:
            return sanitize_prefs(json.loads(self.path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            return sanitize_prefs(None)

    def save(self) -> bool:
        """Atomic write (temp file + replace) so a crash cannot leave a half-written file."""
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=str(self.dir), prefix="prefs-", suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(self.data, fh, indent=2, ensure_ascii=False)
            os.replace(tmp, self.path)
            return True
        except OSError:
            return False

    def get(self, key: str):
        return self.data.get(key, DEFAULT_PREFS.get(key))

    def custom_palettes(self):
        """name -> CustomPalette for every saved user palette."""
        return {c.name: c for c in sanitize_custom(self.data.get("custom_palettes"))}

    def update(self, **kw) -> None:
        self.data = sanitize_prefs({**self.data, **kw})
        self.save()
