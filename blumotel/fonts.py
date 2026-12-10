"""Bundled fonts (all SIL Open Font License, see assets/fonts/OFL.txt).

* Anton            - tall poster headlines (song title, caption, wordmark)
* Crimson Text     - italic serif for the human touches ("by Kitty Ray", channel names)
* DM Sans          - every control and label (Regular + SemiBold)
* Anonymous Pro    - timecodes and small uppercase labels

On Windows and macOS the files are registered for this process only (no install, no admin rights), so Tk can use
them by family name. Anything that cannot be found falls back to the system font.
"""
from __future__ import annotations

import sys
from typing import Dict, List

from .config import resource_path

FILES = ("Anton-Regular.ttf", "CrimsonText-Italic.ttf", "DMSans-Regular.ttf", "DMSans-SemiBold.ttf",
         "AnonymousPro-Regular.ttf", "AnonymousPro-Bold.ttf")
FALLBACK = {"win32": "Segoe UI", "darwin": "Helvetica Neue"}.get(sys.platform, "DejaVu Sans")
MONO_FALLBACK = {"win32": "Consolas", "darwin": "Menlo"}.get(sys.platform, "DejaVu Sans Mono")
SERIF_FALLBACK = {"win32": "Georgia", "darwin": "Georgia"}.get(sys.platform, "DejaVu Serif")

DISPLAY = FALLBACK      # Anton
SERIF = SERIF_FALLBACK  # Crimson Text (italic)
BODY = FALLBACK         # DM Sans
SOFT = FALLBACK         # DM Sans SemiBold
MONO = MONO_FALLBACK    # Anonymous Pro
HEAD = DISPLAY          # older names
_FR_PRIVATE = 0x10


def font_paths() -> List[str]:
    d = resource_path("assets", "fonts")
    return [str(d / f) for f in FILES if (d / f).is_file()]


def path(name: str) -> str:
    """Path of a bundled TTF for drawing with Pillow: 'display', 'serif', 'body', 'soft', 'mono', 'mono_bold'."""
    idx = {"display": 0, "serif": 1, "body": 2, "soft": 3, "mono": 4, "mono_bold": 5}[name]
    return str(resource_path("assets", "fonts", FILES[idx]))


def _register_mac(paths) -> int:
    """macOS: register the TTFs for this process only via CoreText (no install, no admin)."""
    import ctypes
    import ctypes.util
    cf = ctypes.cdll.LoadLibrary(ctypes.util.find_library("CoreFoundation"))
    ct = ctypes.cdll.LoadLibrary(ctypes.util.find_library("CoreText"))
    cf.CFURLCreateFromFileSystemRepresentation.restype = ctypes.c_void_p
    cf.CFURLCreateFromFileSystemRepresentation.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_long, ctypes.c_bool]
    ct.CTFontManagerRegisterFontsForURL.restype = ctypes.c_bool
    ct.CTFontManagerRegisterFontsForURL.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p]
    added = 0
    for p in paths:
        raw = p.encode("utf-8")
        url = cf.CFURLCreateFromFileSystemRepresentation(None, raw, len(raw), False)
        if url and ct.CTFontManagerRegisterFontsForURL(url, 1, None):      # 1 = kCTFontManagerScopeProcess
            added += 1
    return added


def register_fonts() -> int:
    """Register the bundled fonts for this process (Windows and macOS). Returns how many were added."""
    if sys.platform == "darwin":
        try:
            return _register_mac(font_paths())
        except Exception:
            return 0
    if sys.platform != "win32":
        return 0
    added = 0
    try:
        import ctypes
        for p in font_paths():
            added += int(ctypes.windll.gdi32.AddFontResourceExW(p, _FR_PRIVATE, 0) > 0)
    except Exception:
        pass
    return added


def resolve_families(root=None) -> Dict[str, str]:
    """Pick the family names Tk can actually see; keep the fallback for any that are missing."""
    global DISPLAY, SERIF, BODY, SOFT, MONO, HEAD
    try:
        from tkinter import font as tkfont
        have = {f.lower(): f for f in tkfont.families(root)}
    except Exception:
        have = {}
    DISPLAY = have.get("anton") or FALLBACK
    SERIF = have.get("crimson text") or SERIF_FALLBACK
    BODY = have.get("dm sans") or FALLBACK
    SOFT = have.get("dm sans semibold") or BODY
    MONO = have.get("anonymous pro") or MONO_FALLBACK
    HEAD = DISPLAY
    return {"display": DISPLAY, "serif": SERIF, "body": BODY, "soft": SOFT, "mono": MONO}


def button_font(text: str = "") -> tuple:
    """(family, size) for pill buttons. Symbol-only labels use the system font (icons are drawn anyway)."""
    if text and all(ord(ch) > 0x2000 or ch.isspace() for ch in text):
        return FALLBACK, 11
    return SOFT, 11
