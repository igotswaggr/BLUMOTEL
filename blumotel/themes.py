"""Colours: the Theme dataclass, contrast helpers and Light/Dark detection.

The Studio interface takes its colours from the album cover (see studio_art.studio_theme); every colour pair
that carries text goes through ``ensure_contrast`` so text stays readable whatever the cover looks like.
"""
from __future__ import annotations

import sys
from dataclasses import dataclass
from typing import Callable, Dict, Optional, Tuple

MODE_LIGHT, MODE_DARK, MODE_SYSTEM = "Light", "Dark", "Match computer settings"
MODES = (MODE_LIGHT, MODE_DARK, MODE_SYSTEM)

INK = "#1B1820"       # text on light surfaces / on pastel fills
PAPER = "#F6F3F7"     # text on dark surfaces


# ------------------------------------------------------------------ colour maths
def hex_to_rgb(c: str) -> Tuple[int, int, int]:
    c = c.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def rgb_to_hex(rgb) -> str:
    return "#%02X%02X%02X" % tuple(max(0, min(255, int(round(v)))) for v in rgb)


def mix(a: str, b: str, t: float) -> str:
    """Blend: t=0 -> a, t=1 -> b."""
    ra, rb = hex_to_rgb(a), hex_to_rgb(b)
    return rgb_to_hex([ra[i] + (rb[i] - ra[i]) * t for i in range(3)])


def luminance(c: str) -> float:
    def ch(v):
        v /= 255.0
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (ch(v) for v in hex_to_rgb(c))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(a: str, b: str) -> float:
    la, lb = luminance(a), luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def ensure_contrast(fg: str, bg: str, ratio: float) -> str:
    """Push ``fg`` away from ``bg`` (towards black or white) until ``ratio`` is met."""
    if contrast_ratio(fg, bg) >= ratio:
        return fg
    target = "#000000" if luminance(bg) > 0.4 else "#FFFFFF"
    for i in range(1, 41):
        cand = mix(fg, target, i / 40)
        if contrast_ratio(cand, bg) >= ratio:
            return cand
    return target


def best_text_on(bg: str) -> str:
    return INK if contrast_ratio(INK, bg) >= contrast_ratio(PAPER, bg) else PAPER


# ----------------------------------------------------------------------- theme
@dataclass(frozen=True)
class Theme:
    name: str
    dark: bool
    bg: str            # window background
    surface: str       # cards / entries / lists
    text: str
    muted: str
    accent: str        # pastel fill (primary buttons, selection, slider)
    accent_fg: str     # text on accent
    outline: str       # borders / focus rings
    hover: str         # hover fill for outline buttons
    select_bg: str
    select_fg: str
    disabled_fg: str
    disabled_bg: str
    error: str
    ok: str
    focus: str = "#000000"      # background tint of a focused text field (there are no outlines)
    rainbow: bool = False      # (unused; kept so older code reading .rainbow still works)

    def text_pairs(self):
        """(label, fg, bg, minimum ratio) for every text-bearing combination."""
        return [
            ("text/bg", self.text, self.bg, 4.5),
            ("text/surface", self.text, self.surface, 4.5),
            ("muted/bg", self.muted, self.bg, 4.5),
            ("muted/surface", self.muted, self.surface, 4.5),
            ("accent_fg/accent", self.accent_fg, self.accent, 4.5),
            ("select_fg/select_bg", self.select_fg, self.select_bg, 4.5),
            ("text/hover", self.text, self.hover, 4.5),
            ("text/focus", self.text, self.focus, 4.5),
            ("error/surface", self.error, self.surface, 4.5),
            ("error/bg", self.error, self.bg, 4.5),
            ("ok/surface", self.ok, self.surface, 4.5),
            ("disabled_fg/disabled_bg", self.disabled_fg, self.disabled_bg, 3.0),
            ("outline/bg", self.outline, self.bg, 3.0),
            ("outline/surface", self.outline, self.surface, 3.0),
        ]


DARK_TEXT = "#FFFFFF"  # dark mode body text: pure white-ish for comfortable reading on dark surfaces


def derive_theme(name: str, dark: bool, accent: str, *, bg=None, surface=None, text=None, muted=None,
                 accent_fg=None, outline=None) -> Theme:
    """Build a full Theme from an accent colour. Any explicit override (custom palettes) wins."""
    if dark:
        base = "#0F0E12"
        bg = bg or mix(base, accent, 0.07)
        surface = surface or mix(base, accent, 0.13)
        text = text or DARK_TEXT
        hover = mix(surface, accent, 0.28)
        outline = outline or ensure_contrast(accent, surface, 3.0)
    else:
        bg = bg or mix(accent, "#FFFFFF", 0.68)
        surface = surface or mix(accent, "#FFFFFF", 0.82)
        text = text or INK
        hover = mix(accent, "#FFFFFF", 0.45)
        if not outline:
            outline = ensure_contrast(mix(accent, "#000000", 0.30), surface, 3.0)
            outline = ensure_contrast(outline, bg, 3.0)
    if contrast_ratio(text, hover) < 4.5:               # keep hover fills readable for any custom colours
        hover = mix(hover, surface, 0.6)
    muted = muted or ensure_contrast(mix(text, bg, 0.12 if dark else 0.30), surface, 7.0 if dark else 4.5)
    if not dark:
        muted = ensure_contrast(muted, bg, 4.5)
    accent_fg = accent_fg or best_text_on(accent)
    disabled_bg = mix(surface, bg, 0.5)
    disabled_fg = ensure_contrast(mix(text, disabled_bg, 0.55), disabled_bg, 3.0)
    error = ensure_contrast("#FF8A80" if dark else "#B3261E", surface, 4.5)
    error = ensure_contrast(error, bg, 4.5)
    ok = ensure_contrast("#7FD8A0" if dark else "#1B6B3A", surface, 4.5)
    focus = mix(bg, accent, 0.30)
    for amount in (0.22, 0.15, 0.08, 0.0):                  # keep text readable on the focus tint for any palette
        if contrast_ratio(text, focus) >= 4.5:
            break
        focus = mix(bg, accent, amount)
    return Theme(
        focus=focus, name=name, dark=dark, bg=bg, surface=surface, text=text, muted=muted,
        accent=accent, accent_fg=accent_fg, outline=outline, hover=hover,
        select_bg=accent, select_fg=accent_fg, disabled_fg=disabled_fg,
        disabled_bg=disabled_bg, error=error, ok=ok,
    )


def blend_themes(a: Theme, b: Theme, t: float) -> Theme:
    """Linear colour blend a->b (t 0..1) used for the smooth palette cross-fade."""
    from dataclasses import fields, replace
    t = max(0.0, min(1.0, t))
    changes = {}
    for f in fields(Theme):
        va, vb = getattr(a, f.name), getattr(b, f.name)
        if isinstance(va, str) and isinstance(vb, str) and va.startswith("#") and vb.startswith("#"):
            changes[f.name] = mix(va, vb, t)
    return replace(b, **changes)


# ------------------------------------------------------------------ mode logic
def normalize_mode(mode: Optional[str]) -> str:
    return mode if mode in MODES else MODE_SYSTEM


def detect_system_dark(reader: Optional[Callable[[], int]] = None, platform: Optional[str] = None,
                       runner=None) -> Optional[bool]:
    """True/False for the OS dark/light appearance, ``None`` if it cannot be detected.

    Windows: reads HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Themes\\Personalize\\AppsUseLightTheme.
    macOS: ``defaults read -g AppleInterfaceStyle`` (prints "Dark" in dark mode, fails in light mode).
    ``reader``/``platform``/``runner`` are injectable for tests.
    """
    plat = platform or sys.platform
    try:
        if reader is None and plat == "darwin":
            import subprocess
            run = runner or subprocess.run
            res = run(["defaults", "read", "-g", "AppleInterfaceStyle"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=3)
            return res.returncode == 0 and "dark" in (res.stdout or "").lower()
        if reader is None and plat != "win32":
            return None
        if reader is None:
            import winreg  # Windows only
            key = winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
            )
            try:
                value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            finally:
                winreg.CloseKey(key)
        else:
            value = reader()
        return int(value) == 0
    except Exception:
        return None


def detect_taskbar_dark(reader: Optional[Callable[[], int]] = None, platform: Optional[str] = None,
                        runner=None) -> Optional[bool]:
    """Is the taskbar/Dock dark? Picks the logo colour for the window/taskbar icon.

    Windows keeps the taskbar ("Windows mode") separate from apps ("app mode"), so this reads
    HKCU\\...\\Themes\\Personalize\\SystemUsesLightTheme (falling back to AppsUseLightTheme).
    macOS: the Dock follows the system appearance, same as ``detect_system_dark``.
    """
    plat = platform or sys.platform
    if reader is not None:
        try:
            return int(reader()) == 0
        except Exception:
            return None
    if plat != "win32":
        return detect_system_dark(platform=plat, runner=runner)
    try:
        import winreg  # Windows only
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize")
        try:
            try:
                value, _ = winreg.QueryValueEx(key, "SystemUsesLightTheme")
            except OSError:
                value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
        finally:
            winreg.CloseKey(key)
        return int(value) == 0
    except Exception:
        return None


def resolve_dark(mode: str, system_dark: Optional[bool]) -> bool:
    """Light -> False, Dark -> True, Match computer -> OS value, falling back to Light."""
    mode = normalize_mode(mode)
    if mode == MODE_DARK:
        return True
    if mode == MODE_LIGHT:
        return False
    return bool(system_dark)
