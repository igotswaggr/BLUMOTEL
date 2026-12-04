"""Widgets for the redesigned interface (inspired by the Xenora fintech design).

Hero        - the big banner: cover-coloured gradient, cover art, huge title, small pill buttons, link box, details.
StepNav     - Track > Source > Clip & export > Caption progress pill in the top bar.
IconChip    - round black icon at the start of each card title.
CardHead    - icon chip + uppercase title + small grey note on the right.
ModeToggle  - sun / moon switch for Light and Dark.
ToggleSwitch- on/off switch (settings menu).
WaveTrim    - waveform with draggable Start/End handles (the main trimming control).
CoverOption - "Spotify cover" / "Custom cover" choice cards.
StatusDot   - coloured dot in the status bar.
Toast       - "Export complete" pop-up in the corner.
SettingsMenu, SetupDialog - the gear menu and the Spotify setup window.
"""
from __future__ import annotations

import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from . import fonts
from .themes import Theme, contrast_ratio, ensure_contrast, mix
from .widgets import ReflowRow, RoundButton, round_rect_points

try:
    from PIL import Image, ImageTk
    from . import artkit
except Exception:  # pragma: no cover
    Image = ImageTk = artkit = None

try:
    from . import icons
except Exception:  # pragma: no cover
    icons = None

WHITE, INK = "#FFFFFF", "#0B0B12"


# ---- smooth drawing helpers: anti-aliased pictures when possible, plain canvas shapes otherwise (tests)
def _put(cv: tk.Canvas, x, y, ph, tags=()) -> bool:
    if ph is None:
        return False
    cv.create_image(int(round(x)), int(round(y)), image=ph, anchor="nw", tags=tags)
    return True


def pill(cv: tk.Canvas, x1, y1, x2, y2, color: str, radius=None, ring=None, ring_w=0, tags=()):
    """Smooth rounded rectangle (radius defaults to a full pill)."""
    w, h = int(round(x2 - x1)), int(round(y2 - y1))
    ph = icons.tk_shape("pill", w, h, color, radius, ring, ring_w) if icons else None
    if not _put(cv, x1, y1, ph, tags):
        r = h / 2 if radius is None else radius
        cv.create_polygon(round_rect_points(x1, y1, x2, y2, r), smooth=True, fill=color,
                          outline=ring or "", width=ring_w if ring else 0, tags=tags)


def circle(cv: tk.Canvas, x1, y1, x2, y2, color: str, ring=None, ring_w=0, tags=()):
    w = int(round(x2 - x1))
    ph = icons.tk_shape("circle", w, w, color, None, ring, ring_w) if icons else None
    if not _put(cv, x1, y1, ph, tags):
        if ring:
            cv.create_oval(x1, y1, x2, y2, fill=ring, outline="", tags=tags)
            x1, y1, x2, y2 = x1 + ring_w, y1 + ring_w, x2 - ring_w, y2 - ring_w
        cv.create_oval(x1, y1, x2, y2, fill=color, outline="", tags=tags)


def glyph(cv: tk.Canvas, name: str, cx, cy, size: int, color: str, bg=None, scale: float = 1.0, tags=()) -> bool:
    """Anti-aliased icon centred on (cx, cy), optionally on a filled circle ``bg``. False if it could not be drawn."""
    size = int(round(size))
    ph = icons.tk_icon(name, size, color, bg, scale) if icons else None
    return _put(cv, cx - size / 2, cy - size / 2, ph, tags)
RED = "#E0464E"


def font(family_role: str, size: int) -> tkfont.Font:
    fam = {"head": fonts.HEAD, "body": fonts.BODY, "soft": fonts.button_font("A")[0]}.get(family_role, fonts.BODY)
    return tkfont.Font(family=fam, size=size, weight="normal")


def chip_colors(t: Theme) -> Tuple[str, str]:
    """(fill, text) of the solid black/white pills and icon chips."""
    return t.text, t.surface


# ============================================================================================== Hero
class HeroPill:
    """A pill button drawn directly on the hero canvas (no widget, so it sits on the gradient seamlessly).

    kind: 'white' (white pill, dark text), 'ghost' (tinted glass, white text), 'dark' (deep colour, white text).
    Offers the same small API as RoundButton (text, command, enabled, set_enabled, set_text, invoke)."""

    def __init__(self, hero: "Hero", key: str, text: str, command=None, kind: str = "ghost", icon: str = ""):
        self.hero, self.key, self.text, self.command, self.kind, self.icon = hero, key, text, command, kind, icon
        self._enabled = True
        self.box = None
        self.tag = f"pill_{key}"

    @property
    def enabled(self) -> bool:
        return self._enabled

    def set_enabled(self, on: bool) -> None:
        self._enabled = bool(on)
        self.hero.redraw_pills()

    def set_text(self, text: str) -> None:
        self.text = text
        self.hero.redraw()

    def invoke(self):
        if self._enabled and self.command:
            self.command()

    _invoke = invoke


class Hero(tk.Canvas):
    """The banner at the top. Call ``set_content(...)`` for the empty / song / playlist states and
    ``set_cover(img)`` with the album art (its colours become the gradient)."""

    BASE_H = 196

    def __init__(self, master, theme: Theme, url_var: tk.StringVar, on_fetch: Callable, scale: float = 1.0):
        super().__init__(master, highlightthickness=0, bd=0, height=int(self.BASE_H * scale), width=600)
        self._theme, self.k = theme, scale
        self.colors = artkit.INDIGO if artkit else ("#05050B", "#1C1650", "#3B5BD9", "#A9CFF5")
        self.cover = None                      # PIL image of the album art (None = dashed slot)
        self.content = dict(eyebrow="Get started", tags=[], title="Paste a Spotify link", sub_bold="",
                            sub_rest="", meta=[("Caption artist", "—"), ("Album", "—"), ("Year", "—")],
                            buttons=[])
        self.pills: Dict[str, HeroPill] = {}
        self.fetch_pill = HeroPill(self, "fetch", "Fetch track", on_fetch, kind="dark")
        self.f_eyebrow, self.f_tag = font("soft", 8), font("soft", 8)
        self.f_title, self.f_sub, self.f_subb = font("head", 30), font("body", 12), font("soft", 12)
        self.f_pill, self.f_label, self.f_meta = font("soft", 9), font("soft", 7), font("soft", 11)
        self.entry = tk.Entry(self, textvariable=url_var, relief="flat", bd=0, highlightthickness=0,
                              bg=WHITE, fg=INK, insertbackground=INK, font=(fonts.BODY, 11))
        self._entry_win = None
        self._photo = self._cover_photo = None
        self._job = None
        self._bg_img = None
        self._layout = {}
        self.bind("<Configure>", lambda e: self.schedule())
        self.configure(bg=theme.bg)

    # ------------------------------------------------------------------------------- content
    def pill(self, key: str, text: str, command=None, kind: str = "ghost", icon: str = "") -> HeroPill:
        p = self.pills.get(key)
        if p is None:
            p = self.pills[key] = HeroPill(self, key, text, command, kind, icon)
        else:
            p.text, p.kind, p.icon = text, kind, icon
            if command is not None:
                p.command = command
        return p

    def set_content(self, **kw) -> None:
        self.content.update(kw)
        self.schedule()

    def set_cover(self, img) -> None:
        self.cover = img
        self.colors = artkit.cover_colors(img) if artkit else self.colors
        self.schedule()

    def apply_theme(self, theme: Theme) -> None:
        self._theme = theme
        self.configure(bg=theme.bg)
        self.schedule()

    # -------------------------------------------------------------------------------- layout
    def schedule(self):
        if self._job is None:
            try:
                self._job = self.after(30, self.redraw)
            except (tk.TclError, AttributeError):
                self._job = None

    def compute(self, w: int) -> dict:
        """Positions of every part for width ``w`` (pure numbers; also used by tests)."""
        k = self.k
        p = int(26 * k)
        stacked = w < int(980 * k)
        cover = int(148 * k) if not stacked else int(118 * k)
        h_top = int(self.BASE_H * k) if not stacked else int(170 * k)
        side_w = int(430 * k)
        lay = {"stacked": stacked, "pad": p, "cover": (p, int(24 * k), cover)}
        if not stacked:
            sx = w - p - side_w
            lay["panel1"] = (sx, int(24 * k), w - p, int(24 * k) + int(86 * k))
            lay["panel2"] = (sx, lay["panel1"][3] + int(10 * k), w - p, h_top - int(24 * k))
            lay["text_right"] = sx - int(24 * k)
            lay["height"] = h_top
        else:
            y = h_top
            half = (w - 2 * p - int(12 * k)) // 2
            if w < int(640 * k):
                lay["panel1"] = (p, y, w - p, y + int(86 * k))
                lay["panel2"] = (p, lay["panel1"][3] + int(10 * k), w - p, lay["panel1"][3] + int(10 * k) + int(64 * k))
            else:
                lay["panel1"] = (p, y, p + half, y + int(86 * k))
                lay["panel2"] = (p + half + int(12 * k), y, w - p, y + int(86 * k))
            lay["text_right"] = w - p
            lay["height"] = lay["panel2"][3] + int(22 * k)
        x1, y1, x2, y2 = lay["panel1"]
        lay["url_pill"] = (x1 + int(16 * k), y1 + int(34 * k), x2 - int(16 * k) - int(118 * k), y1 + int(34 * k) + int(40 * k))
        lay["fetch"] = (lay["url_pill"][2] + int(8 * k), lay["url_pill"][1], x2 - int(16 * k), lay["url_pill"][3])
        lay["text_x"] = p + cover + int(24 * k)
        return lay

    def redraw(self):
        self._job = None
        try:
            w = max(int(self.winfo_width()), 200)
        except tk.TclError:
            return
        if w <= 200 and int(self.cget("width")) > 200:
            w = int(self.cget("width"))
        lay = self.compute(w)
        self._layout = lay
        h = lay["height"]
        if int(self.cget("height")) != h:
            self.configure(height=h)
        self.delete("all")
        if artkit is None:
            return
        k = self.k
        panels = [lay["panel1"] + (int(18 * k),), lay["panel2"] + (int(18 * k),)]
        pills = [lay["url_pill"] + (WHITE,)]
        key = (w, h, tuple(self.colors), self._theme.bg, tuple(panels), tuple(pills), id(self.cover))
        cx, cy, cs = lay["cover"]
        if key != getattr(self, "_bg_key", None):          # the picture only changes with size/colours/cover (not text)
            bg = artkit.render_hero(w, h, self.colors, int(28 * k), self._theme.bg, panels=panels, pills=pills)
            self._bg_img = bg.convert("RGB")             # sampled for text / glass colours
            art = artkit.rounded(self.cover, cs, int(20 * k)) if self.cover is not None else \
                artkit.dashed_cover(cs, int(20 * k), self.colors[2])
            try:
                self._photo = ImageTk.PhotoImage(bg)
                self._cover_photo = ImageTk.PhotoImage(art)
            except Exception:                          # no display (tests)
                self._photo = self._cover_photo = None
            self._bg_key = key
        if self._photo is not None:
            self.create_image(0, 0, image=self._photo, anchor="nw")
            self.create_image(cx, cy, image=self._cover_photo, anchor="nw")
        self._draw_text(lay)
        self._draw_panels(lay)
        self.redraw_pills()

    def _ink(self, x, y, alpha=1.0):
        """White text colour, softened toward the background underneath for secondary text."""
        under = artkit.sample(self._bg_img, x, y)
        return WHITE if alpha >= 1 else mix(WHITE, under, 1 - alpha)

    def _glass(self, x, y, amount=0.14):
        under = artkit.sample(self._bg_img, x, y)
        fill = mix(under, WHITE, amount)
        for _ in range(8):                                            # keep white text readable on the chip
            if contrast_ratio(WHITE, fill) >= 4.5:
                break
            fill = mix(fill, "#000000", 0.15)
        return fill

    def _chip(self, x, y, text, fnt, fill, fg, padx=10, h=None):
        k = self.k
        tw = fnt.measure(text)
        h = h or int(22 * k)
        pill(self, x, y, x + tw + 2 * padx * k, y + h, fill)
        self.create_text(x + padx * k + tw / 2, y + h / 2, text=text, fill=fg, font=fnt)
        return tw + 2 * padx * k

    def _fit(self, text: str, fnt, width: int) -> str:
        if fnt.measure(text) <= width:
            return text
        while len(text) > 1 and fnt.measure(text + "…") > width:
            text = text[:-1]
        return text.rstrip() + "…"

    def _draw_text(self, lay):
        k, c = self.k, self.content
        x, right = lay["text_x"], lay["text_right"]
        y = lay["cover"][1] + int(4 * k)
        eb = (c.get("eyebrow") or "").upper()
        ex = x
        if eb:
            self.create_text(ex, y + int(11 * k), text=" ".join(eb), anchor="w", fill=self._ink(ex, y, 0.65), font=self.f_eyebrow)
            ex += self.f_eyebrow.measure(" ".join(eb)) + int(12 * k)
        for tag in c.get("tags") or []:
            ex += self._chip(ex, y, str(tag).upper(), self.f_tag, self._glass(ex + 10, y + 10), WHITE) + int(8 * k)
        y += int(30 * k)
        title = self._fit((c.get("title") or "").upper(), self.f_title, right - x)
        self.create_text(x, y, text=title, anchor="nw", fill=WHITE, font=self.f_title)
        y += self.f_title.metrics("linespace") + int(2 * k)
        bx = x
        if c.get("sub_bold"):
            self.create_text(bx, y, text=c["sub_bold"], anchor="nw", fill=WHITE, font=self.f_subb)
            bx += self.f_subb.measure(c["sub_bold"])
        if c.get("sub_rest"):
            rest = self._fit(c["sub_rest"], self.f_sub, right - bx)
            self.create_text(bx, y + 1, text=rest, anchor="nw", fill=self._ink(bx + 20, y + 8, 0.8), font=self.f_sub)
        lay["buttons_y"] = lay["cover"][1] + lay["cover"][2] - int(32 * k)

    def _draw_panels(self, lay):
        k = self.k
        x1, y1, x2, y2 = lay["panel1"]
        self.create_text(x1 + int(16 * k), y1 + int(18 * k), text=" ".join("SPOTIFY TRACK OR PLAYLIST LINK"), anchor="w",
                         fill=self._ink(x1 + 20, y1 + 18, 0.6), font=self.f_label)
        ux1, uy1, ux2, uy2 = lay["url_pill"]
        pad = int(16 * k)
        # (re)placed on every redraw: delete("all") also removes the window item, never the Entry itself
        self._entry_win = self.create_window(ux1 + pad, (uy1 + uy2) / 2, window=self.entry, anchor="w",
                                             width=max(40, ux2 - ux1 - 2 * pad))
        x1, y1, x2, y2 = lay["panel2"]
        meta = self.content.get("meta") or []
        if meta:
            cw = (x2 - x1 - int(32 * k)) / len(meta)
            for i, (label, value) in enumerate(meta):
                mx = x1 + int(16 * k) + i * cw
                self.create_text(mx, y1 + int(18 * k), text=" ".join(str(label).upper()), anchor="w",
                                 fill=self._ink(mx + 10, y1 + 18, 0.6), font=self.f_label)
                self.create_text(mx, y1 + int(38 * k), text=self._fit(str(value or "—"), self.f_meta, int(cw - 8 * k)),
                                 anchor="w", fill=WHITE, font=self.f_meta)

    def redraw_pills(self):
        if not self._layout or self._bg_img is None:
            return
        k = self.k
        self.delete("pills")
        x = self._layout["text_x"]
        y = self._layout.get("buttons_y", 0)
        for key in self.content.get("buttons") or []:
            p = self.pills.get(key)
            if p is None:
                continue
            w = self._draw_pill(p, x, y, int(32 * k))
            x += w + int(8 * k)
        fx1, fy1, fx2, fy2 = self._layout["fetch"]
        self._draw_pill(self.fetch_pill, fx1, fy1, fy2 - fy1, width=fx2 - fx1)

    def _draw_pill(self, p: HeroPill, x, y, h, width=None):
        k = self.k
        tw = self.f_pill.measure(p.text)
        icon = int(h - 8 * k) if p.icon else 0
        w = width or (tw + int(24 * k) + (icon + int(6 * k) if icon else 0))
        if p.kind == "white":
            fill, fg, ifill, ifg = WHITE, INK, self.colors[0], WHITE
        elif p.kind == "dark":
            fill, fg, ifill, ifg = self.colors[0], WHITE, WHITE, INK
        else:
            fill = self._glass(x + w / 2, y + h / 2, 0.14)
            fg, ifill, ifg = WHITE, mix(fill, WHITE, 0.16), WHITE
        if not p.enabled:
            fg = mix(fg, fill, 0.55)
            ifg = mix(ifg, ifill, 0.55)
        tags = ("pills", p.tag)
        pill(self, x, y, x + w, y + h, fill, tags=tags)
        tx = x + w / 2
        if icon:
            ix = x + int(4 * k)
            self.create_oval(ix, y + int(4 * k), ix + icon, y + int(4 * k) + icon, fill=ifill, outline="", tags=tags)
            self.create_text(ix + icon / 2, y + h / 2, text=p.icon, fill=ifg, font=(fonts.FALLBACK, 9), tags=tags)
            tx = ix + icon + int(8 * k) + tw / 2
        self.create_text(tx, y + h / 2, text=p.text, fill=fg, font=self.f_pill, tags=tags)
        self.tag_bind(p.tag, "<Button-1>", lambda e, pp=p: pp.invoke())
        self.tag_bind(p.tag, "<Enter>", lambda e, pp=p: self.configure(cursor="hand2" if pp.enabled else ""))
        self.tag_bind(p.tag, "<Leave>", lambda e: self.configure(cursor=""))
        p.box = (x, y, x + w, y + h)
        return w


# =========================================================================================== StepNav
class StepNav(tk.Canvas):
    """Track > Source > Clip & export > Caption. ``set_state(done, current)`` (0-based)."""

    STEPS = ("Track", "Source", "Clip & export", "Caption")

    def __init__(self, master, theme: Theme, scale: float = 1.0):
        self.k = scale
        self.f = font("soft", 10)
        self.f_num = font("soft", 8)
        self.done, self.current = set(), 0
        self._theme = theme
        self.widths = [self.f.measure(s) + int(56 * scale) for s in self.STEPS]
        super().__init__(master, highlightthickness=0, bd=0, width=sum(self.widths) + int(18 * scale),
                         height=int(48 * scale))
        self.apply_theme(theme)

    def set_state(self, done, current: int) -> None:
        self.done, self.current = set(done), current
        self._draw()

    def apply_theme(self, theme: Theme) -> None:
        self._theme = theme
        self.configure(bg=theme.bg)
        self._draw()

    def _draw(self):
        self.delete("all")
        t, k = self._theme, self.k
        w, h = int(self.cget("width")), int(self.cget("height"))
        pill(self, 0, 0, w, h, t.surface)
        x = int(5 * k)
        for i, (name, sw) in enumerate(zip(self.STEPS, self.widths)):
            on = i == self.current
            done = i in self.done and not on
            if on:
                pill(self, x, int(5 * k), x + sw, h - int(5 * k), t.text)
            r = int(10 * k)
            cx, cy = x + int(14 * k) + r, h // 2
            circ = t.surface if on else (t.accent if done else t.bg)
            if done:
                if not glyph(self, "check", cx, cy, 2 * r, t.accent_fg, circ, 0.62):
                    circle(self, cx - r, cy - r, cx + r, cy + r, circ)
                    self.create_line(cx - 4 * k, cy, cx - 1 * k, cy + 3 * k, cx + 4.5 * k, cy - 3.5 * k,
                                     fill=t.accent_fg, width=max(2, 2 * k), capstyle="round", joinstyle="round")
            else:
                circle(self, cx - r, cy - r, cx + r, cy + r, circ)
                self.create_text(cx, cy, text=str(i + 1), fill=t.text if on else t.muted, font=self.f_num)
            self.create_text(cx + r + int(8 * k), cy, text=name, anchor="w",
                             fill=t.surface if on else t.muted, font=self.f)
            x += sw


# ===================================================================================== cards / chips
class IconChip(tk.Canvas):
    """Round icon at the start of a card title. glyph: 'play', 'cut', 'spark', 'list', 'edit'."""

    def __init__(self, master, theme: Theme, glyph: str, size: int = 30, bg_role: str = "surface"):
        self.glyph, self.size, self.bg_role = glyph, size, bg_role
        super().__init__(master, width=size, height=size, highlightthickness=0, bd=0)
        self.apply_theme(theme)

    def apply_theme(self, theme: Theme) -> None:
        self._theme = theme
        self.configure(bg=getattr(theme, self.bg_role))
        self._draw()

    def _draw(self):
        self.delete("all")
        t, s = self._theme, self.size
        fill, fg = chip_colors(t)
        if glyph(self, self.glyph, s / 2, s / 2, s, fg, fill, 0.6):
            return
        self.create_oval(1, 1, s - 1, s - 1, fill=fill, outline="")
        c, a = s / 2, s * 0.22
        if self.glyph == "play":
            self.create_polygon(c - a * 0.7, c - a, c - a * 0.7, c + a, c + a, c, fill=fg, outline="")
        elif self.glyph == "cut":                                    # two blades
            self.create_line(c - a, c - a, c + a, c + a, fill=fg, width=2, capstyle="round")
            self.create_line(c - a, c + a, c + a, c - a, fill=fg, width=2, capstyle="round")
            self.create_oval(c - a - 3, c + a - 3, c - a + 3, c + a + 3, outline=fg, width=1.6)
            self.create_oval(c + a - 3, c + a - 3, c + a + 3, c + a + 3, outline=fg, width=1.6)
        elif self.glyph == "spark":                                  # four-point star
            self.create_polygon(c, c - a * 1.2, c + a * 0.3, c - a * 0.3, c + a * 1.2, c, c + a * 0.3, c + a * 0.3,
                                c, c + a * 1.2, c - a * 0.3, c + a * 0.3, c - a * 1.2, c, c - a * 0.3, c - a * 0.3,
                                fill=fg, outline="")
        elif self.glyph == "list":
            for dy in (-a * 0.8, 0, a * 0.8):
                self.create_line(c - a, c + dy, c + a, c + dy, fill=fg, width=2, capstyle="round")
        else:                                                        # edit: a pencil stroke
            self.create_line(c - a, c + a, c + a, c - a, fill=fg, width=3, capstyle="round")


class CardHead(ttk.Frame):
    """Icon chip + UPPERCASE title, with a small grey note on the right (``set_note``)."""

    def __init__(self, master, theme: Theme, glyph: str, title: str, note: str = "", scale: float = 1.0):
        super().__init__(master, style="Card.TFrame")
        self.columnconfigure(2, weight=1)
        self.chip = IconChip(self, theme, glyph, size=int(30 * scale))
        self.chip.grid(row=0, column=0, padx=(0, 10))
        self.title = title
        self.title_lbl = ttk.Label(self, text=title.upper(), style="CardHead.TLabel")
        self.title_lbl.grid(row=0, column=1, sticky="w")
        self.note_var = tk.StringVar(value=note.upper())
        self.note_lbl = ttk.Label(self, textvariable=self.note_var, style="CardNote.TLabel", anchor="e")
        self.note_lbl.grid(row=0, column=2, sticky="e", padx=(10, 0))

    def set_note(self, note: str) -> None:
        self.note_var.set((note or "").upper())


class ModeToggle(tk.Canvas):
    """Sun / moon switch. ``value`` is "Light" or "Dark"; ``on_change(value)`` is called when clicked."""

    def __init__(self, master, theme: Theme, value: str, on_change: Callable[[str], None], scale: float = 1.0):
        self.k = scale
        self.value, self.on_change = value, on_change
        d = int(32 * scale)
        self.d = d
        super().__init__(master, width=2 * d + int(8 * scale), height=d + int(8 * scale), highlightthickness=0, bd=0,
                         cursor="hand2")
        self.bind("<Button-1>", self._click)
        self.apply_theme(theme)

    def set(self, value: str) -> None:
        self.value = value
        self._draw()

    def _click(self, e):
        new = "Light" if e.x < int(self.cget("width")) / 2 else "Dark"
        if new != self.value:
            self.value = new
            self._draw()
            self.on_change(new)

    def apply_theme(self, theme: Theme) -> None:
        self._theme = theme
        self.configure(bg=theme.bg)
        self._draw()

    def _draw(self):
        self.delete("all")
        t, k, d = self._theme, self.k, self.d
        w, h = int(self.cget("width")), int(self.cget("height"))
        pill(self, 0, 0, w, h, t.surface)
        fill, fg = chip_colors(t)
        for i, which in enumerate(("Light", "Dark")):
            x = int(4 * k) + i * d
            on = self.value == which
            if glyph(self, "sun" if which == "Light" else "moon", x + d / 2, int(4 * k) + d / 2, d,
                     fg if on else t.muted, fill if on else None, 0.62):
                continue
            if on:
                self.create_oval(x, int(4 * k), x + d, int(4 * k) + d, fill=fill, outline="")
            col = fg if on else t.muted
            cx, cy = x + d / 2, int(4 * k) + d / 2
            if which == "Light":                                     # sun
                r = d * 0.16
                self.create_oval(cx - r, cy - r, cx + r, cy + r, fill=col, outline="")
                for i2 in range(8):
                    import math
                    a = i2 * math.pi / 4
                    self.create_line(cx + math.cos(a) * r * 1.6, cy + math.sin(a) * r * 1.6,
                                     cx + math.cos(a) * r * 2.3, cy + math.sin(a) * r * 2.3, fill=col, width=max(1.5, 1.5 * k))
            else:                                                    # moon
                r = d * 0.24
                self.create_oval(cx - r, cy - r, cx + r, cy + r, fill=col, outline="")
                self.create_oval(cx - r * 0.35, cy - r * 1.1, cx + r * 1.4, cy + r * 0.6, fill=fill if on else t.surface, outline="")


class ToggleSwitch(tk.Canvas):
    """iOS-style on/off switch bound to a BooleanVar-like (get/set) object."""

    def __init__(self, master, theme: Theme, value: bool, on_change: Callable[[bool], None], scale: float = 1.0,
                 bg_role: str = "surface"):
        self.k, self.value, self.on_change, self.bg_role = scale, bool(value), on_change, bg_role
        super().__init__(master, width=int(44 * scale), height=int(26 * scale), highlightthickness=0, bd=0, cursor="hand2")
        self.bind("<Button-1>", lambda e: self.toggle())
        self.apply_theme(theme)

    def toggle(self):
        self.value = not self.value
        self._draw()
        self.on_change(self.value)

    def apply_theme(self, theme: Theme) -> None:
        self._theme = theme
        self.configure(bg=getattr(theme, self.bg_role))
        self._draw()

    def _draw(self):
        self.delete("all")
        t, k = self._theme, self.k
        w, h = int(self.cget("width")), int(self.cget("height"))
        fill, fg = chip_colors(t)
        pill(self, 0, 0, w, h, fill if self.value else mix(t.outline, t.surface, 0.55))
        r = int(h / 2 - 3 * k)
        cx = w - h // 2 if self.value else h // 2
        circle(self, cx - r, h // 2 - r, cx + r, h // 2 + r, fg if self.value else WHITE)


class StatusDot(tk.Canvas):
    def __init__(self, master, theme: Theme, scale: float = 1.0):
        self.k = scale
        self.kind = "idle"
        s = int(16 * scale)
        super().__init__(master, width=s, height=s, highlightthickness=0, bd=0)
        self.apply_theme(theme)

    def set_kind(self, kind: str) -> None:            # idle | ok | busy | error | preview
        self.kind = kind
        self._draw()

    def apply_theme(self, theme: Theme) -> None:
        self._theme = theme
        self.configure(bg=theme.bg)
        self._draw()

    def color(self) -> str:
        t = self._theme
        return {"ok": t.ok, "busy": t.accent, "error": t.error, "preview": RED}.get(self.kind, mix(t.accent, t.muted, 0.4))

    def _draw(self):
        self.delete("all")
        s = int(self.cget("width"))
        c = self.color()
        circle(self, 0, 0, s, s, c, ring=mix(c, self._theme.bg, 0.75), ring_w=s * 0.25)


# ========================================================================================= WaveTrim
class WaveTrim(tk.Canvas):
    """Waveform with draggable Start / End handles.

    ``on_change(which, seconds)`` fires while dragging ("start"/"end"); ``set_range(start, end, duration)`` keeps it
    in sync with the clip; ``set_playhead(seconds or None)`` shows the preview position."""

    N = 120

    def __init__(self, master, theme: Theme, on_change: Callable[[str, float], None],
                 on_key: Callable[[str, int], None], scale: float = 1.0):
        self.k = scale
        super().__init__(master, height=int(58 * scale), width=200, highlightthickness=0, bd=0, takefocus=1, cursor="hand2")
        self._theme = theme
        self.on_change, self.on_key = on_change, on_key
        self.bars = artkit.placeholder_peaks(self.N) if artkit else [0.5] * self.N
        self.start = self.end = 0.0
        self.duration = 0.0
        self.playhead: Optional[float] = None
        self.active = "start"
        self._drag: Optional[str] = None
        self.enabled = False
        self.bind("<Configure>", lambda e: self._draw())
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<B1-Motion>", self._motion)
        self.bind("<ButtonRelease-1>", lambda e: setattr(self, "_drag", None))
        for seq, d in (("<Left>", -1), ("<Right>", 1), ("<Shift-Left>", -10), ("<Shift-Right>", 10)):
            self.bind(seq, lambda e, dd=d: self.on_key(self.active, dd))
        self.apply_theme(theme)

    def set_bars(self, bars: Sequence[float]) -> None:
        if bars:
            n = len(bars)
            self.bars = [bars[int(i * n / self.N)] for i in range(self.N)]
        self._draw()

    def set_range(self, start: float, end: float, duration: float) -> None:
        self.start, self.end, self.duration = start, end, duration
        self.enabled = duration > 0
        self._draw()

    def set_playhead(self, sec: Optional[float]) -> None:
        self.playhead = sec
        self._draw()

    def apply_theme(self, theme: Theme) -> None:
        self._theme = theme
        self.configure(bg=theme.surface)
        self._draw()

    # ------------------------------------------------------------------------------- geometry
    def _x(self, sec: float) -> float:
        w = max(int(self.winfo_width()), int(self.cget("width")))
        m = int(10 * self.k)
        return m + (w - 2 * m) * (sec / self.duration if self.duration else 0)

    def sec_at(self, x: float) -> float:
        w = max(int(self.winfo_width()), int(self.cget("width")))
        m = int(10 * self.k)
        f = (x - m) / max(1, (w - 2 * m))
        return max(0.0, min(1.0, f)) * self.duration

    def _press(self, e):
        try:
            self.focus_set()
        except tk.TclError:
            pass
        if not self.enabled:
            return
        xs, xe = self._x(self.start), self._x(self.end)
        self._drag = "start" if abs(e.x - xs) <= abs(e.x - xe) else "end"
        self.active = self._drag
        self._motion(e)

    def _motion(self, e):
        if not self._drag or not self.enabled:
            return
        self.on_change(self._drag, self.sec_at(e.x))

    def _draw(self):
        self.delete("all")
        t, k = self._theme, self.k
        w = max(int(self.winfo_width()), int(self.cget("width")))
        h = int(self.cget("height"))
        m = int(10 * k)
        n = len(self.bars)
        bw = (w - 2 * m) / n
        a = (self.start / self.duration) if self.duration else 0.18
        b = (self.end / self.duration) if self.duration else 0.62
        ph = (self.playhead / self.duration) if (self.playhead is not None and self.duration) else None
        base_out = mix(t.outline, t.surface, 0.72)
        inside_top, inside_bot = t.text, t.accent
        for i, v in enumerate(self.bars):
            f = (i + 0.5) / n
            bh = max(2, v * (h - 12 * k))
            x1 = m + i * bw + bw * 0.18
            x2 = m + (i + 1) * bw - bw * 0.18
            if a <= f <= b and self.enabled:
                col = mix(inside_top, inside_bot, 0.25 + 0.5 * (1 - v))
                if ph is not None and f <= ph:
                    col = mix(RED, WHITE, 0.25 * (1 - v))
            else:
                col = base_out
            self.create_rectangle(x1, h - 4 * k - bh, x2, h - 4 * k, fill=col, outline="")
        if not self.enabled:
            return
        for sec, key in ((self.start, "start"), (self.end, "end")):
            x = int(round(self._x(sec)))
            lw = max(2, int(round(2.5 * k)))
            pill(self, x - lw / 2, 1, x - lw / 2 + lw, h - 1, t.text)                  # handle bar (rounded ends)
            r = int(8 * k) + 3
            cy = h // 2
            circle(self, x - r, cy - r, x + r, cy + r, t.text, ring=t.surface, ring_w=3)
        if ph is not None:
            x = self._x(self.playhead)
            self.create_line(x, 0, x, h, fill=RED, width=max(2, 2 * k))


# ======================================================================================= CoverOption
class CoverOption(tk.Canvas):
    """Choice card with a small square picture, a title and a hint. ``selected`` draws an outline."""

    def __init__(self, master, theme: Theme, title: str, hint: str, command=None, scale: float = 1.0):
        self.k = scale
        self.title, self.hint, self.command = title, hint, command
        self.text = title
        self.selected = False
        self._enabled = True
        self.thumb = None                 # PIL image
        self._photo = None
        self.f_t, self.f_h = font("soft", 10), font("body", 9)
        super().__init__(master, height=int(60 * scale), width=int(170 * scale), highlightthickness=0, bd=0, cursor="hand2")
        self.bind("<Configure>", lambda e: self._draw())
        self.bind("<Button-1>", lambda e: self.invoke())
        self.apply_theme(theme)

    @property
    def enabled(self) -> bool:
        return self._enabled

    def set_enabled(self, on: bool) -> None:
        self._enabled = bool(on)
        self._draw()

    def invoke(self):
        if self._enabled and self.command:
            self.command()

    _invoke = invoke

    def set(self, title=None, hint=None, thumb=None, selected=None):
        if title is not None:
            self.title = self.text = title
        if hint is not None:
            self.hint = hint
        if thumb is not None or thumb is False:
            self.thumb = thumb or None
        if selected is not None:
            self.selected = bool(selected)
        self._draw()

    def apply_theme(self, theme: Theme) -> None:
        self._theme = theme
        self.configure(bg=theme.surface)
        self._draw()

    def _draw(self):
        self.delete("all")
        t, k = self._theme, self.k
        w = max(int(self.winfo_width()), int(self.cget("width")))
        h = int(self.cget("height"))
        fill = t.bg
        pill(self, 1, 1, w - 1, h - 1, fill, radius=int(16 * k), ring=t.text if self.selected else None,
             ring_w=2 if self.selected else 0)
        s = h - int(20 * k)
        x0, y0 = int(10 * k), int(10 * k)
        if self.thumb is not None and artkit is not None:
            try:
                self._photo = ImageTk.PhotoImage(artkit.rounded(self.thumb, s, int(10 * k)))
                self.create_image(x0, y0, image=self._photo, anchor="nw")
            except Exception:
                self._photo = None
        else:
            pill(self, x0, y0, x0 + s, y0 + s, mix(t.bg, t.text, 0.06), radius=int(10 * k))
            if not glyph(self, "plus", x0 + s / 2, y0 + s / 2, int(s * 0.6), t.muted):
                self.create_text(x0 + s / 2, y0 + s / 2, text="+", fill=t.muted, font=font("soft", 14))
        col_t = t.text if self._enabled else t.disabled_fg
        self.create_text(x0 + s + int(10 * k), h / 2 - int(8 * k), text=self.title, anchor="w", fill=col_t, font=self.f_t)
        self.create_text(x0 + s + int(10 * k), h / 2 + int(10 * k), text=self.hint, anchor="w", fill=t.muted, font=self.f_h)


# ============================================================================================ Toast
class Toast(tk.Canvas):
    """'Export complete' pop-up in the bottom-right corner; slides up, hides itself after a few seconds."""

    def __init__(self, master, theme: Theme, scale: float = 1.0):
        self.k = scale
        self.f_t, self.f_s = font("soft", 11), font("body", 9)
        super().__init__(master, width=int(440 * scale), height=int(78 * scale), highlightthickness=0, bd=0)
        self._theme = theme
        self.accent = "#B8893F"
        self.title, self.sub = "", ""
        self._job = self._anim = None
        self.visible = False
        self.bind("<Button-1>", lambda e: self.hide())

    def apply_theme(self, theme: Theme) -> None:
        self._theme = theme
        if self.visible:
            self._draw()

    def show(self, title: str, sub: str, accent: Optional[str] = None, ms: int = 6000, animate: bool = True):
        self.title, self.sub = title, sub
        if accent:
            self.accent = accent
        self._draw()
        self.visible = True
        pad = int(24 * self.k)
        self._y = int(30 * self.k) if animate else 0
        self.place(relx=1.0, rely=1.0, anchor="se", x=-pad, y=-int(46 * self.k) + self._y)
        self.lift()
        if animate:
            self._slide()
        if self._job is not None:
            try:
                self.after_cancel(self._job)
            except tk.TclError:
                pass
        self._job = self.after(ms, self.hide)

    def _slide(self):
        if self._y <= 0:
            return
        self._y = max(0, int(self._y * 0.6) - 1)
        pad = int(24 * self.k)
        self.place_configure(y=-int(46 * self.k) + self._y, x=-pad)
        self._anim = self.after(16, self._slide)

    def hide(self):
        self._job = None
        self.visible = False
        try:
            self.place_forget()
        except tk.TclError:
            pass

    def _draw(self):
        self.delete("all")
        t, k = self._theme, self.k
        w, h = int(self.cget("width")), int(self.cget("height"))
        fill, fg = chip_colors(t)
        self.configure(bg=t.bg)
        pill(self, 0, 0, w, h, fill, radius=int(22 * k))
        r = int(22 * k)
        cx, cy = int(18 * k) + r, h // 2
        if not glyph(self, "check", cx, cy, 2 * r, WHITE, self.accent, 0.6):
            self.create_oval(cx - r, cy - r, cx + r, cy + r, fill=self.accent, outline="")
            self.create_line(cx - 8 * k, cy, cx - 2 * k, cy + 6 * k, cx + 9 * k, cy - 7 * k, fill=WHITE,
                             width=max(2, 3 * k), capstyle="round", joinstyle="round")
        tx = cx + r + int(14 * k)
        self.create_text(tx, cy - int(10 * k), text=self.title, anchor="w", fill=fg, font=self.f_t)
        self.create_text(tx, cy + int(11 * k), text=self.sub, anchor="w", fill=mix(fg, fill, 0.32), font=self.f_s)
        bx = w - int(54 * k)                                          # little sound-wave mark (the chime played)
        for i, hh in enumerate((8, 16, 22, 12, 18, 7)):
            x = bx + i * int(6 * k)
            self.create_line(x, cy + hh * k / 2, x, cy - hh * k / 2, fill=mix(fg, fill, 0.2), width=max(2, 2.5 * k),
                             capstyle="round")


# ======================================================================================= top-bar bits
class PalettePill(tk.Canvas):
    """Rounded pill in the top bar: colour dot + palette name + caret. ``on_open(x, y)`` gets screen coordinates
    just below the pill (for the palette menu)."""

    def __init__(self, master, theme: Theme, name: str, on_open: Callable[[int, int], None], scale: float = 1.0):
        self.k, self.name, self.on_open = scale, name, on_open
        self.f = font("soft", 10)
        super().__init__(master, height=int(40 * scale), width=self._want_w(), highlightthickness=0, bd=0, cursor="hand2")
        self.bind("<Button-1>", lambda e: self._open())
        self.apply_theme(theme)

    def _want_w(self) -> int:
        return self.f.measure(self.name) + int(70 * self.k)

    def _open(self):
        try:
            x, y = self.winfo_rootx(), self.winfo_rooty() + self.winfo_height() + 4
        except tk.TclError:
            x = y = 0
        self.on_open(x, y)

    def set_name(self, name: str) -> None:
        self.name = name
        self.configure(width=self._want_w())
        self._draw()

    def configure_values(self, values=None):     # (compatibility with the old palette Combobox)
        pass

    def apply_theme(self, theme: Theme) -> None:
        self._theme = theme
        self.configure(bg=theme.bg)
        self._draw()

    def _draw(self):
        self.delete("all")
        t, k = self._theme, self.k
        w, h = self._want_w(), int(self.cget("height"))
        pill(self, 0, 0, w, h, t.surface)
        r = int(8 * k)
        cx, cy = int(16 * k) + r, h // 2
        cols = (t.accent, mix(t.accent, t.text, 0.45), mix(t.accent, t.surface, 0.5), t.text)
        ph = icons.tk_swatch(2 * r, cols) if icons else None
        if not _put(self, cx - r, cy - r, ph):
            for i, c in enumerate(cols):                               # little four-colour swatch
                self.create_arc(cx - r, cy - r, cx + r, cy + r, start=90 * i, extent=90, fill=c, outline="")
        self.create_text(cx + r + int(10 * k), cy, text=self.name, anchor="w", fill=t.text, font=self.f)
        ax = w - int(18 * k)
        if not glyph(self, "caret", ax, cy, int(16 * k), t.muted):
            a = 3.5 * k
            self.create_polygon(ax - a, cy - a / 2, ax + a, cy - a / 2, ax, cy + a / 1.2, fill=t.muted, outline="")


class IconButton(tk.Canvas):
    """Round button with a drawn icon (glyph 'gear')."""

    def __init__(self, master, theme: Theme, glyph: str, command, scale: float = 1.0, bg_role: str = "bg"):
        self.k, self.glyph, self.command, self.bg_role = scale, glyph, command, bg_role
        self._hover = False
        s = int(40 * scale)
        super().__init__(master, width=s, height=s, highlightthickness=0, bd=0, cursor="hand2")
        self.bind("<Button-1>", lambda e: self.command and self.command())
        self.bind("<Enter>", lambda e: self._set_hover(True))
        self.bind("<Leave>", lambda e: self._set_hover(False))
        self.apply_theme(theme)

    def _set_hover(self, on):
        self._hover = on
        self._draw()

    def invoke(self):
        if self.command:
            self.command()

    def apply_theme(self, theme: Theme) -> None:
        self._theme = theme
        self.configure(bg=getattr(theme, self.bg_role))
        self._draw()

    def _draw(self):
        import math
        self.delete("all")
        t = self._theme
        s = int(self.cget("width"))
        fill = mix(t.surface, t.text, 0.07) if self._hover else t.surface
        if glyph(self, self.glyph, s / 2, s / 2, s, t.text, fill, 0.56):
            return
        self.create_oval(1, 1, s - 1, s - 1, fill=fill, outline="")
        c = s / 2
        if self.glyph == "gear":
            ro, ri = s * 0.26, s * 0.19
            pts = []
            for i in range(16):
                a = i * math.pi / 8
                r = ro if i % 2 == 0 else ri
                for da in (-0.17, 0.17):
                    pts += [c + math.cos(a + da) * r, c + math.sin(a + da) * r]
            self.create_polygon(pts, fill=t.text, outline="")
            hole = s * 0.085
            self.create_oval(c - hole, c - hole, c + hole, c + hole, fill=fill, outline="")


# ===================================================================================== popups / menus
def _popup(root, theme: Theme, x: int, y: int):
    top = tk.Toplevel(root)
    top.overrideredirect(True)
    top.configure(bg=theme.surface)
    top.geometry(f"+{x}+{y}")
    try:
        top.attributes("-topmost", True)
    except tk.TclError:
        pass
    return top


class SettingsMenu:
    """The gear menu: appearance, palettes, on/off switches, Spotify setup and export folder."""

    def __init__(self, app, x: int, y: int):
        self.app = app
        t = app.theme
        k = app.k
        btn = lambda *a, **kw: app._btn(*a, **{"bg_role": "surface", **kw})
        self.top = _popup(app.root, t, x, y)
        body = ttk.Frame(self.top, style="Card.TFrame", padding=int(16 * k))
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=1)
        r = 0

        def label(text):
            nonlocal r
            ttk.Label(body, text=" ".join(text.upper()), style="CardNote.TLabel").grid(row=r, column=0, sticky="w", pady=(8 if r else 0, 4))
            r += 1

        label("Appearance")
        seg = ttk.Frame(body, style="Card.TFrame")
        seg.grid(row=r, column=0, sticky="ew")
        r += 1
        from .themes import MODES
        self.mode_btns = []
        for i, mode in enumerate(MODES):
            short = {"Match computer settings": "System"}.get(mode, mode)
            b = btn(seg, short, lambda m=mode: self._mode(m), kind="primary" if app.mode_var.get() == mode else "outline",
                         padx=12, pady=5)
            b.grid(row=0, column=i, padx=(0, 6))
            self.mode_btns.append((mode, b))
        label("Palette")
        pal = ttk.Frame(body, style="Card.TFrame")
        pal.grid(row=r, column=0, sticky="ew")
        r += 1
        for i, name in enumerate(app.palette_values()):
            on = name == app.palette_var.get()
            b = btn(pal, ("✓  " if on else "") + name, lambda n=name: self._palette(n),
                         kind="primary" if on else "ghost", padx=10, pady=3)
            b.grid(row=i // 2, column=i % 2, sticky="w", padx=(0, 4), pady=1)
        row2 = ttk.Frame(body, style="Card.TFrame")
        row2.grid(row=r, column=0, sticky="w", pady=(6, 0))
        r += 1
        btn(row2, "+ New palette", lambda: (self.close(), app.new_palette()), padx=12, pady=4).grid(row=0, column=0, padx=(0, 6))
        if app.palette_var.get() in app.prefs.custom_palettes():
            btn(row2, "Edit", lambda: (self.close(), app.edit_palette()), padx=12, pady=4).grid(row=0, column=1, padx=(0, 6))
            btn(row2, "Delete", lambda: (self.close(), app.delete_palette()), padx=12, pady=4).grid(row=0, column=2)
        label("Options")
        self.switches = {}
        for key, text, hint in (("export_sound", "Sound when export finishes", "A short chime"),
                                ("auto_search", "Auto-search YouTube", "Right after Fetch track"),
                                ("auto_copy", "Copy caption after export", ""),
                                ("animations", "Animations", "")):
            row = ttk.Frame(body, style="Card.TFrame")
            row.grid(row=r, column=0, sticky="ew", pady=3)
            row.columnconfigure(0, weight=1)
            r += 1
            ttk.Label(row, text=text, style="Card.TLabel").grid(row=0, column=0, sticky="w")
            if hint:
                ttk.Label(row, text=hint, style="CardSmall.TLabel").grid(row=1, column=0, sticky="w")
            sw = ToggleSwitch(row, t, app.prefs.get(key) is not False, lambda v, kk=key: app.set_option(kk, v), scale=k)
            sw.grid(row=0, column=1, rowspan=2, padx=(16, 0))
            self.switches[key] = sw
        foot = ttk.Frame(body, style="Card.TFrame")
        foot.grid(row=r, column=0, sticky="ew", pady=(12, 0))
        r += 1
        btn(foot, "Spotify setup", lambda: (self.close(), app.open_spotify_setup()), padx=12, pady=5).grid(row=0, column=0, padx=(0, 6))
        btn(foot, "Export folder", lambda: (self.close(), app.open_output_folder()), padx=12, pady=5).grid(row=0, column=1)
        label("Updates")
        upd = ttk.Frame(body, style="Card.TFrame")
        upd.grid(row=r, column=0, sticky="ew")
        upd.columnconfigure(0, weight=1)
        r += 1
        ttk.Label(upd, text=app.version_label(), style="CardSmall.TLabel").grid(row=0, column=0, sticky="w")
        self.update_btn = btn(upd, "Check for updates", lambda: (self.close(), app.check_for_updates()),
                              kind="primary", padx=14, pady=5)
        self.update_btn.grid(row=0, column=1, sticky="e", padx=(12, 0))
        self.top.bind("<Escape>", lambda e: self.close())
        try:
            self.top.focus_force()
            app.root.bind_all("<Button-1>", self._click_anywhere, add="+")
        except (tk.TclError, AttributeError):
            pass

    def _click_anywhere(self, e):
        """Close when the user clicks outside the menu (the gear button toggles it itself)."""
        w = getattr(e, "widget", None)
        try:
            if w is self.app.gear or (hasattr(w, "winfo_toplevel") and w.winfo_toplevel() is self.top):
                return
        except (tk.TclError, KeyError, AttributeError):
            pass
        self.close()

    def _mode(self, mode):
        self.app.mode_var.set(mode)
        self.app.on_mode()
        for m, b in self.mode_btns:
            b.kind = "primary" if m == mode else "outline"
            b._draw()

    def _palette(self, name):
        self.app.palette_var.set(name)
        self.app.on_palette()
        self.close()

    def close(self):
        if getattr(self, "closed", False):
            return
        self.closed = True
        try:
            self.app.root.unbind_all("<Button-1>")
        except (tk.TclError, AttributeError):
            pass
        try:
            self.top.destroy()
        except tk.TclError:
            pass
        self.app.settings_menu = None


class SetupDialog:
    """Spotify setup: which keys were found, the playlist sign-in address, and shortcuts."""

    def __init__(self, app, status: Dict[str, bool], redirect: str, signed_in: bool, env_path: str):
        self.app = app
        t, k = app.theme, app.k
        btn = lambda *a, **kw: app._btn(*a, **{"bg_role": "surface", **kw})
        self.top = tk.Toplevel(app.root)
        self.top.title("Spotify setup")
        self.top.configure(bg=t.surface)
        self.top.transient(app.root)
        body = ttk.Frame(self.top, style="Card.TFrame", padding=int(24 * k))
        body.pack(fill="both", expand=True)
        body.columnconfigure(0, weight=1)
        ttk.Label(body, text="SPOTIFY SETUP", style="DialogTitle.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(body, text="BLUMOTEL reads your keys from the .env file in its folder:", style="CardMuted.TLabel").grid(row=1, column=0, sticky="w", pady=(4, 0))
        ttk.Label(body, text=env_path, style="CardSmall.TLabel").grid(row=2, column=0, sticky="w")
        box = ttk.Frame(body, style="Well.TFrame", padding=int(12 * k))
        box.grid(row=3, column=0, sticky="ew", pady=(14, 0))
        box.columnconfigure(0, weight=1)
        rows = (("SPOTIFY_CLIENT_ID", "Spotify Client ID", False), ("SPOTIFY_CLIENT_SECRET", "Spotify Client Secret", False),
                ("YOUTUBE_API_KEY", "YouTube API key (optional)", True))
        for i, (key, text, optional) in enumerate(rows):
            ttk.Label(box, text=text, style="Well.TLabel").grid(row=i, column=0, sticky="w", pady=4)
            found = status.get(key)
            ttk.Label(box, text="Found ✓" if found else ("Not set" if optional else "Missing"),
                      style="WellOk.TLabel" if found else ("WellMuted.TLabel" if optional else "WellError.TLabel")).grid(row=i, column=1, sticky="e")
        ready = status.get("SPOTIFY_CLIENT_ID") and status.get("SPOTIFY_CLIENT_SECRET")
        ttk.Label(body, text="● Song links are ready to use." if ready else
                  "Create an app at developer.spotify.com/dashboard, copy its Client ID and Client Secret into .env, save, then click Fetch track.",
                  style="CardOk.TLabel" if ready else "CardMuted.TLabel", wraplength=int(520 * k)).grid(row=4, column=0, sticky="w", pady=(10, 0))
        ttk.Label(body, text="FOR PLAYLIST LINKS", style="CardNote.TLabel").grid(row=5, column=0, sticky="w", pady=(18, 4))
        ttk.Label(body, text="In your Spotify app's settings, add this Redirect URI and save. You sign in once in your browser.",
                  style="Card.TLabel", wraplength=int(520 * k)).grid(row=6, column=0, sticky="w")
        code = ttk.Frame(body, style="Well.TFrame", padding=(int(12 * k), int(6 * k)))
        code.grid(row=7, column=0, sticky="ew", pady=(8, 0))
        code.columnconfigure(0, weight=1)
        ttk.Label(code, text=redirect, style="Well.TLabel").grid(row=0, column=0, sticky="w")
        btn(code, "Copy", lambda: self._copy(redirect), padx=12, pady=3, bg_role="bg").grid(row=0, column=1)
        ttk.Label(body, text=("Signed in to Spotify ✓" if signed_in else "Not signed in yet") +
                  " · Spotify only shares songs from playlists you own or collaborate on.",
                  style="CardSmall.TLabel").grid(row=8, column=0, sticky="w", pady=(10, 0))
        btns = ttk.Frame(body, style="Card.TFrame")
        btns.grid(row=9, column=0, sticky="e", pady=(20, 0))
        btn(btns, "Open BLUMOTEL folder", lambda: app.open_folder(app_folder()), padx=14).grid(row=0, column=0, padx=(0, 8))
        btn(btns, "Spotify dashboard", lambda: _open_url("https://developer.spotify.com/dashboard"), padx=14).grid(row=0, column=1, padx=(0, 8))
        btn(btns, "Done", self.close, kind="primary", padx=18).grid(row=0, column=2)
        self.top.bind("<Escape>", lambda e: self.close())

    def _copy(self, text):
        self.app.root.clipboard_clear()
        self.app.root.clipboard_append(text)
        self.app.set_status("Redirect URI copied.")

    def close(self):
        try:
            self.top.destroy()
        except tk.TclError:
            pass


def app_folder():
    from .config import app_dir
    return app_dir()


def _open_url(url):
    import webbrowser
    webbrowser.open(url)
