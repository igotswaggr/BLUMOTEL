"""Pictures for the redesigned interface, drawn with Pillow only (no Tk, so they can be tested anywhere).

* ``cover_colors`` picks four gradient colours from an album cover (dark -> light), keeping white text readable.
* ``render_hero`` paints the hero banner: radial glow, frosted "glass" panels, rounded corners.
* ``avatar`` makes the round initials badges in the YouTube list.
* ``compose_viewer`` / ``placeholder`` / ``progress_ring`` draw the 16:9 video box and its overlays.
* ``peaks`` turns raw audio into waveform bar heights.
"""
from __future__ import annotations

import array
import colorsys
import hashlib
import math
from functools import lru_cache
from typing import Iterable, List, Optional, Sequence, Tuple

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .themes import contrast_ratio, hex_to_rgb, mix, rgb_to_hex

SS = 3                                      # supersampling for smooth shapes
WHITE = "#FFFFFF"
INDIGO = ("#05050B", "#1C1650", "#3B5BD9", "#A9CFF5")      # default hero colours (no cover yet)
AVATAR_COLORS = ("#3B5BD9", "#2E2470", "#8088C8", "#4A4F7A", "#5A6FD8", "#1C1650", "#6B5CA5", "#2F6F8F")


# ------------------------------------------------------------------------------------------ colours
def _lum(c: str) -> float:
    r, g, b = (v / 255 for v in hex_to_rgb(c))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def cover_colors(img: Optional[Image.Image]) -> Tuple[str, str, str, str]:
    """(deep, dark, mid, glow) taken from the cover, so the banner matches the artwork.

    The two dark stops are pushed dark enough that white text on the left of the banner stays readable
    (>= 4.5:1), whatever the cover looks like."""
    if img is None:
        return INDIGO
    try:
        small = img.convert("RGB").resize((48, 48))
        q = small.quantize(colors=6, method=Image.Quantize.MEDIANCUT)
        pal = q.getpalette()[:18]
        counts = sorted(q.getcolors(), reverse=True)                      # [(count, index)]
        cols = [rgb_to_hex(pal[i * 3:i * 3 + 3]) for _, i in counts if i < 6]
    except Exception:
        return INDIGO
    if not cols:
        return INDIGO

    def sat(c):
        r, g, b = (v / 255 for v in hex_to_rgb(c))
        return colorsys.rgb_to_hls(r, g, b)[2]

    by_lum = sorted(cols, key=_lum)
    darkest, lightest = by_lum[0], by_lum[-1]
    mids = [c for c in cols if c not in (darkest, lightest) and _lum(darkest) + 0.12 <= _lum(c) <= 0.65]
    # the cover's most colourful mid-tone; a two-tone cover gets a blend of its light and dark colours
    mid = max(mids, key=sat) if mids else mix(lightest, darkest, 0.5)
    for _ in range(10):                                                    # a rich middle, never a pale one
        if _lum(mid) <= 0.40:
            break
        mid = mix(mid, darkest if _lum(darkest) < 0.2 else "#000000", 0.22)
    deep = mix(darkest, "#000000", 0.55)
    dark = mix(mid, darkest, 0.55)
    glow = mix(lightest, WHITE, 0.2)
    for _ in range(12):                                                    # readable white text over the dark side
        if contrast_ratio(WHITE, dark) >= 4.5 and contrast_ratio(WHITE, deep) >= 7:
            break
        dark, deep = mix(dark, "#000000", 0.18), mix(deep, "#000000", 0.18)
    if _lum(glow) < 0.45:
        glow = mix(glow, WHITE, 0.45)
    return deep, dark, mid, glow


def _lut(stops: Sequence[Tuple[float, str]]) -> List[int]:
    out = []
    for i in range(256):
        t = i / 255
        for (t0, c0), (t1, c1) in zip(stops, stops[1:]):
            if t <= t1:
                k = 0 if t1 == t0 else (t - t0) / (t1 - t0)
                out += hex_to_rgb(mix(c0, c1, k))
                break
        else:
            out += hex_to_rgb(stops[-1][1])
    return out


def radial_gradient(w: int, h: int, colors: Sequence[str]) -> Image.Image:
    """Elliptical glow from the bottom-right (like CSS radial-gradient(120% 140% at 70% 125%))."""
    deep, dark, mid, glow = colors
    rx, ry = max(2, int(1.2 * w)), max(2, int(1.4 * h))
    cx, cy = 0.70 * w, 1.25 * h
    base = Image.radial_gradient("L").resize((2 * rx, 2 * ry), Image.BILINEAR)
    left, top = int(rx - cx), int(ry - cy)
    g = base.crop((left, top, left + w, top + h))
    pal = _lut([(0.0, glow), (0.33, mid), (0.62, dark), (0.86, deep), (1.0, deep)])
    p = g.convert("P")
    p.putpalette(pal)
    return p.convert("RGB")


def render_hero(w: int, h: int, colors: Sequence[str], radius: int, page_bg: str,
                panels: Iterable[Tuple[int, int, int, int, int]] = (),
                pills: Iterable[Tuple[int, int, int, int, str]] = ()) -> Image.Image:
    """The whole banner picture: gradient + frosted panels + solid pills, rounded, on the page colour."""
    w, h = max(8, int(w)), max(8, int(h))
    half = radial_gradient(max(8, w // 2), max(8, h // 2), colors).resize((w, h), Image.BICUBIC)
    img = half.convert("RGBA")
    over = Image.new("RGBA", (w * SS, h * SS), (0, 0, 0, 0))
    d = ImageDraw.Draw(over)
    rgb = img.convert("RGB")
    for x1, y1, x2, y2, r in panels:                                       # "glass": light veil + faint rim
        under = rgb.crop((int(x1), int(y1), max(int(x1) + 1, int(x2)), max(int(y1) + 1, int(y2)))).resize((1, 1), Image.BOX)
        col = rgb_to_hex(under.getpixel((0, 0)))
        fill = (255, 255, 255, 26)
        if contrast_ratio(WHITE, mix(col, WHITE, 0.1)) < 4.5:              # too bright for white text: smoky glass
            for a in range(40, 230, 15):
                if contrast_ratio(WHITE, mix(col, "#000000", a / 255)) >= 4.5:
                    break
            fill = (0, 0, 0, a)
        d.rounded_rectangle((x1 * SS, y1 * SS, x2 * SS, y2 * SS), radius=r * SS, fill=fill,
                            outline=(255, 255, 255, 46), width=max(1, SS))
    for x1, y1, x2, y2, color in pills:
        d.rounded_rectangle((x1 * SS, y1 * SS, x2 * SS, y2 * SS), radius=(y2 - y1) * SS // 2,
                            fill=hex_to_rgb(color) + (255,))
    img = Image.alpha_composite(img, over.resize((w, h), Image.LANCZOS))
    mask = Image.new("L", (w * SS, h * SS), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w * SS - 1, h * SS - 1), radius=radius * SS, fill=255)
    out = Image.new("RGBA", (w, h), hex_to_rgb(page_bg) + (255,))
    out.paste(img, (0, 0), mask.resize((w, h), Image.LANCZOS))
    return out


def sample(img: Image.Image, x: float, y: float) -> str:
    x = max(0, min(img.width - 1, int(x)))
    y = max(0, min(img.height - 1, int(y)))
    return rgb_to_hex(img.convert("RGB").getpixel((x, y)))


def rounded(img: Image.Image, size: int, radius: int) -> Image.Image:
    """Square-crop, resize and round an image (cover art)."""
    im = img.convert("RGBA")
    s = min(im.size)
    im = im.crop(((im.width - s) // 2, (im.height - s) // 2, (im.width + s) // 2, (im.height + s) // 2))
    im = im.resize((size, size), Image.LANCZOS)
    mask = Image.new("L", (size * SS, size * SS), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, size * SS - 1, size * SS - 1), radius=radius * SS, fill=255)
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.paste(im, (0, 0), mask.resize((size, size), Image.LANCZOS))
    return out


def dashed_cover(size: int, radius: int, under: str) -> Image.Image:
    """Empty cover slot: dashed rounded square with a music note."""
    big = Image.new("RGBA", (size * SS, size * SS), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    col = hex_to_rgb(mix(under, WHITE, 0.45)) + (255,)
    r, s, step = radius * SS, size * SS, 9 * SS
    pts = []
    for i in range(0, 4 * s, step):                                        # dashes along the square's edge
        pts.append(i)
    for i in range(0, s - 2 * r, step * 2):
        for y in (SS, s - SS):
            d.line((r + i, y, r + min(i + step, s - 2 * r), y), fill=col, width=2 * SS)
        for x in (SS, s - SS):
            d.line((x, r + i, x, r + min(i + step, s - 2 * r)), fill=col, width=2 * SS)
    for cx, cy, a0 in ((r, r, 180), (s - r, r, 270), (s - r, s - r, 0), (r, s - r, 90)):
        d.arc((cx - r + SS, cy - r + SS, cx + r - SS, cy + r - SS), a0, a0 + 90, fill=col, width=2 * SS)
    # note glyph
    cx, cy = s // 2, s // 2
    d.ellipse((cx - 16 * SS, cy + 4 * SS, cx - 2 * SS, cy + 16 * SS), fill=col)
    d.rectangle((cx - 5 * SS, cy - 20 * SS, cx - 1 * SS, cy + 10 * SS), fill=col)
    d.polygon([(cx - 1 * SS, cy - 20 * SS), (cx + 14 * SS, cy - 14 * SS), (cx + 14 * SS, cy - 6 * SS), (cx - 1 * SS, cy - 11 * SS)], fill=col)
    return big.resize((size, size), Image.LANCZOS)


# ------------------------------------------------------------------------------------------ avatars
def initials(name: str) -> str:
    words = [w for w in "".join(ch if ch.isalnum() else " " for ch in (name or "")).split() if w]
    if not words:
        return "?"
    if len(words) == 1:
        return words[0][:2].upper()
    return (words[0][0] + words[1][0]).upper()


def avatar(name: str, size: int, font_path: Optional[str] = None) -> Image.Image:
    """Round badge with the channel's initials, in a colour picked from the name (stable per channel)."""
    idx = int(hashlib.md5((name or "?").encode("utf-8")).hexdigest(), 16) % len(AVATAR_COLORS)
    big = Image.new("RGBA", (size * SS, size * SS), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    d.ellipse((0, 0, size * SS - 1, size * SS - 1), fill=hex_to_rgb(AVATAR_COLORS[idx]) + (255,))
    text = initials(name)
    try:
        font = ImageFont.truetype(font_path, int(size * SS * 0.38)) if font_path else ImageFont.load_default(int(size * SS * 0.38))
    except Exception:
        font = ImageFont.load_default()
    d.text((size * SS / 2, size * SS / 2), text, font=font, fill=(255, 255, 255, 255), anchor="mm")
    return big.resize((size, size), Image.LANCZOS)


# --------------------------------------------------------------------------------------- video box
@lru_cache(maxsize=64)
def _font(path: Optional[str], px: int):
    try:
        return ImageFont.truetype(path, px) if path else ImageFont.load_default(px)
    except Exception:
        return ImageFont.load_default()


def _pill(d: ImageDraw.ImageDraw, x: float, y: float, text: str, font, fg, bg, pad_x=11, pad_y=6, anchor_right=False):
    tw = d.textlength(text, font=font)
    th = font.size if hasattr(font, "size") else 12
    w, h = tw + 2 * pad_x, th + 2 * pad_y
    x1 = x - w if anchor_right else x
    d.rounded_rectangle((x1, y, x1 + w, y + h), radius=h / 2, fill=bg)
    d.text((x1 + w / 2, y + h / 2), text, font=font, fill=fg, anchor="mm")
    return w, h


def fit_into(im: Image.Image, box: Tuple[int, int], fill: str) -> Image.Image:
    bw, bh = box
    s = min(bw / im.width, bh / im.height)
    nw, nh = max(1, int(im.width * s)), max(1, int(im.height * s))
    canvas = Image.new("RGB", box, fill)
    canvas.paste(im.convert("RGB").resize((nw, nh), Image.BILINEAR), ((bw - nw) // 2, (bh - nh) // 2))
    return canvas


@lru_cache(maxsize=16)
def _round_mask(box, radius):
    w, h = box
    m = Image.new("L", (w * 2, h * 2), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, w * 2 - 1, h * 2 - 1), radius=radius * 2, fill=255)
    return m.resize(box, Image.LANCZOS)


@lru_cache(maxsize=8)
def _shade(box):
    bw, bh = box
    over = Image.new("RGBA", box, (0, 0, 0, 0))
    d = ImageDraw.Draw(over)
    shade_h = max(1, int(bh * 0.42))
    for i in range(shade_h):
        a = int(180 * (i / shade_h) ** 1.6)
        d.line((0, bh - shade_h + i, bw, bh - shade_h + i), fill=(0, 0, 0, a))
    return over


def compose_viewer(frame: Optional[Image.Image], box: Tuple[int, int], *, radius: int, page: str, letterbox: str,
                   file_label: str = "", badge: str = "", show_play: bool = True, playing: bool = False,
                   time_left: str = "", time_right: str = "", rng: Tuple[float, float] = (0.0, 1.0),
                   pos: Optional[float] = None, font_path: Optional[str] = None, scale: float = 1.0) -> Image.Image:
    """The 16:9 player picture: the frame (letterboxed) plus file/format pills, a big play button and a
    bottom bar with times, the chosen clip range and the playhead. Rounded, on the card colour."""
    base = fit_into(frame, box, letterbox) if frame is not None else Image.new("RGB", box, letterbox)
    img = Image.alpha_composite(base.convert("RGBA"), _shade(tuple(box)))   # dark fade behind the bottom bar
    # pills, play button and the bar are drawn at 2x and scaled down, so their curves are smooth
    X = 2
    bw, bh = box[0] * X, box[1] * X
    k = scale * X
    over = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
    d = ImageDraw.Draw(over)
    f_small = _font(font_path, max(10, int(11.5 * k)))
    f_bold = _font(font_path, max(10, int(11 * k)))
    pad = int(14 * k)
    if playing:
        _pill(d, pad, pad, "● PREVIEW", f_bold, (255, 255, 255, 255), (224, 70, 78, 255))
    elif file_label:
        maxw = bw * 0.58
        label = file_label
        while d.textlength(label, font=f_small) > maxw and len(label) > 4:
            label = label[:-2]
        if label != file_label:
            label = label.rstrip() + "…"
        _pill(d, pad, pad, label, f_small, (255, 255, 255, 235), (0, 0, 0, 128))
    if badge:
        _pill(d, bw - pad, pad, badge, f_bold, (255, 255, 255, 255), (255, 255, 255, 48), anchor_right=True)
    if show_play and not playing:
        r = int(min(bw, bh) * 0.11)
        cx, cy = bw / 2, bh / 2 - bh * 0.04
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(255, 255, 255, 236))
        t = r * 0.42
        d.polygon([(cx - t * 0.6, cy - t), (cx - t * 0.6, cy + t), (cx + t, cy)], fill=(11, 11, 18, 255))
    # bottom bar
    y = bh - pad - int(6 * k)
    tl_w = d.textlength(time_left, font=f_small) if time_left else 0
    tr_w = d.textlength(time_right, font=f_small) if time_right else 0
    x1, x2 = pad + tl_w + int(12 * k), bw - pad - tr_w - int(12 * k)
    if time_left:
        d.text((pad, y), time_left, font=f_small, fill=(255, 255, 255, 255), anchor="lm")
    if time_right:
        d.text((bw - pad, y), time_right, font=f_small, fill=(255, 255, 255, 230), anchor="rm")
    if x2 > x1 + 10:
        th = max(3, int(5 * k))
        d.rounded_rectangle((x1, y - th / 2, x2, y + th / 2), radius=th / 2, fill=(255, 255, 255, 64))
        a, b = max(0.0, min(1.0, rng[0])), max(0.0, min(1.0, rng[1]))
        if b > a:
            d.rounded_rectangle((x1 + (x2 - x1) * a, y - th / 2, x1 + (x2 - x1) * b, y + th / 2), radius=th / 2,
                                fill=(255, 255, 255, 140))
        p = a if pos is None else max(0.0, min(1.0, pos))
        if pos is not None and p > a:
            d.rounded_rectangle((x1 + (x2 - x1) * a, y - th / 2, x1 + (x2 - x1) * p, y + th / 2), radius=th / 2,
                                fill=(255, 255, 255, 255))
        dot = max(5, int(6.5 * k))
        px = x1 + (x2 - x1) * p
        d.ellipse((px - dot, y - dot, px + dot, y + dot), fill=(255, 255, 255, 255))
    img = Image.alpha_composite(img, over.resize(tuple(box), Image.LANCZOS))
    out = Image.new("RGBA", box, hex_to_rgb(page) + (255,))
    out.paste(img, (0, 0), _round_mask(tuple(box), radius))
    return out


def placeholder(box: Tuple[int, int], *, radius: int, page: str, fill: str, line: str, ink: str, muted: str,
                title: str, sub: str, glyph: str = "✂", font_path: Optional[str] = None,
                bold_path: Optional[str] = None, scale: float = 1.0) -> Image.Image:
    """Empty video box: dashed rounded outline, a round icon and two lines of text."""
    bw, bh = box
    k = scale
    big = Image.new("RGBA", (bw * 2, bh * 2), hex_to_rgb(page) + (255,))
    d = ImageDraw.Draw(big)
    d.rounded_rectangle((2, 2, bw * 2 - 3, bh * 2 - 3), radius=radius * 2, fill=hex_to_rgb(fill) + (255,))
    # dashed outline
    col = hex_to_rgb(line) + (255,)
    r, W, H, dash = radius * 2, bw * 2, bh * 2, int(12 * k)
    for x in range(r, W - r, dash * 2):
        d.line((x, 3, min(x + dash, W - r), 3), fill=col, width=4)
        d.line((x, H - 4, min(x + dash, W - r), H - 4), fill=col, width=4)
    for y in range(r, H - r, dash * 2):
        d.line((3, y, 3, min(y + dash, H - r)), fill=col, width=4)
        d.line((W - 4, y, W - 4, min(y + dash, H - r)), fill=col, width=4)
    for cx, cy, a0 in ((r, r, 180), (W - r, r, 270), (W - r, H - r, 0), (r, H - r, 90)):
        d.arc((cx - r + 3, cy - r + 3, cx + r - 3, cy + r - 3), a0, a0 + 90, fill=col, width=4)
    img = big.resize(box, Image.LANCZOS)
    d = ImageDraw.Draw(img)
    cr = int(26 * k)
    cx, cy = bw / 2, bh / 2 - int(26 * k)
    d.ellipse((cx - cr, cy - cr, cx + cr, cy + cr), fill=hex_to_rgb(mix(fill, ink, 0.07)) + (255,))
    t = cr * 0.42                                                          # drawn play symbol (fonts lack icon glyphs)
    d.polygon([(cx - t * 0.6, cy - t), (cx - t * 0.6, cy + t), (cx + t, cy)], fill=hex_to_rgb(ink) + (255,))
    d.text((cx, cy + cr + int(18 * k)), title, font=_font(bold_path or font_path, int(14 * k)),
           fill=hex_to_rgb(ink) + (255,), anchor="mm")
    sub_font = _font(font_path, int(12 * k))
    words, lines, cur = sub.split(), [], ""
    for wd in words:                                                       # wrap the second line to the box
        trial = (cur + " " + wd).strip()
        if d.textlength(trial, font=sub_font) > bw * 0.8 and cur:
            lines.append(cur)
            cur = wd
        else:
            cur = trial
    if cur:
        lines.append(cur)
    for i, ln in enumerate(lines[:3]):
        d.text((cx, cy + cr + int(40 * k) + i * int(17 * k)), ln, font=sub_font, fill=hex_to_rgb(muted) + (255,), anchor="mm")
    return img


def progress_ring(box: Tuple[int, int], frac: float, *, radius: int, page: str, title: str, sub: str,
                  font_path: Optional[str] = None, bold_path: Optional[str] = None, scale: float = 1.0) -> Image.Image:
    """Download in progress: dark box with a ring showing the percentage."""
    bw, bh = box
    k = scale
    img = Image.new("RGBA", box, (22, 20, 17, 255))
    big = Image.new("RGBA", (bw * 2, bh * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    R, cx, cy = int(43 * k) * 2, bw, bh - int(18 * k) * 2
    w = int(8 * k) * 2
    d.ellipse((cx - R, cy - R, cx + R, cy + R), outline=(255, 255, 255, 40), width=w)
    f = max(0.0, min(1.0, frac))
    if f > 0:
        d.arc((cx - R, cy - R, cx + R, cy + R), -90, -90 + 360 * f, fill=(255, 255, 255, 255), width=w)
    img = Image.alpha_composite(img, big.resize(box, Image.LANCZOS))
    d = ImageDraw.Draw(img)
    d.text((bw / 2, bh / 2 - int(18 * k)), f"{int(f * 100)}%", font=_font(bold_path or font_path, int(18 * k)),
           fill=(255, 255, 255, 255), anchor="mm")
    d.text((bw / 2, bh / 2 + int(42 * k)), title, font=_font(bold_path or font_path, int(13.5 * k)),
           fill=(255, 255, 255, 255), anchor="mm")
    d.text((bw / 2, bh / 2 + int(62 * k)), sub, font=_font(font_path, int(11.5 * k)), fill=(255, 255, 255, 165), anchor="mm")
    out = Image.new("RGBA", box, hex_to_rgb(page) + (255,))
    out.paste(img, (0, 0), _round_mask(box, radius))
    return out


# ------------------------------------------------------------------------------------------ waveform
def peaks(pcm: bytes, n: int = 160) -> List[float]:
    """Bar heights 0..1 (RMS per slice, gently compressed) from 16-bit mono PCM."""
    a = array.array("h")
    a.frombytes(pcm[: len(pcm) - (len(pcm) % 2)])
    if not a:
        return [0.0] * n
    size = max(1, len(a) // n)
    vals = []
    for i in range(n):
        seg = a[i * size:(i + 1) * size]
        if not seg:
            vals.append(0.0)
            continue
        step = max(1, len(seg) // 400)                                     # sample the slice: fast on long songs
        sub = seg[::step]
        vals.append(math.sqrt(sum(x * x for x in sub) / len(sub)) / 32768)
    top = max(vals) or 1.0
    return [min(1.0, (v / top) ** 0.7) for v in vals]


def placeholder_peaks(n: int = 160, seed: int = 7) -> List[float]:
    """Gentle fake waveform shown while the real one is computed (or for silent files)."""
    s = seed
    out = []
    for i in range(n):
        s = (s * 9301 + 49297) % 233280
        t = i / n
        env = 0.35 + 0.65 * abs(math.sin(t * 7.3)) * (0.6 + 0.4 * math.sin(t * 2.1 + 1))
        out.append(max(0.08, env * (0.55 + 0.45 * s / 233280)))
    return out
