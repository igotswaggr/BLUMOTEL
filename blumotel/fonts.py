"""Bundled fonts: Exo Black for headings, Noto Sans Wancho for body text.

On Windows the TTF files are registered privately for this process (no install, no admin rights),
so Tk can use them by family name. If registration or lookup fails we fall back to Segoe UI.
Noto Sans Wancho only has a Regular face, so the UI never asks for bold body text (it would be synthesised).
"""
from __future__ import annotations

import sys
from typing import List

from .config import resource_path

HEAD_FILE = "Exo-Black.ttf"
BODY_FILE = "NotoSansWancho-Regular.ttf"
FALLBACK = {"win32": "Segoe UI", "darwin": "Helvetica Neue"}.get(sys.platform, "DejaVu Sans")
HEAD = FALLBACK      # family used for headings (set by resolve_families)
BODY = FALLBACK      # family used for body text
SOFT = None          # a real (not synthesised) semibold face for buttons, if the bundled Exo weights are visible

_FR_PRIVATE = 0x10


def font_paths() -> List[str]:
    """Every bundled TTF (Exo weights + Noto Sans Wancho), heading + body files first."""
    d = resource_path("assets", "fonts")
    first = [d / HEAD_FILE, d / BODY_FILE]
    rest = sorted(p for p in d.glob("*.ttf") if p not in first) if d.is_dir() else []
    return [str(p) for p in first + rest]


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


def resolve_families(root=None) -> tuple:
    """Pick the family names Tk can actually see; keep the fallback for any that are missing."""
    global HEAD, BODY, SOFT
    try:
        from tkinter import font as tkfont
        have = {f.lower(): f for f in tkfont.families(root)}
    except Exception:
        have = {}
    HEAD = have.get("exo black") or have.get("exo") or FALLBACK
    BODY = have.get("noto sans wancho") or FALLBACK
    SOFT = have.get("exo semibold") or have.get("exo bold") or have.get("exo medium")   # each weight is its own family on Windows
    return HEAD, BODY


def button_font(text: str = "") -> tuple:
    """(family, size) for the bubbly pill buttons: Exo SemiBold when available (rounder and friendlier
    than the body face), otherwise the body font. Never a synthesised bold.

    Symbol labels (arrows like \u25C0 \u25B6) use the system font, because neither bundled face has those glyphs."""
    if any(ord(ch) > 0x2000 for ch in text):
        return FALLBACK, 11
    if SOFT:
        return SOFT, 11
    return BODY, 12
