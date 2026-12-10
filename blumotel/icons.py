"""Crisp, anti-aliased icons for the interface.

Tk's canvas draws shapes without anti-aliasing on Windows, so small circles and strokes look jagged. Every icon
here is drawn with Pillow at 4x size and scaled down (smooth edges), then shown as a transparent picture.

``icon(name, size, color, circle=None)`` returns a PIL image (cached); ``tk_icon(...)`` the matching Tk picture
(None when there is no display, so callers can fall back to plain canvas drawing).
``shape(kind, w, h, color, ...)`` draws smooth pills / circles for the small controls (switches, toggles).
"""
from __future__ import annotations

import math
from functools import lru_cache
from typing import Dict, Optional, Tuple

from PIL import Image, ImageChops, ImageDraw

from .themes import hex_to_rgb

SS = 4                                   # supersampling factor
NAMES = ("play", "pause", "download", "cut", "crop", "spark", "list", "edit", "gear", "sun", "moon", "check", "chev_l", "chev_r", "star",
         "heart", "note", "none", "plus", "caret", "blank")
TEXT_ICONS = {"◀": "chev_l", "▶": "chev_r", "★": "star", "♥": "heart", "♪": "note",
              "∅": "none", "+": "plus"}


def _rgba(color: str, a: int = 255) -> Tuple[int, int, int, int]:
    return hex_to_rgb(color) + (a,)


def _line(d: ImageDraw.ImageDraw, pts, width: float, fill):
    """Polyline with round caps and joins."""
    d.line(pts, fill=fill, width=int(round(width)), joint="curve")
    r = width / 2
    for x, y in pts:
        d.ellipse((x - r, y - r, x + r, y + r), fill=fill)


def _glyph(d: ImageDraw.ImageDraw, mask: ImageDraw.ImageDraw, name: str, S: float, col):
    """Draw ``name`` into a box of side S (already supersampled). ``mask`` draws 'holes' (erased afterwards)."""
    c = S / 2
    w = S * 0.085                                    # standard stroke width
    if name == "play":
        a = S * 0.30
        d.polygon([(c - a * 0.62, c - a), (c - a * 0.62, c + a), (c + a * 0.95, c)], fill=col)
        d.line([(c - a * 0.62, c - a), (c - a * 0.62, c + a), (c + a * 0.95, c), (c - a * 0.62, c - a)],
               fill=col, width=int(S * 0.07), joint="curve")
    elif name == "pause":
        bw, bh = S * 0.09, S * 0.26
        for dx in (-0.11, 0.11):
            x = c + S * dx
            d.rounded_rectangle((x - bw, c - bh, x + bw, c + bh), radius=bw * 0.6, fill=col)
    elif name == "download":
        _line(d, [(c, c - S * 0.26), (c, c + S * 0.08)], w * 1.1, col)
        _line(d, [(c - S * 0.15, c - S * 0.06), (c, c + S * 0.09), (c + S * 0.15, c - S * 0.06)], w * 1.1, col)
        _line(d, [(c - S * 0.24, c + S * 0.26), (c + S * 0.24, c + S * 0.26)], w * 1.1, col)
    elif name == "cut":
        r = S * 0.11
        for sx in (-1, 1):
            ox, oy = c + sx * S * 0.17, c + S * 0.22
            d.ellipse((ox - r, oy - r, ox + r, oy + r), outline=col, width=int(w * 0.9))
            _line(d, [(ox - sx * r * 0.55, oy - r * 0.8), (c - sx * S * 0.20, c - S * 0.30)], w, col)
    elif name == "crop":
        a, b = S * 0.22, S * 0.32
        _line(d, [(c - a, c - b), (c - a, c + a), (c + b, c + a)], w * 1.05, col)
        _line(d, [(c - b, c - a), (c + a, c - a), (c + a, c + b)], w * 1.05, col)
    elif name == "spark":
        pts = []
        for i in range(64):
            t = i / 64 * 2 * math.pi
            # astroid-like four-point star
            x = c + S * 0.34 * math.copysign(abs(math.cos(t)) ** 3, math.cos(t))
            y = c + S * 0.34 * math.copysign(abs(math.sin(t)) ** 3, math.sin(t))
            pts.append((x, y))
        d.polygon(pts, fill=col)
        d.ellipse((c - S * 0.07, c - S * 0.07, c + S * 0.07, c + S * 0.07), fill=col)
    elif name == "list":
        for dy in (-0.2, 0, 0.2):
            y = c + S * dy
            d.ellipse((c - S * 0.27 - w / 2, y - w / 2 - S * 0.005, c - S * 0.27 + w / 2 + S * 0.01, y + w / 2), fill=col)
            _line(d, [(c - S * 0.12, y), (c + S * 0.27, y)], w, col)
    elif name == "edit":
        ang = math.radians(-45)
        ca, sa = math.cos(ang), math.sin(ang)
        rot = lambda x, y: (c + x * ca - y * sa, c + x * sa + y * ca)
        L, H = S * 0.26, S * 0.085
        d.polygon([rot(-L * 0.55, -H), rot(L, -H), rot(L, H), rot(-L * 0.55, H)], fill=col)          # body
        d.polygon([rot(-L * 0.75, -H), rot(-L * 1.25, 0), rot(-L * 0.75, H)], fill=col)               # tip
        mask.polygon([rot(L * 0.55, -H * 1.3), rot(L * 0.68, -H * 1.3), rot(L * 0.68, H * 1.3), rot(L * 0.55, H * 1.3)],
                     fill=255)                                                                          # ferrule gap
    elif name == "gear":
        teeth, ro, ri = 8, S * 0.36, S * 0.27
        pts = []
        for i in range(teeth):
            a0 = i * 2 * math.pi / teeth
            for da, r in ((-0.30, ri), (-0.17, ro), (0.17, ro), (0.30, ri)):
                a = a0 + da * 2 * math.pi / teeth * 1.6
                pts.append((c + math.cos(a) * r, c + math.sin(a) * r))
        d.polygon(pts, fill=col)
        d.ellipse((c - ri, c - ri, c + ri, c + ri), fill=col)
        h = S * 0.11
        mask.ellipse((c - h, c - h, c + h, c + h), fill=255)
    elif name == "sun":
        r = S * 0.15
        d.ellipse((c - r, c - r, c + r, c + r), fill=col)
        for i in range(8):
            a = i * math.pi / 4
            _line(d, [(c + math.cos(a) * S * 0.26, c + math.sin(a) * S * 0.26),
                      (c + math.cos(a) * S * 0.36, c + math.sin(a) * S * 0.36)], w * 0.95, col)
    elif name == "moon":
        r = S * 0.30
        d.ellipse((c - r, c - r, c + r, c + r), fill=col)
        o = S * 0.17
        mask.ellipse((c - r + o, c - r - o * 0.55, c + r + o, c + r - o * 0.55), fill=255)
    elif name == "check":
        _line(d, [(c - S * 0.24, c + S * 0.01), (c - S * 0.07, c + S * 0.18), (c + S * 0.26, c - S * 0.18)], w * 1.25, col)
    elif name in ("chev_l", "chev_r"):
        sx = -1 if name == "chev_l" else 1
        _line(d, [(c - sx * S * 0.09, c - S * 0.2), (c + sx * S * 0.11, c), (c - sx * S * 0.09, c + S * 0.2)], w * 1.2, col)
    elif name == "star":
        pts = []
        for i in range(10):
            a = -math.pi / 2 + i * math.pi / 5
            r = S * 0.38 if i % 2 == 0 else S * 0.16
            pts.append((c + math.cos(a) * r, c + S * 0.03 + math.sin(a) * r))
        d.polygon(pts, fill=col)
        d.line(pts + pts[:1], fill=col, width=int(S * 0.04), joint="curve")
    elif name == "heart":
        r = S * 0.155
        y = c - S * 0.07
        d.ellipse((c - 2 * r, y - r, c, y + r), fill=col)
        d.ellipse((c, y - r, c + 2 * r, y + r), fill=col)
        d.polygon([(c - 2 * r + S * 0.012, y + r * 0.35), (c + 2 * r - S * 0.012, y + r * 0.35), (c, c + S * 0.31)], fill=col)
    elif name == "note":
        r = S * 0.11
        hx, hy = c - S * 0.09, c + S * 0.20
        d.ellipse((hx - r * 1.2, hy - r, hx + r * 1.2, hy + r), fill=col)
        sx = hx + r * 1.2 - w / 2
        _line(d, [(sx, hy), (sx, c - S * 0.30)], w, col)
        d.polygon([(sx - w / 2, c - S * 0.32), (sx + S * 0.2, c - S * 0.18), (sx + S * 0.2, c - S * 0.06),
                   (sx - w / 2, c - S * 0.18)], fill=col)
    elif name == "none":
        r = S * 0.27
        d.ellipse((c - r, c - r, c + r, c + r), outline=col, width=int(w))
        _line(d, [(c - r * 0.72, c + r * 0.72), (c + r * 0.72, c - r * 0.72)], w, col)
    elif name == "plus":
        _line(d, [(c - S * 0.22, c), (c + S * 0.22, c)], w * 1.1, col)
        _line(d, [(c, c - S * 0.22), (c, c + S * 0.22)], w * 1.1, col)
    elif name == "caret":
        a = S * 0.14
        d.polygon([(c - a, c - a * 0.45), (c + a, c - a * 0.45), (c, c + a * 0.65)], fill=col)
        d.line([(c - a, c - a * 0.45), (c + a, c - a * 0.45), (c, c + a * 0.65), (c - a, c - a * 0.45)],
               fill=col, width=int(S * 0.04), joint="curve")
    # "blank": nothing (just the circle behind)


@lru_cache(maxsize=512)
def icon(name: str, size: int, color: str, circle: Optional[str] = None, glyph_scale: float = 1.0) -> Image.Image:
    """Transparent ``size`` x ``size`` icon in ``color``, optionally on a filled circle of colour ``circle``."""
    size = max(4, int(size))
    S = size * SS
    base = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    if circle:
        ImageDraw.Draw(base).ellipse((0, 0, S - 1, S - 1), fill=_rgba(circle))
    g = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    holes = Image.new("L", (S, S), 0)
    gs = int(S * glyph_scale)
    if gs != S:                                       # draw the glyph smaller, centred
        gi = Image.new("RGBA", (gs, gs), (0, 0, 0, 0))
        hi = Image.new("L", (gs, gs), 0)
        _glyph(ImageDraw.Draw(gi), ImageDraw.Draw(hi), name, gs, _rgba(color))
        off = (S - gs) // 2
        g.paste(gi, (off, off))
        holes.paste(hi, (off, off))
    else:
        _glyph(ImageDraw.Draw(g), ImageDraw.Draw(holes), name, S, _rgba(color))
    if holes.getbbox():
        a = ImageChops.subtract(g.getchannel("A"), holes)
        g.putalpha(a)                                 # a hole shows the circle (or what's behind) again
    out = Image.alpha_composite(base, g)
    return out.resize((size, size), Image.LANCZOS)


@lru_cache(maxsize=512)
def shape(kind: str, w: int, h: int, color: str, radius: Optional[float] = None, ring: Optional[str] = None,
          ring_w: float = 0) -> Image.Image:
    """Smooth filled shape: kind 'pill' (rounded rect, radius defaults to h/2) or 'circle'.
    ``ring`` draws an outer ring of that colour ``ring_w`` px wide (e.g. the white gap around a handle)."""
    w, h = max(2, int(w)), max(2, int(h))
    W, H = w * SS, h * SS
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    r = (h / 2 if radius is None else radius) * SS
    ins = ring_w * SS if ring else 0
    if ring:
        if kind == "circle":
            d.ellipse((0, 0, W - 1, H - 1), fill=_rgba(ring))
        else:
            d.rounded_rectangle((0, 0, W - 1, H - 1), radius=r, fill=_rgba(ring))
    box = (ins, ins, W - 1 - ins, H - 1 - ins)
    if kind == "circle":
        d.ellipse(box, fill=_rgba(color))
    else:
        d.rounded_rectangle(box, radius=max(0, r - ins), fill=_rgba(color))
    return img.resize((w, h), Image.LANCZOS)


_TK_CACHE: Dict[tuple, object] = {}


def _to_tk(key, make):
    if key in _TK_CACHE:
        return _TK_CACHE[key]
    try:
        from PIL import ImageTk
        ph = ImageTk.PhotoImage(make())
    except Exception:                                 # no display (tests) or Tk not ready
        return None
    if len(_TK_CACHE) > 800:
        _TK_CACHE.clear()
    _TK_CACHE[key] = ph
    return ph


def tk_icon(name: str, size: int, color: str, circle: Optional[str] = None, glyph_scale: float = 1.0):
    return _to_tk(("i", name, int(size), color, circle, glyph_scale),
                  lambda: icon(name, int(size), color, circle, glyph_scale))


def tk_shape(kind: str, w: int, h: int, color: str, radius: Optional[float] = None, ring: Optional[str] = None,
             ring_w: float = 0):
    return _to_tk(("s", kind, int(w), int(h), color, radius, ring, ring_w),
                  lambda: shape(kind, int(w), int(h), color, radius, ring, ring_w))


@lru_cache(maxsize=64)
def swatch(size: int, colors: Tuple[str, ...]) -> Image.Image:
    """Round colour swatch split into equal slices (the palette pill's dot)."""
    S = max(4, int(size)) * SS
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    n = max(1, len(colors))
    for i, c in enumerate(colors):
        d.pieslice((0, 0, S - 1, S - 1), -90 + 360 * i / n, -90 + 360 * (i + 1) / n, fill=_rgba(c))
    return img.resize((int(size), int(size)), Image.LANCZOS)


def tk_swatch(size: int, colors):
    colors = tuple(colors)
    return _to_tk(("w", int(size), colors), lambda: swatch(int(size), colors))
