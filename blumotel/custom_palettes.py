"""User-made colour palettes (stored in preferences.json). Pure logic, no Tk."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional

from .themes import PALETTE_ACCENTS, SPECIAL_PALETTES, Theme, contrast_ratio, derive_theme

# (key, label shown in the editor)
# Colours the editor shows. (The app draws no outlines/borders, so there is no "Borders" colour to pick;
# ``outline`` is still stored/derived internally for the keyboard focus ring on buttons.)
FIELDS = (
    ("bg", "Background"),
    ("surface", "Cards"),
    ("text", "Text"),
    ("muted", "Secondary text"),
    ("accent", "Buttons & highlights"),
    ("accent_fg", "Button text"),
)
KEYS = tuple(k for k, _ in FIELDS) + ("outline",)
_HEX = re.compile(r"^#?([0-9a-fA-F]{6}|[0-9a-fA-F]{3})$")
MAX_NAME = 28


def normalize_hex(value: str) -> Optional[str]:
    """'#abc' / 'ABC' / '#AABBCC' -> '#AABBCC'; None if not a hex colour."""
    m = _HEX.match((value or "").strip())
    if not m:
        return None
    h = m.group(1).upper()
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return "#" + h


def default_colors(accent: str, dark: bool) -> Dict[str, str]:
    """Starting colours generated from one accent (what the editor pre-fills)."""
    t = derive_theme("tmp", dark, normalize_hex(accent) or "#CFC3EE")
    return {k: getattr(t, k) for k in KEYS}


@dataclass
class CustomPalette:
    name: str
    light: Dict[str, str] = field(default_factory=dict)
    dark: Dict[str, str] = field(default_factory=dict)

    @classmethod
    def from_accent(cls, name: str, accent: str) -> "CustomPalette":
        return cls(name, default_colors(accent, False), default_colors(accent, True))

    def colors(self, dark: bool) -> Dict[str, str]:
        mine = self.dark if dark else self.light
        base = default_colors(mine.get("accent") or self.light.get("accent") or "#CFC3EE", dark)
        base.update({k: v for k, v in mine.items() if k in KEYS and normalize_hex(v)})
        return {k: normalize_hex(v) or v for k, v in base.items()}

    def theme(self, dark: bool) -> Theme:
        c = self.colors(dark)
        return derive_theme(self.name, dark, c["accent"], bg=c["bg"], surface=c["surface"], text=c["text"],
                            muted=c["muted"], accent_fg=c["accent_fg"], outline=c["outline"])

    def to_json(self) -> dict:
        return {"name": self.name, "light": dict(self.light), "dark": dict(self.dark)}


def contrast_warnings(theme: Theme) -> List[str]:
    """Human-readable notes about unreadable combinations (shown in the editor, never blocking)."""
    checks = (("Text on background", theme.text, theme.bg, 4.5), ("Text on cards", theme.text, theme.surface, 4.5),
              ("Secondary text", theme.muted, theme.surface, 4.5), ("Button text", theme.accent_fg, theme.accent, 4.5))
    return [f"{label} is hard to read ({contrast_ratio(fg, bg):.1f}:1)" for label, fg, bg, need in checks
            if contrast_ratio(fg, bg) < need]


def sanitize_custom(raw) -> List[CustomPalette]:
    out: List[CustomPalette] = []
    seen = {n.lower() for n in PALETTE_ACCENTS} | {n.lower() for n in SPECIAL_PALETTES}
    if not isinstance(raw, list):
        return out
    for item in raw:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name", "")).strip()[:MAX_NAME]
        if not name or name.lower() in seen:
            continue
        sets = {}
        for mode in ("light", "dark"):
            src = item.get(mode) if isinstance(item.get(mode), dict) else {}
            sets[mode] = {k: normalize_hex(str(v)) for k, v in src.items() if k in KEYS and normalize_hex(str(v))}
        if not sets["light"].get("accent") and not sets["dark"].get("accent"):
            continue
        seen.add(name.lower())
        out.append(CustomPalette(name, sets["light"], sets["dark"]))
    return out


def validate_name(name: str, existing: Iterable[str], editing: Optional[str] = None) -> str:
    """Return an error message, or '' if the name is acceptable."""
    name = (name or "").strip()
    if not name:
        return "Give your palette a name."
    if len(name) > MAX_NAME:
        return f"Use {MAX_NAME} characters or fewer."
    taken = {n.lower() for n in PALETTE_ACCENTS} | {n.lower() for n in SPECIAL_PALETTES} | {n.lower() for n in existing if n != editing}
    if name.lower() in taken:
        return "That name is already used by another palette."
    return ""
