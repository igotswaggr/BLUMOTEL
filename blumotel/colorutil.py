"""Colour-picker maths and PIL image builders (no Tk). Hue 0..1, saturation 0..1, value 0..1."""
from __future__ import annotations

import colorsys
from typing import Tuple

from PIL import Image, ImageOps

from .themes import hex_to_rgb, rgb_to_hex


def hex_to_hsv(hex_color: str) -> Tuple[float, float, float]:
    r, g, b = (c / 255.0 for c in hex_to_rgb(hex_color))
    return colorsys.rgb_to_hsv(r, g, b)


def hsv_to_hex(h: float, s: float, v: float) -> str:
    r, g, b = colorsys.hsv_to_rgb(h % 1.0 if h != 1.0 else 1.0, max(0.0, min(1.0, s)), max(0.0, min(1.0, v)))
    return rgb_to_hex((r * 255, g * 255, b * 255))


def sv_from_point(x: float, y: float, w: float, h: float) -> Tuple[float, float]:
    """Pointer position inside the square -> (saturation, value). Left = white-ish, top = bright."""
    return max(0.0, min(1.0, x / max(1.0, w))), 1.0 - max(0.0, min(1.0, y / max(1.0, h)))


def point_from_sv(s: float, v: float, w: float, h: float) -> Tuple[float, float]:
    return s * w, (1.0 - v) * h


def hue_from_x(x: float, w: float) -> float:
    return max(0.0, min(1.0, x / max(1.0, w)))


def sv_image(hue: float, w: int, h: int) -> Image.Image:
    """Saturation/value square for one hue: white->hue left to right, transparent->black top to bottom."""
    base = Image.new("RGB", (w, h), hsv_to_hex(hue, 1.0, 1.0))
    white_alpha = ImageOps.invert(Image.linear_gradient("L").rotate(90).resize((w, h)))
    black_alpha = Image.linear_gradient("L").resize((w, h))
    img = Image.composite(Image.new("RGB", (w, h), "#FFFFFF"), base, white_alpha)
    return Image.composite(Image.new("RGB", (w, h), "#000000"), img, black_alpha)


def hue_bar_image(w: int, h: int) -> Image.Image:
    row = Image.new("RGB", (w, 1))
    row.putdata([tuple(int(c * 255 + 0.5) for c in colorsys.hsv_to_rgb(x / max(1, w - 1), 1.0, 1.0)) for x in range(w)])
    return row.resize((w, h))
