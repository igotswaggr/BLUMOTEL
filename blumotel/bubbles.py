"""Bubbly, rounded look for the stock ttk widgets (entries, drop-downs, lists, scrollbars, sliders, progress).

Tk draws ttk widgets as plain rectangles, so this module paints small anti-aliased PNG-style images with Pillow
(rounded fields, pill scrollbar thumbs, a round slider knob, ...) and registers them as ttk *image elements* in a
``bubbly`` theme derived from ``clam``. Images are 9-slice stretched by Tk, so one small image serves every size.

PERFORMANCE: Tk does not stretch the middle of an image element, it TILES it. A tiny image with a 4 px middle
would be drawn hundreds of times per text box (thousands for a list) on every redraw, which made the app crawl.
So each image is drawn small for quality and then ``expand``-ed to a large solid middle (see ``TILE``), so a
widget needs only one or two tiles.

The images are re-painted in place (``PhotoImage.paste``) whenever the palette or light/dark mode changes, so the
cross-fade keeps working. Everything is optional: if Pillow or the theme engine is unavailable, the app simply keeps
the flat ``clam`` look.

The drawing functions (``render_*``) are pure Pillow and unit-testable without Tk.
"""
from __future__ import annotations

from typing import Dict, Optional, Tuple

try:
    from PIL import Image, ImageDraw, ImageFilter
except Exception:  # pragma: no cover - Pillow is a hard requirement of the app, but stay importable without it
    Image = ImageDraw = ImageFilter = None

from .themes import Theme, ensure_contrast, hex_to_rgb, mix

THEME_NAME = "bubbly"
SS = 4                      # supersampling factor for smooth edges

# Base sizes in pixels at 96 dpi (multiplied by the screen scale factor).
FIELD_R = 15                # corner radius of text fields / drop-downs (pill-like at normal heights)
WELL_R = 16                 # corner radius of list "wells"
SCROLL_W = 12               # scrollbar width
SCALE_TRACK_H = 8           # slider track thickness
KNOB_D = 22                 # slider knob diameter
PROG_H = 10                 # progress bar thickness
TILE = {"field": (420, 48), "vpill": 360, "track": 520, "prog": 220}     # size of each image's solid middle


# ------------------------------------------------------------------------------------------- pure drawing
def _rgba(color: str, alpha: int = 255) -> Tuple[int, int, int, int]:
    return (*hex_to_rgb(color), alpha)


def _layer(size: Tuple[int, int], color: str, draw_mask, blur: float = 0.0, alpha: float = 1.0):
    """One solid-colour layer whose coverage comes from ``draw_mask(draw, ss)`` drawn at SS x resolution."""
    w, h = size
    mask = Image.new("L", (w * SS, h * SS), 0)
    draw_mask(ImageDraw.Draw(mask), SS)
    if blur:
        mask = mask.filter(ImageFilter.GaussianBlur(blur * SS))
    mask = mask.resize((w, h), Image.BOX)
    if alpha < 1.0:
        mask = mask.point(lambda v: int(v * alpha))
    out = Image.new("RGBA", (w, h), _rgba(color, 0))
    out.putalpha(mask)
    return out


def _stack(size, *layers):
    out = Image.new("RGBA", size, (0, 0, 0, 0))
    for lay in layers:
        out = Image.alpha_composite(out, lay)
    return out


def _rr(x1, y1, x2, y2, r):
    """Mask painter for a rounded rectangle in *unscaled* pixel coordinates."""
    def paint(d, s):
        d.rounded_rectangle((x1 * s, y1 * s, x2 * s - 1, y2 * s - 1), radius=max(0, r * s), fill=255)
    return paint


def render_field(r: int, fill: str, ring: Optional[str] = None, ring_w: int = 0):
    """Rounded field for 9-slice stretching: (2r+4) square, ``border`` = r. Optional inner ring (focus glow)."""
    n = 2 * r + 4
    layers = [_layer((n, n), fill, _rr(0, 0, n, n, r))]
    if ring and ring_w:
        def ring_paint(d, s):
            d.rounded_rectangle((0, 0, n * s - 1, n * s - 1), radius=r * s, outline=255, width=ring_w * s)
        layers.append(_layer((n, n), ring, ring_paint))
    return _stack((n, n), *layers)


def render_chevron(w: int, h: int, color: str, stroke: float):
    """Soft rounded 'v' arrow for drop-downs (transparent background)."""
    def paint(d, s):
        cx, cy = w / 2, h / 2
        dx, dy = w * 0.20, h * 0.13
        pts = [((cx - dx) * s, (cy - dy) * s), (cx * s, (cy + dy) * s), ((cx + dx) * s, (cy - dy) * s)]
        d.line(pts, fill=255, width=int(stroke * s), joint="curve")
        rad = stroke * s / 2
        for x, y in (pts[0], pts[2]):
            d.ellipse((x - rad, y - rad, x + rad, y + rad), fill=255)
    return _layer((w, h), color, paint)


def render_vpill(w: int, h: int, inset: int, color: str):
    """Vertical pill (scrollbar thumb/track) centred in a w x h image with ``inset`` transparent pixels each side."""
    pw = w - 2 * inset
    return _layer((w, h), color, _rr(inset, inset, w - inset, h - inset, pw / 2))


def render_hpill(w: int, h: int, color: str):
    return _layer((w, h), color, _rr(0, 0, w, h, h / 2))


def render_knob(d: int, margin: int, fill: str, ring: str, shadow: str, ring_w: int):
    """Round slider knob with a soft drop shadow: a coloured centre inside a light ring."""
    n = d + 2 * margin

    def disc(x1, y1, x2, y2):
        def paint(dr, s):
            dr.ellipse((x1 * s, y1 * s, x2 * s - 1, y2 * s - 1), fill=255)
        return paint

    m = margin
    return _stack((n, n),
                  _layer((n, n), shadow, disc(m, m + 1.5, m + d, m + d + 1.5), blur=1.6, alpha=0.55),
                  _layer((n, n), ring, disc(m, m, m + d, m + d)),
                  _layer((n, n), fill, disc(m + ring_w, m + ring_w, m + d - ring_w, m + d - ring_w)))


def expand(im, border: Tuple[int, int, int, int], size: Tuple[int, int]):
    """Grow a 9-slice image to ``size``: corners kept, edges and middle stretched (they are uniform)."""
    l, t, r, b = border
    sw, sh = im.size
    W, H = max(size[0], l + r + 1), max(size[1], t + b + 1)
    if (W, H) == (sw, sh):
        return im
    out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    mw, mh = W - l - r, H - t - b
    xs = [(0, l, 0, l), (l, sw - r, l, mw), (sw - r, sw, W - r, r)]          # (src x1, src x2, dst x, dst w)
    ys = [(0, t, 0, t), (t, sh - b, t, mh), (sh - b, sh, H - b, b)]
    for sx1, sx2, dx, dw in xs:
        for sy1, sy2, dy, dh in ys:
            if dw <= 0 or dh <= 0 or sx2 <= sx1 or sy2 <= sy1:
                continue
            out.paste(im.crop((sx1, sy1, sx2, sy2)).resize((dw, dh), Image.NEAREST), (dx, dy))
    return out


def round_corners(im, radius: int, bg: Optional[str] = None):
    """Return ``im`` with rounded (transparent, or ``bg``-filled) corners - used for cover art and thumbnails."""
    im = im.convert("RGBA")
    w, h = im.size
    mask = Image.new("L", (w * SS, h * SS), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w * SS - 1, h * SS - 1), radius=radius * SS, fill=255)
    mask = mask.resize((w, h), Image.LANCZOS)
    out = Image.new("RGBA", (w, h), _rgba(bg, 255) if bg else (0, 0, 0, 0))
    out.paste(im, (0, 0), mask)
    return out


# ------------------------------------------------------------------------------------- colour choices
def colours(t: Theme) -> Dict[str, str]:
    """Every colour the bubble images use, derived from the theme (kept here so tests can check contrast)."""
    shadow = "#000000" if t.dark else mix(t.accent, "#000000", 0.55)
    # Moving parts (knob, thumb, bar) get >= 3:1 against what they sit on (WCAG 1.4.11 non-text contrast);
    # tracks stay soft so the colourful part pops.
    strong = ensure_contrast(ensure_contrast(t.accent, t.surface, 3.0), t.bg, 3.0)
    track = mix(t.bg, t.outline, 0.16)
    return {
        "field": t.bg, "field_focus": t.focus, "field_hover": mix(t.bg, t.hover, 0.5), "field_dis": t.disabled_bg,
        "field_ring": mix(t.focus, t.accent, 0.8),
        "hdr": t.surface, "hdr_focus": mix(t.surface, t.accent, 0.35) if not t.dark else mix(t.surface, t.accent, 0.22),
        "hdr_hover": mix(t.surface, t.hover, 0.6),
        "arrow": t.text, "arrow_dis": t.disabled_fg,
        "well": t.bg,
        "thumb": strong, "thumb_active": mix(strong, t.text, 0.18),
        "track": track,
        "knob": strong, "knob_active": mix(strong, t.text, 0.18), "knob_dis": t.disabled_fg,
        "knob_ring": "#FFFFFF" if not t.dark else mix(t.surface, "#FFFFFF", 0.85), "shadow": shadow,
        "prog_trough": track, "prog_bar": strong,
    }

# -------------------------------------------------------------------------------------- ttk install
class BubbleTheme:
    """Owns the PhotoImages behind the rounded ttk elements and keeps them in step with the app Theme."""

    def __init__(self, root, style, scale: float = 1.0):
        self.root, self.style = root, style
        self.k = max(1.0, min(3.0, float(scale or 1.0)))
        self.ok = False
        self.photos: Dict[str, object] = {}
        self._last_key = None

    def px(self, v: float) -> int:
        return max(1, int(round(v * self.k)))

    # The fixed geometry of each image (name -> (renderer(theme colours) -> PIL image)).
    def _renderers(self):
        p = self.px
        fr = p(FIELD_R)
        sw = p(SCROLL_W)
        th, kd, km, ph = p(SCALE_TRACK_H), p(KNOB_D), p(3), p(PROG_H)
        ring = max(2, p(3))
        aw, ah = p(22), p(16)
        fw, fh = p(TILE["field"][0]), p(TILE["field"][1])
        fb = (fr + 1,) * 4            # the small image is 2r+4 wide: r+1 corners leave a 2 px uniform middle

        def field(key, ring_key=None):
            return lambda c: expand(render_field(fr, c[key], c[ring_key] if ring_key else None, p(2) if ring_key else 0),
                                    fb, (2 * fr + 4 + fw, 2 * fr + 4 + fh))
        vb = (0, sw // 2 + 1, 0, sw // 2 + 1)
        vpill = lambda inset, key: (lambda c: expand(render_vpill(sw, 2 * sw + 4, inset, c[key]), vb,
                                                     (sw, 2 * sw + 4 + p(TILE["vpill"]))))
        hb = lambda h: (h // 2 + 1, 0, h // 2 + 1, 0)
        hpill = lambda h, key, extra: (lambda c: expand(render_hpill(2 * h + 4, h, c[key]), hb(h), (2 * h + 4 + extra, h)))
        return {
            "entry": field("field"), "entry_focus": field("field_focus", "field_ring"), "entry_dis": field("field_dis"),
            "entry_hover": field("field_hover"),
            "hdr": field("hdr"), "hdr_focus": field("hdr_focus"), "hdr_hover": field("hdr_hover"),
            "arrow": lambda c: render_chevron(aw, ah, c["arrow"], max(1.6, 2.0 * self.k)),
            "arrow_dis": lambda c: render_chevron(aw, ah, c["arrow_dis"], max(1.6, 2.0 * self.k)),
            "vtrough": vpill(p(3), "track"),
            "vthumb": vpill(p(2), "thumb"),
            "vthumb_active": vpill(p(2), "thumb_active"),
            "strough": hpill(th, "track", p(TILE["track"])),
            "knob": lambda c: render_knob(kd, km, c["knob"], c["knob_ring"], c["shadow"], ring),
            "knob_active": lambda c: render_knob(kd, km, c["knob_active"], c["knob_ring"], c["shadow"], ring),
            "knob_dis": lambda c: render_knob(kd, km, c["knob_dis"], c["knob_ring"], c["shadow"], ring),
            "ptrough": hpill(ph, "prog_trough", p(TILE["prog"])),
            "pbar": hpill(ph, "prog_bar", p(TILE["prog"])),
        }

    def render_all(self, t: Theme):
        c = colours(t)
        return {name: fn(c) for name, fn in self._renderers().items()}

    # ------------------------------------------------------------------------------------------ setup
    def install(self, t: Theme) -> bool:
        """Create the ``bubbly`` theme with rounded image elements and switch to it. Safe to call once."""
        if Image is None:
            return False
        try:
            from PIL import ImageTk
            images = self.render_all(t)
            for name, im in images.items():
                self.photos[name] = ImageTk.PhotoImage(im, master=self.root)
            s = self.style
            if THEME_NAME not in s.theme_names():
                s.theme_create(THEME_NAME, parent="clam")
            s.theme_use(THEME_NAME)
            self._create_elements()
            self._create_layouts()
            self.ok = True
            self._last_key = self._key(t)
        except Exception:
            self.ok = False
            try:
                self.style.theme_use("clam")
            except Exception:
                pass
        return self.ok

    def _create_elements(self):
        """Register the image elements. Every stretched element gets an explicit small ``width``/``height``:
        Tk otherwise asks for the size of the (deliberately large) image, which made text boxes ~80 px tall
        and sliders/progress bars hundreds of px wide."""
        s, P, p = self.style, self.photos, self.px
        fr = p(FIELD_R) + 1
        fmin = 2 * fr + 2                                    # natural size of the small rounded field
        pad_x = max(p(8), int(fr * 0.75))
        sw, th, ph = p(SCROLL_W), p(SCALE_TRACK_H), p(PROG_H)
        s.element_create("Entry.field", "image", P["entry"],
                         ("disabled", P["entry_dis"]), ("focus", P["entry_focus"]), ("hover", P["entry_hover"]),
                         border=fr, padding=(pad_x, p(3)), sticky="nsew", width=fmin, height=fmin)
        s.element_create("Combobox.field", "image", P["entry"],
                         ("disabled", P["entry_dis"]), ("focus", P["entry_focus"]), ("hover", P["entry_hover"]),
                         border=fr, padding=(pad_x, p(3), p(4), p(3)), sticky="nsew", width=fmin, height=fmin)
        s.element_create("Header.Combobox.field", "image", P["hdr"],
                         ("disabled", P["entry_dis"]), ("focus", P["hdr_focus"]), ("hover", P["hdr_hover"]),
                         border=fr, padding=(pad_x, p(3), p(4), p(3)), sticky="nsew", width=fmin, height=fmin)
        s.element_create("Combobox.downarrow", "image", P["arrow"], ("disabled", P["arrow_dis"]), sticky="")
        s.element_create("Vertical.Scrollbar.trough", "image", P["vtrough"], border=(0, sw // 2 + 1), sticky="ns",
                         width=sw, height=2 * sw + 4)
        s.element_create("Vertical.Scrollbar.thumb", "image", P["vthumb"],
                         ("pressed", P["vthumb_active"]), ("active", P["vthumb_active"]),
                         border=(0, sw // 2 + 1), sticky="nsew", width=sw, height=2 * sw + 4)
        s.element_create("Horizontal.Scale.trough", "image", P["strough"],
                         border=(th // 2 + 1, 0), padding=0, sticky="ew", width=2 * th + 4, height=th)
        s.element_create("Horizontal.Scale.slider", "image", P["knob"],
                         ("disabled", P["knob_dis"]), ("pressed", P["knob_active"]), ("active", P["knob_active"]), sticky="")
        s.element_create("Horizontal.Progressbar.trough", "image", P["ptrough"],
                         border=(ph // 2 + 1, 0), padding=0, sticky="ew", width=2 * ph + 4, height=ph)
        s.element_create("Horizontal.Progressbar.pbar", "image", P["pbar"],
                         border=(ph // 2 + 1, 0), padding=0, sticky="nsew", width=2 * ph + 4, height=ph)

    def _create_layouts(self):
        s = self.style
        s.layout("TEntry", [("Entry.field", {"sticky": "nswe", "children": [
            ("Entry.padding", {"sticky": "nswe", "children": [("Entry.textarea", {"sticky": "nswe"})]})]})])
        for style_name, field in (("TCombobox", "Combobox.field"), ("Header.TCombobox", "Header.Combobox.field")):
            s.layout(style_name, [(field, {"sticky": "nswe", "children": [
                ("Combobox.downarrow", {"side": "right", "sticky": "ns"}),
                ("Combobox.padding", {"expand": "1", "sticky": "nswe", "children": [
                    ("Combobox.textarea", {"sticky": "nswe"})]})]})])
        s.layout("Vertical.TScrollbar", [("Vertical.Scrollbar.trough", {"sticky": "ns", "children": [
            ("Vertical.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})]})])
        s.layout("Horizontal.TScale", [("Horizontal.Scale.trough", {"sticky": "nswe", "children": [
            ("Horizontal.Scale.slider", {"side": "left", "sticky": ""})]})])
        s.layout("Horizontal.TProgressbar", [("Horizontal.Progressbar.trough", {"sticky": "nswe", "children": [
            ("Horizontal.Progressbar.pbar", {"side": "left", "sticky": "ns"})]})])

    # ------------------------------------------------------------------------------------------ repaint
    @staticmethod
    def _key(t: Theme):
        return tuple(sorted(colours(t).items()))

    def update(self, t: Theme) -> None:
        """Re-paint every element image for ``t`` (in place, so widgets pick it up immediately)."""
        if not self.ok:
            return
        key = self._key(t)
        if key == self._last_key:
            return
        self._last_key = key
        try:
            for name, im in self.render_all(t).items():
                self.photos[name].paste(im)
        except Exception:
            pass
