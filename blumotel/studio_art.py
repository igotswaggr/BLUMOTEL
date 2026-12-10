"""Pictures for the Studio interface, drawn with Pillow only (no Tk here, so it is all unit-testable).

* ``cover_palette`` / ``studio_theme`` - the window takes its colours from the album cover.
* ``glow``            - the soft light behind the record (left column).
* ``sleeve``/``vinyl`` - the record sleeve and the vinyl that slides out and spins while previewing.
* ``monitor``         - the camera-viewfinder preview (corner marks, timecode, REC dot) and its empty/loading states.
* ``strip``           - the filmstrip + waveform with the glowing IN/OUT window.
* ``caption_image``   - the big caption, mixing the poster font and the italic serif, word-wrapped.
* ``row_glow``        - the highlight behind the selected row of a list.
"""
from __future__ import annotations

import colorsys
import math
from dataclasses import dataclass
from functools import lru_cache
from typing import List, Optional, Sequence, Tuple

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .themes import Theme, contrast_ratio, derive_theme, ensure_contrast, hex_to_rgb, luminance, mix, rgb_to_hex

WHITE, BLACK = "#FFFFFF", "#000000"
NIGHT_INK, DAY_INK = "#F4EFE9", "#1B1418"
DEFAULT_ACCENT = "#FFB36B"


# ============================================================================== colours from the cover
@dataclass(frozen=True)
class CoverPalette:
    base: str       # darkest meaningful colour (tints the window)
    accent: str     # the cover's most colourful tone (buttons, IN/OUT, highlights)
    glow1: str      # two colours for the light behind the record
    glow2: str


DEFAULT_PALETTE = CoverPalette("#2A1626", DEFAULT_ACCENT, "#C2457E", "#E89A5A")


def _hls(c):
    r, g, b = (v / 255 for v in hex_to_rgb(c))
    return colorsys.rgb_to_hls(r, g, b)


def _from_hls(h, l, s):
    return rgb_to_hex([v * 255 for v in colorsys.hls_to_rgb(h, max(0, min(1, l)), max(0, min(1, s)))])


def cover_palette(img: Optional[Image.Image]) -> CoverPalette:
    if img is None:
        return DEFAULT_PALETTE
    try:
        small = img.convert("RGB").resize((40, 40))
        q = small.quantize(colors=8, method=Image.Quantize.MEDIANCUT)
        pal = q.getpalette()
        counts = sorted(q.getcolors(), reverse=True)
        cols = [(n, rgb_to_hex(pal[i * 3:i * 3 + 3])) for n, i in counts]
    except Exception:
        return DEFAULT_PALETTE
    if not cols:
        return DEFAULT_PALETTE
    total = sum(n for n, _ in cols)

    def vivid(item):                         # colourful AND reasonably common
        n, c = item
        h, l, s = _hls(c)
        return s * (1 - abs(l - 0.5) * 1.2) * (0.35 + (n / total) ** 0.5)

    ranked = sorted(cols, key=vivid, reverse=True)
    a = ranked[0][1]
    second = next((c for _, c in ranked[1:] if abs(_hls(c)[0] - _hls(a)[0]) > 0.06), ranked[min(1, len(ranked) - 1)][1])
    darkest = min((c for _, c in cols), key=luminance)
    h, l, s = _hls(a)
    if s < 0.12:                                # black & white cover: keep a warm default accent
        return CoverPalette("#1A1418", DEFAULT_ACCENT, mix(a, "#6B5A66", 0.5), mix(second, "#8A7A70", 0.5))
    accent = _from_hls(h, 0.70, max(0.55, s))
    bh, _, bs = _hls(darkest if _hls(darkest)[2] > 0.15 else a)
    base = _from_hls(bh, 0.13, min(0.45, bs))
    g1 = _from_hls(h, 0.5, max(0.5, s))
    h2, l2, s2 = _hls(second)
    g2 = _from_hls(h2, 0.55, max(0.45, s2))
    return CoverPalette(base, accent, g1, g2)


def studio_theme(pal: CoverPalette, dark: bool) -> Theme:
    """Night: the cover's darkest tone deepened; Day: warm paper tinted by the cover."""
    if dark:
        bg = mix(pal.base, "#0B070B", 0.35)
        surface = mix(bg, WHITE, 0.06)
        text = NIGHT_INK
        accent = ensure_contrast(pal.accent, bg, 5.0)
        muted = ensure_contrast(mix(text, bg, 0.42), bg, 4.6)
    else:
        bg = mix(pal.glow1, "#F3ECE3", 0.9)
        surface = mix(bg, WHITE, 0.55)
        text = DAY_INK
        h, l, s = _hls(pal.accent)
        accent = ensure_contrast(_from_hls(h, 0.45, min(0.8, s)), bg, 4.5)
        muted = ensure_contrast(mix(text, bg, 0.42), bg, 4.6)
    t = derive_theme("Studio", dark, accent, bg=bg, surface=surface, text=text, muted=muted,
                     accent_fg="#1B0E0A" if contrast_ratio("#1B0E0A", accent) >= 4.5 else WHITE,
                     outline=mix(text, bg, 0.82))
    return t


def hair(t: Theme) -> str:
    """Hairline colour (dividers, outlines of 'line' buttons)."""
    return mix(t.text, t.bg, 0.86)


def dim(t: Theme) -> str:
    """Very quiet text (labels like 'NOW CLIPPING')."""
    return ensure_contrast(mix(t.text, t.bg, 0.62), t.bg, 2.6)


# ================================================================================== fonts for Pillow
@lru_cache(maxsize=64)
def font(path: Optional[str], px: int):
    try:
        return ImageFont.truetype(path, max(6, int(px))) if path else ImageFont.load_default()
    except OSError:
        return ImageFont.load_default()


# =========================================================================================== glow
_GLOW_CACHE: dict = {}


def glow(w: int, h: int, pal: CoverPalette, dark: bool, bg: str, cover: Optional[Image.Image] = None) -> Image.Image:
    """The album cover blurred into soft light (strongest at the top), fading into the window colour at the
    right edge and the bottom so the column joins the rest of the window seamlessly."""
    w, h = max(8, int(w)), max(8, int(h))
    key = (w, h, pal, dark, bg, id(cover))
    if key in _GLOW_CACHE:
        return _GLOW_CACHE[key]
    if len(_GLOW_CACHE) > 6:
        _GLOW_CACHE.clear()
    if cover is not None:
        src = cover.convert("RGB").resize((6, 6), Image.BILINEAR)
    else:
        src = Image.new("RGB", (2, 2), pal.glow1)
        src.putpixel((1, 0), hex_to_rgb(pal.glow2))
        src.putpixel((1, 1), hex_to_rgb(pal.base))
    sw, sh = max(8, w // 8), max(8, h // 8)
    light = src.resize((sw, sh), Image.BICUBIC).filter(ImageFilter.GaussianBlur(max(1, sw // 5)))
    light = light.resize((w, h), Image.BILINEAR)
    strength = 0.42 if dark else 0.30
    plain = Image.new("RGB", (w, h), bg)
    tinted = Image.blend(plain, light, strength)
    # fade: full at top-left, none at the right edge / bottom
    fx = Image.linear_gradient("L").rotate(-90, expand=True).resize((w, h))      # 255 left .. 0 right
    fy = Image.linear_gradient("L").rotate(180).resize((w, h))                     # 255 top .. 0 bottom
    from PIL import ImageChops
    m = ImageChops.multiply(fx.point(lambda v: min(255, int(v * 1.6))), fy.point(lambda v: min(255, int(v * 1.25))))
    out = Image.composite(tinted, plain, m)
    _GLOW_CACHE[key] = out
    return out


# ==================================================================================== the record
def _round_mask(size, radius, ss=3):
    w, h = size
    m = Image.new("L", (w * ss, h * ss), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, w * ss - 1, h * ss - 1), radius=radius * ss, fill=255)
    return m.resize(size, Image.LANCZOS)


def sleeve(cover: Optional[Image.Image], size: int, bg: str, ph_fill: str, ph_line: str) -> Image.Image:
    """Square cover with a soft drop shadow and a gentle sheen (or an empty dashed slot). Includes shadow
    margins: the result is (size + 2*m, size + 2*m) where m = size // 10."""
    m = size // 10
    out = Image.new("RGBA", (size + 2 * m, size + 2 * m), hex_to_rgb(bg) + (0,))
    sh = Image.new("L", out.size, 0)
    ImageDraw.Draw(sh).rectangle((m + size // 14, m + size // 8, m + size - size // 14, m + size + size // 20), fill=150)
    sh = sh.filter(ImageFilter.GaussianBlur(max(2, size // 14)))
    shadow = Image.new("RGBA", out.size, (0, 0, 0, 0))
    shadow.putalpha(sh)
    out.alpha_composite(shadow)
    if cover is not None:
        art = cover.convert("RGB")
        s = min(art.size)
        art = art.crop(((art.width - s) // 2, (art.height - s) // 2, (art.width + s) // 2, (art.height + s) // 2))
        art = art.resize((size, size), Image.LANCZOS).convert("RGBA")
        sheen = Image.new("RGBA", (size, size), (255, 255, 255, 0))
        g = Image.new("L", (2, 2), 0)
        g.putdata([46, 10, 10, 0])                                       # light from the top-left corner
        sheen.putalpha(g.resize((size, size), Image.BILINEAR))
        art.alpha_composite(sheen)
        out.paste(art, (m, m), _round_mask((size, size), max(2, size // 90)))
    else:
        slot = Image.new("RGBA", (size * 2, size * 2), (0, 0, 0, 0))
        d = ImageDraw.Draw(slot)
        d.rounded_rectangle((0, 0, size * 2 - 1, size * 2 - 1), radius=8, fill=ph_fill)
        step = 18
        for x in range(0, size * 2, step * 2):
            for y in (2, size * 2 - 3):
                d.line((x, y, x + step, y), fill=ph_line, width=3)
            for xx in (2, size * 2 - 3):
                d.line((xx, x, xx, x + step), fill=ph_line, width=3)
        c, r = size, size * 0.34
        d.ellipse((c - r, c - r, c + r, c + r), outline=ph_line, width=4)
        d.ellipse((c - 12, c - 12, c + 12, c + 12), fill=ph_line)
        out.alpha_composite(slot.resize((size, size), Image.LANCZOS), (m, m))
    return out


_VINYL_CACHE: dict = {}


def _vinyl_base(size: int, label_key: int, label: Optional[Image.Image]) -> Image.Image:
    key = (size, label_key)
    if key in _VINYL_CACHE:
        return _VINYL_CACHE[key]
    if len(_VINYL_CACHE) > 4:
        _VINYL_CACHE.clear()
    _VINYL_CACHE[key] = img = _make_vinyl(size, label)
    return img


def _make_vinyl(size: int, label: Optional[Image.Image]) -> Image.Image:
    S = size * 2
    v = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(v)
    d.ellipse((0, 0, S - 1, S - 1), fill=(16, 13, 17, 255))
    c = S / 2
    for i, r in enumerate(range(int(S * 0.48), int(S * 0.19), -max(2, S // 160))):
        g = 22 + (8 if i % 7 == 0 else 0) + (i * 37 % 5)
        d.ellipse((c - r, c - r, c + r, c + r), outline=(g, g, g + 3, 255), width=max(1, S // 500))
    lr = int(S * 0.18)
    if label is not None:
        lab = label.convert("RGB").resize((2 * lr, 2 * lr), Image.LANCZOS)
        mk = Image.new("L", (2 * lr, 2 * lr), 0)
        ImageDraw.Draw(mk).ellipse((0, 0, 2 * lr - 1, 2 * lr - 1), fill=255)
        v.paste(lab, (int(c - lr), int(c - lr)), mk)
    else:
        d.ellipse((c - lr, c - lr, c + lr, c + lr), fill=(150, 70, 110, 255))
    d.ellipse((c - S * 0.014, c - S * 0.014, c + S * 0.014, c + S * 0.014), fill=(20, 16, 20, 255))
    return v.resize((size, size), Image.LANCZOS)


def vinyl(size: int, label: Optional[Image.Image], angle: float = 0.0) -> Image.Image:
    base = _vinyl_base(int(size), id(label) if label is not None else 0, label)
    rot = base.rotate(-angle, resample=Image.BICUBIC) if angle else base
    # fixed light reflections (they do not turn with the record)
    sheen = _vinyl_sheen(int(size))
    out = rot.copy()
    out.alpha_composite(sheen)
    return out


@lru_cache(maxsize=4)
def _vinyl_sheen(size: int) -> Image.Image:
    m = Image.new("L", (size, size), 0)
    d = ImageDraw.Draw(m)
    d.pieslice((0, 0, size, size), 200, 236, fill=46)
    d.pieslice((0, 0, size, size), 20, 56, fill=30)
    m = m.filter(ImageFilter.GaussianBlur(size // 30 + 1))
    disc = Image.new("L", (size, size), 0)
    ImageDraw.Draw(disc).ellipse((0, 0, size - 1, size - 1), fill=255)
    from PIL import ImageChops
    m = ImageChops.multiply(m, disc)
    sh = Image.new("RGBA", (size, size), (255, 255, 255, 0))
    sh.putalpha(m)
    return sh


# ===================================================================================== the monitor
@lru_cache(maxsize=6)
def _vignette(box) -> Image.Image:
    w, h = box
    sw, sh = max(4, w // 8), max(4, h // 8)
    m = Image.new("L", (sw, sh), 0)
    ImageDraw.Draw(m).ellipse((-sw * 0.25, -sh * 0.3, sw * 1.25, sh * 1.3), fill=255)
    m = m.filter(ImageFilter.GaussianBlur(max(1, sw // 6))).resize(box, Image.BILINEAR)
    v = Image.new("RGBA", box, (0, 0, 0, 120))
    v.putalpha(m.point(lambda a: int((255 - a) * 0.55)))
    return v


def _fit(frame: Image.Image, box) -> Image.Image:
    bw, bh = box
    fw, fh = frame.size
    s = max(bw / fw, bh / fh) if abs(fw / fh - bw / bh) < 0.12 else min(bw / fw, bh / fh)
    im = frame.resize((max(1, int(fw * s)), max(1, int(fh * s))), Image.BILINEAR)
    out = Image.new("RGB", box, (8, 6, 8))
    out.paste(im, ((bw - im.width) // 2, (bh - im.height) // 2))
    return out


_OVERLAY_CACHE: dict = {}


def _overlay(box, mono, k, top_left, top_right, in_out, playing, show_play):
    key = (tuple(box), mono, k, top_left, top_right, in_out, playing, show_play)
    if key in _OVERLAY_CACHE:
        return _OVERLAY_CACHE[key]
    if len(_OVERLAY_CACHE) > 12:
        _OVERLAY_CACHE.clear()
    bw, bh = box
    X = 2                                               # drawn at 2x for smooth strokes
    ov = Image.new("RGBA", (bw * X, bh * X), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    m, L, lw = int(16 * k * X), int(26 * k * X), max(2, int(2 * k * X))
    col = (255, 255, 255, 215)
    for (x, y, dx, dy) in ((m, m, 1, 1), (bw * X - m, m, -1, 1), (m, bh * X - m, 1, -1), (bw * X - m, bh * X - m, -1, -1)):
        d.line((x, y, x + dx * L, y), fill=col, width=lw)
        d.line((x, y, x, y + dy * L), fill=col, width=lw)
    f_s = font(mono, 13 * k * X)
    tx = m + L + int(10 * k * X)
    ty = m + int(4 * k * X)
    if playing:
        r = int(5 * k * X)
        d.ellipse((tx, ty + int(3 * k * X), tx + 2 * r, ty + int(3 * k * X) + 2 * r), fill=(255, 70, 70, 255))
        d.text((tx + 2 * r + int(8 * k * X), ty), "PREVIEW", font=f_s, fill=(255, 255, 255, 240))
    elif top_left:
        d.text((tx, ty), top_left, font=f_s, fill=(255, 255, 255, 230))
    if top_right:
        d.text((bw * X - tx, ty), top_right, font=f_s, fill=(255, 255, 255, 230), anchor="ra")
    by = bh * X - m - int(4 * k * X)
    if in_out:
        d.text((bw * X - tx, by - int(2 * k * X)), in_out, font=f_s, fill=(255, 255, 255, 225), anchor="rd")
    if show_play and not playing:
        r = int(36 * k * X)
        cx, cy = bw * X // 2, bh * X // 2
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(255, 255, 255, 40), outline=(255, 255, 255, 120),
                  width=max(2, int(1.5 * k * X)))
        a = r * 0.42
        d.polygon([(cx - a * 0.7, cy - a), (cx - a * 0.7, cy + a), (cx + a, cy)], fill=(255, 255, 255, 255))
    out = ov.resize(tuple(box), Image.LANCZOS)
    _OVERLAY_CACHE[key] = out
    return out


def monitor(frame: Optional[Image.Image], box: Tuple[int, int], *, page: str, mono: str, mono_bold: str,
            k: float = 1.0, top_left: str = "", top_right: str = "", timecode: str = "", in_out: str = "",
            playing: bool = False, show_play: bool = True, radius: int = 10) -> Image.Image:
    """The preview: the frame with viewfinder corner marks and on-screen text (fast enough for playback:
    the marks/labels are cached, only the timecode is drawn each frame)."""
    box = (int(box[0]), int(box[1]))
    img = (_fit(frame, box) if frame is not None else Image.new("RGB", box, (12, 9, 12))).convert("RGBA")
    img.alpha_composite(_vignette(box))
    img.alpha_composite(_overlay(box, mono, k, top_left, top_right, in_out, playing, show_play))
    if timecode:
        m, L = int(16 * k), int(26 * k)
        ImageDraw.Draw(img).text((m + L + int(10 * k), box[1] - m - int(4 * k)), timecode,
                                 font=font(mono_bold, 22 * k), fill=(255, 255, 255, 255), anchor="ld")
    out = Image.new("RGBA", box, hex_to_rgb(page) + (255,))
    out.paste(img, (0, 0), _round_mask_cached(box, radius))
    return out


@lru_cache(maxsize=8)
def _round_mask_cached(box, radius):
    return _round_mask(box, radius)


def monitor_message(box, *, page: str, fill: str, line: str, ink: str, muted: str, body: str, display: str,
                    title: str, sub: str, k: float = 1.0, progress: Optional[float] = None,
                    radius: int = 10) -> Image.Image:
    """Empty state (dashed frame + message) or a download/loading ring with a percentage."""
    bw, bh = box
    X = 2
    im = Image.new("RGBA", (bw * X, bh * X), hex_to_rgb(page) + (255,))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, bw * X - 1, bh * X - 1), radius=radius * X, fill=fill)
    if progress is None:
        step, lw = int(14 * k * X), max(2, int(1.5 * k * X))
        inset = int(6 * k * X)
        for x in range(inset + radius * X, bw * X - inset - radius * X, step * 2):
            for y in (inset, bh * X - inset):
                d.line((x, y, min(x + step, bw * X - inset - radius * X), y), fill=line, width=lw)
        for y in range(inset + radius * X, bh * X - inset - radius * X, step * 2):
            for x in (inset, bw * X - inset):
                d.line((x, y, x, min(y + step, bh * X - inset - radius * X)), fill=line, width=lw)
        cy = bh * X // 2 - int(18 * k * X)
    else:
        cx, cy0 = bw * X // 2, bh * X // 2 - int(26 * k * X)
        r, lw = int(40 * k * X), max(4, int(5 * k * X))
        d.ellipse((cx - r, cy0 - r, cx + r, cy0 + r), outline=line, width=lw)
        if progress > 0:
            d.arc((cx - r, cy0 - r, cx + r, cy0 + r), -90, -90 + 360 * max(0.0, min(1.0, progress)), fill=ink, width=lw)
        d.text((cx, cy0), f"{int(progress * 100)}%", font=font(body, 17 * k * X), fill=ink, anchor="mm")
        cy = cy0 + r + int(22 * k * X)
    d.text((bw * X // 2, cy), title, font=font(display, 26 * k * X), fill=ink, anchor="mm")
    d.text((bw * X // 2, cy + int(30 * k * X)), sub, font=font(body, 13 * k * X), fill=muted, anchor="mm")
    return im.resize(box, Image.LANCZOS)


# ================================================================================ filmstrip + wave
def strip_base(thumbs: Sequence[Optional[Image.Image]], w: int, film_h: int, bg: str) -> Image.Image:
    """Row of frames filling ``w`` (missing frames are dark tiles)."""
    n = max(1, len(thumbs))
    im = Image.new("RGB", (w, film_h), mix(bg, BLACK, 0.4))
    gap = 2
    tw = (w - gap * (n - 1)) / n
    for i, th in enumerate(thumbs):
        x0 = int(round(i * (tw + gap)))
        x1 = int(round(i * (tw + gap) + tw))
        if th is None:
            continue
        tile = th.convert("RGB")
        s = max((x1 - x0) / tile.width, film_h / tile.height)
        tile = tile.resize((max(1, int(tile.width * s)), max(1, int(tile.height * s))), Image.BILINEAR)
        cx = (tile.width - (x1 - x0)) // 2
        cy = (tile.height - film_h) // 2
        im.paste(tile.crop((cx, cy, cx + (x1 - x0), cy + film_h)), (x0, 0))
    return im


def strip(base: Optional[Image.Image], bars: Sequence[float], size: Tuple[int, int], *, film_h: int, bg: str,
          ink: str, quiet: str, accent: str, a: float, b: float, playhead: Optional[float] = None,
          active: str = "", enabled: bool = True, k: float = 1.0) -> Image.Image:
    """Filmstrip on top, waveform below, the outside of IN..OUT shaded, a glowing window around the clip."""
    w, h = size
    im = Image.new("RGBA", size, hex_to_rgb(bg) + (255,))
    if base is not None:
        im.paste(base.resize((w, film_h)) if base.size != (w, film_h) else base, (0, 0))
    d = ImageDraw.Draw(im)
    wave_top = film_h + int(6 * k)
    wave_h = h - wave_top
    n = max(1, len(bars))
    bw = w / n
    for i, v in enumerate(bars):
        f = (i + 0.5) / n
        bh = max(2, v * (wave_h - 4))
        x0, x1 = i * bw + bw * 0.2, (i + 1) * bw - bw * 0.2
        cy = wave_top + wave_h / 2
        inside = enabled and a <= f <= b
        col = ink if inside else quiet
        if inside and playhead is not None and f <= playhead:
            col = accent
        d.rectangle((x0, cy - bh / 2, x1, cy + bh / 2), fill=col)
    if enabled:
        shade = Image.new("RGBA", size, hex_to_rgb(bg) + (165,))
        xa, xb = int(a * w), int(b * w)
        mask = Image.new("L", size, 255)
        ImageDraw.Draw(mask).rectangle((xa, 0, xb, h), fill=0)
        im = Image.composite(shade, im, mask.point(lambda v: int(v * 0.62)))
        X = 2
        ring = Image.new("RGBA", (w * X, h * X), (0, 0, 0, 0))
        rd = ImageDraw.Draw(ring)
        lw = max(2, int(2 * k)) * X
        rd.rounded_rectangle((xa * X + lw // 2, lw // 2, xb * X - lw // 2, h * X - lw // 2), radius=int(6 * k * X),
                             outline=accent, width=lw)
        for xx, key in ((xa, "start"), (xb, "end")):           # grab tabs in the middle of each edge
            th = int((14 if active == key else 10) * k * X)
            rd.rounded_rectangle((xx * X - lw * 1.6, h * X / 2 - th, xx * X + lw * 1.6, h * X / 2 + th),
                                 radius=lw * 2, fill=accent)
        im.alpha_composite(ring.resize(size, Image.LANCZOS))
        if playhead is not None:
            d2 = ImageDraw.Draw(im)
            px = int(playhead * w)
            d2.rectangle((px - 1, 0, px + 1, h), fill=WHITE)
    return im


# ======================================================================================= caption
_CMAPS: dict = {}


def has_glyphs(path: Optional[str], text: str) -> bool:
    """True if the TTF at ``path`` contains every character of ``text`` (spaces ignored)."""
    if not path:
        return False
    if path not in _CMAPS:
        _CMAPS[path] = _Coverage(path)
    return all(_CMAPS[path].has(ch) for ch in text if not ch.isspace())


class _Coverage:
    """Which characters a font really has. A missing character draws the font's 'missing' box (.notdef),
    so compare each character's drawing with that box. Needs only Pillow."""

    def __init__(self, path: str):
        self.known: dict = {}
        try:
            self.f = ImageFont.truetype(path, 48)
            self.notdef = bytes(self.f.getmask("\U000F0000")), self.f.getmask("\U000F0000").size
        except Exception:
            self.f = None

    def has(self, ch: str) -> bool:
        if self.f is None:
            return True
        if ch not in self.known:
            try:
                m = self.f.getmask(ch)
                self.known[ch] = (bytes(m), m.size) != self.notdef
            except Exception:
                self.known[ch] = False
        return self.known[ch]


def symbol_font_path() -> Optional[str]:
    """A system font with symbols (stars, hearts, notes, emoji-like signs) for characters our fonts lack."""
    import os
    import sys
    cands = {"win32": [r"C:\Windows\Fonts\seguisym.ttf", r"C:\Windows\Fonts\segoeui.ttf"],
             "darwin": ["/System/Library/Fonts/Apple Symbols.ttf", "/System/Library/Fonts/Supplemental/Arial Unicode.ttf"]
             }.get(sys.platform, ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"])
    return next((c for c in cands if os.path.exists(c)), None)


def caption_image(runs: List[Tuple[str, str, str]], width: int, *, fonts_by_style: dict, colours: dict,
                  bg: str, size: int, k: float = 1.0, line_gap: float = 1.04) -> Image.Image:
    """Word-wrap ``runs`` of (text, style, colour-key) into ``width`` pixels. Styles: 'display' (upper case
    poster), 'serif' (italic), 'body'. Returns an RGB image the height of the text."""
    X = 2
    W = int(width * X)
    words: List[Tuple[str, str, str]] = []
    sym = symbol_font_path()
    for text, style, ckey in runs:
        if style == "display":
            text = text.upper()
        for i, wd in enumerate(text.split(" ")):
            if wd:
                st = style if has_glyphs(fonts_by_style.get(style), wd) or not sym else "symbol"
                words.append((wd, st, ckey))
    px = int(size * k * X)
    paths = dict(fonts_by_style, symbol=sym)
    fnt = {st: font(paths[st], px * (1.06 if st == "serif" else 0.8 if st == "symbol" else 1.0))
           for st in paths if paths[st]}
    space = int(px * 0.26)
    lines: List[List[Tuple[str, str, str, int]]] = [[]]
    x = 0
    for wd, st, ck in words:
        wlen = int(fnt[st].getlength(wd))
        if lines[-1] and x + wlen > W:
            lines.append([])
            x = 0
        lines[-1].append((wd, st, ck, x))
        x += wlen + space
    lh = int(px * line_gap)
    H = max(lh, lh * len(lines)) + int(px * 0.25)
    im = Image.new("RGB", (W, H), bg)
    d = ImageDraw.Draw(im)
    for li, line in enumerate(lines):
        base_y = li * lh + int(px * 0.9)
        for wd, st, ck, xx in line:
            d.text((xx, base_y), wd, font=fnt[st], fill=colours[ck], anchor="ls")
    return im.resize((max(1, W // X), max(1, H // X)), Image.LANCZOS)


# ========================================================================================= misc
@lru_cache(maxsize=8)
def row_glow(w: int, h: int, accent: str, bg: str) -> Image.Image:
    """Selected-row background: the accent fading out to the right, with a thin line on top and bottom."""
    w, h = max(2, int(w)), max(2, int(h))
    grad = Image.linear_gradient("L").rotate(90, expand=True).resize((w, h))     # 255 left .. 0 right
    im = Image.composite(Image.new("RGB", (w, h), mix(bg, accent, 0.24)), Image.new("RGB", (w, h), bg), grad)
    d = ImageDraw.Draw(im)
    d.line((0, 0, w, 0), fill=mix(bg, accent, 0.7))
    d.line((0, h - 1, w, h - 1), fill=mix(bg, accent, 0.7))
    return im


def thumb_square(img: Optional[Image.Image], size: int, radius: int = 3) -> Optional[Image.Image]:
    if img is None:
        return None
    im = img.convert("RGB")
    s = min(im.size)
    im = im.crop(((im.width - s) // 2, (im.height - s) // 2, (im.width + s) // 2, (im.height + s) // 2))
    im = im.resize((size, size), Image.LANCZOS).convert("RGBA")
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.paste(im, (0, 0), _round_mask((size, size), radius))
    return out


def stamp(text: str, sub: str, colour: str, *, display: str, mono: str, k: float = 1.0, angle: float = -8) -> Image.Image:
    """The 'READY TO POST' rubber stamp (transparent background)."""
    X = 2
    f1, f2 = font(display, 30 * k * X), font(mono, 11 * k * X)
    w1 = int(f1.getlength(text))
    w = w1 + int(36 * k * X)
    h = int(70 * k * X)
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    lw = max(3, int(2.5 * k * X))
    c = hex_to_rgb(colour)
    d.rounded_rectangle((lw, lw, w - lw, h - lw), radius=int(6 * k * X), outline=c + (255,), width=lw,
                        fill=c + (26,))
    d.text((w // 2, int(36 * k * X)), text, font=f1, fill=c + (255,), anchor="ms")
    d.text((w // 2, int(56 * k * X)), " ".join(sub), font=f2, fill=c + (255,), anchor="ms")
    im = im.rotate(-angle * -1, resample=Image.BICUBIC, expand=True)
    return im.resize((max(1, im.width // X), max(1, im.height // X)), Image.LANCZOS)


# ================================================================================ crop editor
_CROP_BASE: dict = {}


def _crop_base(frame, box, src):
    """The whole frame fitted (contain) in ``box`` on near-black; cached per frame + size (dragging redraws
    only the cheap overlay)."""
    key = (id(frame), box, src)
    hit = _CROP_BASE.get("key")
    if hit == key:
        return _CROP_BASE["img"]
    bw, bh = box
    sw, sh = src
    s = min(bw / sw, bh / sh)
    img = Image.new("RGB", box, (8, 6, 8))
    if frame is not None:
        fw, fh = max(1, int(round(sw * s))), max(1, int(round(sh * s)))
        img.paste(frame.convert("RGB").resize((fw, fh), Image.BILINEAR), ((bw - fw) // 2, (bh - fh) // 2))
    _CROP_BASE.update(key=key, img=img, frame=frame)        # keep the frame alive so id() stays unique
    return img


def crop_view(frame: Optional[Image.Image], box: Tuple[int, int], src: Tuple[int, int], rect, *, page: str,
              mono: str, mono_bold: str, k: float = 1.0, caption: str = "", hint: str = "",
              radius: int = 10) -> Image.Image:
    """The whole frame fitted in ``box`` with the crop ``rect`` (source pixels) lit and the rest dimmed,
    a thirds grid and corner handles. Fast enough to redraw on every drag step."""
    box = (int(box[0]), int(box[1]))
    bw, bh = box
    sw, sh = src
    s = min(bw / sw, bh / sh)
    ox, oy = (bw - sw * s) / 2, (bh - sh * s) / 2
    base = _crop_base(frame, box, (sw, sh))
    x, y, w, h = rect
    x0, y0 = int(round(ox + x * s)), int(round(oy + y * s))
    x1, y1 = int(round(ox + (x + w) * s)), int(round(oy + (y + h) * s))
    img = Image.blend(base, Image.new("RGB", box, (0, 0, 0)), 0.62)          # dimmed outside
    if x1 > x0 and y1 > y0:
        img.paste(base.crop((x0, y0, x1, y1)), (x0, y0))                      # lit inside
    d = ImageDraw.Draw(img, "RGBA")
    for i in (1, 2):
        gx = x0 + (x1 - x0) * i // 3
        gy = y0 + (y1 - y0) * i // 3
        d.line((gx, y0, gx, y1), fill=(255, 255, 255, 70), width=1)
        d.line((x0, gy, x1, gy), fill=(255, 255, 255, 70), width=1)
    bw_ = max(1, int(round(1.5 * k)))
    d.rectangle((x0, y0, x1 - 1, y1 - 1), outline=(255, 255, 255, 235), width=bw_)
    L = max(4, min(int(18 * k), (x1 - x0) // 3, (y1 - y0) // 3))
    lw = max(3, int(round(4 * k)))
    for (cx, cy, dx, dy) in ((x0, y0, 1, 1), (x1 - 1, y0, -1, 1), (x0, y1 - 1, 1, -1), (x1 - 1, y1 - 1, -1, -1)):
        ax = cx if dx > 0 else cx - lw + 1
        ay = cy if dy > 0 else cy - lw + 1
        d.rectangle((min(cx, cx + dx * L), ay, max(cx, cx + dx * L), ay + lw - 1), fill=(255, 255, 255, 255))
        d.rectangle((ax, min(cy, cy + dy * L), ax + lw - 1, max(cy, cy + dy * L)), fill=(255, 255, 255, 255))
    m, pad = int(16 * k), int(7 * k)

    def chip(xy, text, f, anchor, alpha):              # dark backing so the text reads on any picture
        bb = d.textbbox(xy, text, font=f, anchor=anchor)
        d.rounded_rectangle((bb[0] - pad, bb[1] - pad, bb[2] + pad, bb[3] + pad), radius=int(6 * k),
                            fill=(0, 0, 0, 150))
        d.text(xy, text, font=f, fill=(255, 255, 255, alpha), anchor=anchor)
    if caption:
        chip((m, m), caption, font(mono_bold, 13 * k), "la", 245)
    if hint:
        chip((bw // 2, bh - m), hint, font(mono, 11 * k), "md", 225)
    out = Image.new("RGBA", box, hex_to_rgb(page) + (255,))
    out.paste(img, (0, 0), _round_mask_cached(box, radius))
    return out
