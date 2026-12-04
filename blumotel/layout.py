"""Pure responsive-layout rules (no Tk) so breakpoints can be unit tested.

The window never relies on an outer scrollbar: panels re-grid at the breakpoints below, paddings shrink on small
windows, and the layout is chosen from the cards' *measured* content size so nothing is ever clipped.
"""
from __future__ import annotations

from dataclasses import dataclass

MIN_WIDTH = 800
MIN_HEIGHT = 640
WIDE_MIN = 1180      # three columns
MEDIUM_MIN = 900     # two columns; below this the YouTube panel spans the top row


@dataclass(frozen=True)
class LayoutSpec:
    name: str            # "wide" | "medium" | "compact"
    outer_pad: int
    card_pad: int
    gap: int
    cover_px: int        # album cover preview edge; 0 hides it
    thumb_w: int         # YouTube thumbnail preview width; 0 hides it
    tree_rows: int
    video_w: int = 0     # in-app video viewer width (16:9 box); 0 hides it


def spec_for_name(name: str, height: int) -> LayoutSpec:
    short = height < 720
    if name == "wide":
        return LayoutSpec("wide", 20, 16, 14, 220 if not short else 150, 256 if not short else 192, 8 if not short else 5,
                          320 if not short else 224)
    if name == "medium":
        return LayoutSpec("medium", 14, 12, 10, 150 if not short else 110, 208 if not short else 160, 7 if not short else 4,
                          288 if not short else 208)
    return LayoutSpec("compact", 8, 9, 8, 0, 0 if short else 160, 5 if not short else 3, 240 if not short else 176)


def layout_for(width: int, height: int) -> LayoutSpec:
    width, height = max(width, MIN_WIDTH), max(height, MIN_HEIGHT)
    if width >= WIDE_MIN:
        return spec_for_name("wide", height)
    if width >= MEDIUM_MIN:
        return spec_for_name("medium", height)
    return spec_for_name("compact", height)


# Column weights of each layout. The app grids the cards with these weights in one "uniform" group, so Tk gives
# every column width in exactly this ratio - a card only gets (its weight / total) of the row, never "what it needs".
WEIGHTS = {"wide": (9, 11, 7), "medium": (6, 5), "compact": (1, 1)}   # wide: source | clip (widest) | caption


def required_size(spec: LayoutSpec, yt, clip, cap, top_w: int, top_h: int, status_h: int):
    """Smallest (width, height) at which every card shows ALL its content in this layout.

    ``yt``/``clip``/``cap`` are (width, height) of each card including its own padding; ``top_*`` are the
    header + Spotify card, ``status_h`` the status bar. Widths respect the proportional column split: the row must
    be wide enough that the *most demanding* card (content / share) still fits.
    """
    g, p = spec.gap, spec.outer_pad
    if spec.name == "wide":
        w = WEIGHTS["wide"]
        mw = max((yt[0] + g) / w[0], (clip[0] + g) / w[1], cap[0] / w[2]) * sum(w)
        mh = max(yt[1], clip[1], cap[1])
    elif spec.name == "medium":
        w = WEIGHTS["medium"]
        mw = max((yt[0] + g) / w[0], max(clip[0], cap[0]) / w[1]) * sum(w)
        mh = max(yt[1], cap[1] + g + clip[1])
    else:
        mw = max(yt[0], 2 * max(cap[0] + g, clip[0]))
        mh = yt[1] + g + max(cap[1], clip[1])
    return int(max(mw, top_w) + 0.999) + 2 * p, top_h + mh + status_h + 2 * p + 3 * g


def choose_spec(width: int, height: int, yt, clip, cap, top_w: int, top_h: int, status_h: int) -> LayoutSpec:
    """Richest layout whose real content fits the window width (never clips content)."""
    names = ["wide", "medium", "compact"]
    start = layout_for(width, height).name
    for name in names[names.index(start):]:
        spec = spec_for_name(name, height)
        need_w, _ = required_size(spec, yt, clip, cap, top_w, top_h, status_h)
        if width >= need_w or name == "compact":
            return spec
    return spec_for_name("compact", height)
