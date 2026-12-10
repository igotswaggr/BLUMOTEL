"""Crop maths for the Cut page. A crop is a rectangle (x, y, w, h) in source-video pixels (floats while
editing; ``to_pixels`` gives the even whole numbers FFmpeg needs)."""
from __future__ import annotations

from typing import Optional, Tuple

Rect = Tuple[float, float, float, float]

# (key, label). "orig" = the whole frame (no crop); "free" = any shape.
ASPECTS = (("orig", "Original"), ("9:16", "9:16"), ("4:5", "4:5"), ("1:1", "1:1"), ("16:9", "16:9"),
           ("free", "Free"))
MIN_FRACTION = 0.08          # smallest crop side, as a share of the frame's shorter side


def ratio(key: str, src_w: int, src_h: int) -> Optional[float]:
    """Width / height for an aspect key (None for 'free')."""
    if key == "free":
        return None
    if key == "orig":
        return src_w / src_h if src_h else None
    try:
        a, b = key.split(":")
        return float(a) / float(b)
    except (ValueError, ZeroDivisionError):
        return None


def full(src_w: int, src_h: int) -> Rect:
    return (0.0, 0.0, float(src_w), float(src_h))


def is_full(rect: Optional[Rect], src_w: int, src_h: int, tol: float = 2.0) -> bool:
    if rect is None:
        return True
    x, y, w, h = rect
    return x <= tol and y <= tol and w >= src_w - 2 * tol and h >= src_h - 2 * tol


def _clamp_pos(x, y, w, h, src_w, src_h) -> Rect:
    w, h = min(w, src_w), min(h, src_h)
    return (max(0.0, min(x, src_w - w)), max(0.0, min(y, src_h - h)), w, h)


def fit_aspect(rect: Optional[Rect], r: Optional[float], src_w: int, src_h: int) -> Rect:
    """The largest rectangle of ratio ``r`` that fits the frame, centred where ``rect`` was centred."""
    if r is None:
        return _clamp_pos(*(rect or full(src_w, src_h)), src_w, src_h)
    w = min(float(src_w), src_h * r)
    h = w / r
    cx, cy = (src_w / 2, src_h / 2) if rect is None else (rect[0] + rect[2] / 2, rect[1] + rect[3] / 2)
    return _clamp_pos(cx - w / 2, cy - h / 2, w, h, src_w, src_h)


def move(rect: Rect, dx: float, dy: float, src_w: int, src_h: int) -> Rect:
    x, y, w, h = rect
    return _clamp_pos(x + dx, y + dy, w, h, src_w, src_h)


def resize(rect: Rect, corner: str, px: float, py: float, r: Optional[float], src_w: int, src_h: int) -> Rect:
    """Drag ``corner`` ('nw', 'ne', 'sw', 'se') to the point (px, py); the opposite corner stays put.
    Keeps ratio ``r`` when given, and always stays inside the frame."""
    x, y, w, h = rect
    ax = x + w if "w" in corner else x               # anchor = the opposite corner
    ay = y + h if "n" in corner else y
    right = "e" in corner
    down = "s" in corner
    px, py = max(0.0, min(float(src_w), px)), max(0.0, min(float(src_h), py))
    wmax = (src_w - ax) if right else ax
    hmax = (src_h - ay) if down else ay
    m = MIN_FRACTION * min(src_w, src_h)
    nw = max(abs(px - ax), 1.0)
    nh = max(abs(py - ay), 1.0)
    if r:
        nw = max(nw, nh * r)                      # follow whichever way the pointer moved further
        nh = nw / r
        if nw < m or nh < m:
            nw = max(m, m * r)
            nh = nw / r
        if nw > wmax:
            nw, nh = wmax, wmax / r
        if nh > hmax:
            nh, nw = hmax, hmax * r
    else:
        nw = max(m, min(nw, wmax))
        nh = max(m, min(nh, hmax))
    nx = ax if right else ax - nw
    ny = ay if down else ay - nh
    return _clamp_pos(nx, ny, nw, nh, src_w, src_h)


def to_pixels(rect: Rect, src_w: int, src_h: int) -> Tuple[int, int, int, int]:
    """Even whole-pixel crop (x264 + yuv420p need even sizes), inside the frame."""
    x, y, w, h = rect
    W = max(2, int(round(w)) // 2 * 2)
    H = max(2, int(round(h)) // 2 * 2)
    W, H = min(W, src_w // 2 * 2), min(H, src_h // 2 * 2)
    X = max(0, min(int(round(x)) // 2 * 2, src_w - W))
    Y = max(0, min(int(round(y)) // 2 * 2, src_h - H))
    return X, Y, W, H


def ffmpeg_filter(rect: Optional[Rect], src_w: int, src_h: int) -> str:
    """The FFmpeg crop filter for ``rect`` ('' when nothing is cropped)."""
    if rect is None or not src_w or not src_h or is_full(rect, src_w, src_h):
        return ""
    X, Y, W, H = to_pixels(rect, src_w, src_h)
    return f"crop={W}:{H}:{X}:{Y}"


def label(rect: Optional[Rect], aspect: str, src_w: int, src_h: int) -> str:
    """Short text for the monitor, e.g. '9:16 · 606×1080'."""
    if rect is None or is_full(rect, src_w, src_h):
        return ""
    _, _, W, H = to_pixels(rect, src_w, src_h)
    name = aspect if aspect not in ("orig", "free") else "CROP"
    return f"{name} · {W}×{H}"


def corner_at(rect: Rect, px: float, py: float, reach: float) -> Optional[str]:
    """Which corner of ``rect`` is within ``reach`` of (px, py), if any."""
    x, y, w, h = rect
    best, best_d = None, reach
    for name, cx, cy in (("nw", x, y), ("ne", x + w, y), ("sw", x, y + h), ("se", x + w, y + h)):
        d = max(abs(px - cx), abs(py - cy))
        if d <= best_d:
            best, best_d = name, d
    return best


def inside(rect: Rect, px: float, py: float) -> bool:
    x, y, w, h = rect
    return x <= px <= x + w and y <= py <= y + h


def contain(src_w: int, src_h: int, box: Tuple[int, int]) -> Tuple[float, float, float]:
    """Where a whole ``src`` frame sits when fitted inside ``box``: (offset_x, offset_y, scale)."""
    bw, bh = box
    s = min(bw / src_w, bh / src_h)
    return (bw - src_w * s) / 2, (bh - src_h * s) / 2, s
