"""Small custom Tk widgets that repaint from a Theme: RoundedPanel and RoundButton.

Both are tk.Canvas based so corners can be rounded and every colour is under our control
(no default light-grey fills). They expose ``apply_theme(theme)``.
"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from tkinter import font as tkfont

from . import fonts
try:
    from . import icons
    from .icons import TEXT_ICONS
except Exception:  # pragma: no cover
    icons, TEXT_ICONS = None, {}
from .themes import INK, Theme, contrast_ratio, ensure_contrast, mix, rainbow_fill, rainbow_text_color


def round_rect_points(x1, y1, x2, y2, r):
    r = max(0, min(r, (x2 - x1) / 2, (y2 - y1) / 2))
    return [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
            x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]


class RoundedPanel(tk.Canvas):
    """A soft, rounded "bubble" card with a gentle drop shadow. Put children inside ``panel.body``
    (a ttk.Frame, style Card.TFrame)."""

    SHADOW_X = 6          # room left/right for the shadow
    SHADOW_TOP = 2
    SHADOW_BOTTOM = 10
    SHADOW_LAYERS = 6

    def __init__(self, master, theme: Theme, radius: int = 26, pad: int = 14, shadow: bool = True,
                 fill_role: str = "surface", under_role: str = "bg"):
        super().__init__(master, highlightthickness=0, bd=0, width=10, height=10)
        self.fill_role, self.under_role = fill_role, under_role
        self.radius, self.pad, self._theme = radius, pad, theme
        self.shadow = shadow
        self.mx = self.SHADOW_X if shadow else 0
        self.mt = self.SHADOW_TOP if shadow else 0
        self.mb = self.SHADOW_BOTTOM if shadow else 0
        self.body = ttk.Frame(self, style="Card.TFrame")
        self._win = self.create_window(self.mx + pad, self.mt + pad, window=self.body, anchor="nw")
        self._shape = None
        self.bind("<Configure>", self._on_canvas)
        self.bind("<Map>", lambda e: self.sync_request())
        self.body.bind("<Configure>", self._on_body)
        self.body.bind("<Map>", self._on_body)
        self.apply_theme(theme)
        for ms in (0, 40, 150):
            self.after(ms, self.sync_request)
        self.after(300, self._poll)

    @property
    def extra_w(self) -> int:
        """Pixels the shadow adds around the content horizontally."""
        return 2 * self.mx

    @property
    def extra_h(self) -> int:
        return self.mt + self.mb

    def set_pad(self, pad: int) -> None:
        self.pad = pad
        self.coords(self._win, self.mx + pad, self.mt + pad)
        self.sync_request()
        self._on_canvas(None)

    def shadow_colors(self):
        """Colours of the shadow rings, outermost (faintest) first."""
        t = self._theme
        if not self.shadow:
            return []
        ink = "#000000" if t.dark else mix(t.accent, "#000000", 0.6)
        strength = 0.34 if t.dark else 0.075
        n = self.SHADOW_LAYERS
        return [mix(t.bg, ink, strength * ((i + 1) / n) ** 1.6) for i in range(n)]

    def _on_canvas(self, _e):
        w, h = self.winfo_width(), self.winfo_height()
        if w < 4 or h < 4:
            return
        self.delete("shape")
        x1, y1, x2, y2 = self.mx, self.mt, w - self.mx, h - self.mb
        # soft shadow: stacked rounded rects, larger + fainter outside, smaller + darker inside, nudged down
        cols = self.shadow_colors()
        n = len(cols)
        for i, col in enumerate(cols):
            grow = (n - i) * 0.9
            dy = 2 + (n - i) * 0.55
            self.create_polygon(
                round_rect_points(x1 - grow + 1, y1 - grow + dy + 1, x2 + grow - 1, y2 + grow + dy - 1, self.radius + grow),
                smooth=True, fill=col, outline="", width=0, tags=("shape",))
        self._shape = self.create_polygon(
            round_rect_points(x1, y1, x2, y2, self.radius), smooth=True,
            fill=getattr(self._theme, self.fill_role), outline="", width=0, tags=("shape",))     # no outline
        self.tag_lower("shape")
        # Never squeeze the body below what its content needs (that is what collapsed the card).
        self.itemconfigure(self._win, width=max(1, w - 2 * self.pad - self.extra_w, self.body.winfo_reqwidth()),
                           height=max(1, h - 2 * self.pad - self.extra_h, self.body.winfo_reqheight()))

    def _on_body(self, _e=None):
        self.sync_request()

    def sync_request(self) -> None:
        """Tell the geometry manager how big this card needs to be (content + padding + shadow).

        The body is stretched to the canvas size, so Tk may never send it a <Configure> when its
        content changes; hence this is also polled (see _poll).
        """
        want_w = self.body.winfo_reqwidth() + 2 * self.pad + self.extra_w
        want_h = self.body.winfo_reqheight() + 2 * self.pad + self.extra_h
        if int(self.cget("width")) != want_w or int(self.cget("height")) != want_h:
            self.configure(width=want_w, height=want_h)

    def _poll(self):
        try:
            self.sync_request()
            self.after(400, self._poll)
        except tk.TclError:
            pass

    def apply_theme(self, theme: Theme) -> None:
        self._theme = theme
        self.configure(bg=getattr(theme, self.under_role))
        self._on_canvas(None)


def contrast_ok(fg: str, bg: str, need: float = 3.0) -> bool:
    from .themes import contrast_ratio
    return contrast_ratio(fg, bg) >= need


ARROWS = {"\u25C0": 1, "\u25B6": -1}       # left / right arrow labels -> drawn chevrons


class RoundButton(tk.Canvas):
    """Flat pill button (redesign): solid black/white pill, soft grey pill, or red "stop" pill.

    kind: 'primary'/'solid' (text-coloured fill), 'outline'/'soft' (soft field pill), 'ghost' (no fill until hovered),
    'danger' (red, used while a preview is playing). ``bg_role`` forces the colour it sits on ("bg"/"surface").
    """

    LIP = 0               # flat: no 3-D lip any more
    DANGER = "#D93A43"

    def __init__(self, master, theme: Theme, text: str, command=None, kind: str = "outline",
                 padx: int = 16, pady: int = 7, bold: bool = False, min_width: int = 0, bg_role: str = ""):
        self.bg_role = bg_role
        family, size = fonts.button_font(text)
        self._font = tkfont.Font(family=family, size=size, weight="normal")
        self.text, self.command, self.kind = text, command, kind
        self.padx, self.pady, self._min_w = padx, pady, min_width
        self._theme = theme
        self._hover = self._down = self._focus = False
        self._enabled = True
        self._t = 0.0                 # hover blend 0..1 (animated)
        self._anim = None
        self.animate = True
        self.phase = 0.0              # rainbow phase, driven by the app while the Rainbow palette is active
        padx += 4                                   # a little extra air for the rounder pill ends
        self.padx = padx
        w = max(min_width, self._font.measure(text) + 2 * padx)
        h = self._font.metrics("linespace") + 2 * pady + self.LIP
        super().__init__(master, width=w, height=h, highlightthickness=0, bd=0, takefocus=1)
        self.bind("<Configure>", lambda e: self._draw())
        self.bind("<Enter>", lambda e: self._set(hover=True))
        self.bind("<Leave>", lambda e: self._set(hover=False, down=False))
        self.bind("<ButtonPress-1>", lambda e: self._set(down=True))
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<FocusIn>", lambda e: self._set(focus=True))
        self.bind("<FocusOut>", lambda e: self._set(focus=False))
        self.bind("<Return>", lambda e: self._invoke())
        self.bind("<space>", lambda e: self._invoke())
        self.apply_theme(theme)

    # ---------------------------------------------------------------- behaviour
    def _set(self, hover=None, down=None, focus=None):
        if hover is not None:
            self._hover = hover
            self._start_tween()
        if down is not None: self._down = down
        if focus is not None: self._focus = focus
        self._draw()

    def _start_tween(self):
        if not self.animate:
            self._t = 1.0 if self._hover else 0.0
            return
        if self._anim is None:
            self._anim = self.after(16, self._tween_step)

    def _tween_step(self):
        self._anim = None
        goal = 1.0 if self._hover else 0.0
        if abs(self._t - goal) < 0.01:
            self._t = goal
        else:
            self._t += (goal - self._t) * 0.45 + (0.04 if goal > self._t else -0.04)
            self._t = max(0.0, min(1.0, self._t))
            self._anim = self.after(16, self._tween_step)
        self._draw()

    def set_phase(self, phase: float) -> None:
        self.phase = phase
        self._draw()

    def _release(self, e):
        was_down = self._down
        self._set(down=False)
        if was_down and 0 <= e.x <= self.winfo_width() and 0 <= e.y <= self.winfo_height():
            self._invoke()

    def _invoke(self):
        if self._enabled and self.command:
            self.command()

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = bool(enabled)
        self.configure(cursor="" if enabled else "arrow")
        self._draw()

    def set_text(self, text: str) -> None:
        self.text = text
        w = max(self._min_w, self._font.measure(text) + 2 * self.padx)
        self.configure(width=w)
        self._draw()

    def set_kind(self, kind: str) -> None:
        if kind != self.kind:
            self.kind = kind
            self._draw()

    @property
    def enabled(self) -> bool:
        return self._enabled

    # ------------------------------------------------------------------ painting
    def _state_colors(self, hover: bool, down: bool):
        """(fill, text, outline) for one fixed state."""
        t = self._theme
        if not self._enabled:
            return t.disabled_bg, t.disabled_fg, t.disabled_fg
        if t.rainbow and self.kind != "ghost":
            fill = rainbow_fill(self.phase)
            if self.kind != "primary":
                fill = mix(fill, "#FFFFFF" if not t.dark else fill, 0.35 if not t.dark else 0.0)   # outline buttons a touch softer
            if down:
                fill = mix(fill, "#000000", 0.12)
            return fill, INK, (t.text if hover else t.outline)
        if self.kind == "danger":
            fill = mix(self.DANGER, "#000000", 0.12) if (hover or down) else self.DANGER
            return fill, "#FFFFFF", fill
        if self.kind in ("primary", "solid"):
            fill = t.text
            if hover or down:
                fill = mix(t.text, t.accent, 0.22 if not down else 0.32)
                if contrast_ratio(t.surface, fill) < 4.5:
                    fill = t.text
            return fill, t.surface, fill
        if self.kind == "ghost":
            return (t.hover if (hover or down) else self._parent_bg()), t.text, self._parent_bg()
        under = self._parent_bg()
        rest = t.bg if under == t.surface else t.surface         # a soft field-coloured pill on whatever it sits on
        if (hover or down):
            hov = mix(rest, t.text, 0.08 if not down else 0.13)
            return (hov if contrast_ratio(t.text, hov) >= 4.5 else t.hover), t.text, t.outline
        return rest, t.text, t.outline

    def lip_color(self, fill: str) -> str:
        """The darker 'under side' of the pill that gives it a soft 3-D, bubbly feel."""
        t = self._theme
        if self.kind == "ghost" and self._t <= 0.0 and not self._down:
            return self._parent_bg()
        return mix(fill, "#000000", 0.42 if t.dark else 0.16)

    def colors(self):
        """(fill, text, outline) right now, including the hover tween - exposed so tests can check contrast."""
        base = self._state_colors(False, self._down)
        hov = self._state_colors(True, self._down)
        if not self._enabled:
            return base
        if self._down or self._t >= 1.0:
            return hov if (self._hover or self._down) else base
        if self._t <= 0.0:
            return base
        # mid-tween: blend the fill/outline, switch the text colour at the halfway point (always one of the two readable pairs)
        text = hov[1] if self._t >= 0.5 else base[1]
        fill = mix(base[0], hov[0], self._t)
        if self._theme.rainbow is False and contrast_ok(text, fill) is False:
            text = hov[1] if contrast_ok(hov[1], fill) else base[1]
        return fill, text, mix(base[2], hov[2], self._t)

    def apply_theme(self, theme: Theme) -> None:
        self._theme = theme
        self._draw()

    def _draw(self):
        self.delete("all")
        w, h = max(self.winfo_width(), int(self.cget("width"))), max(self.winfo_height(), int(self.cget("height")))
        fill, text, outline = self.colors()
        t = self._theme
        lip = self.LIP
        ph = h - lip                                      # pill height
        if lip:                                                  # (legacy 3-D look, unused while LIP == 0)
            top = lip - 0.5 if (self._down and self._enabled) else 1.0 - (self._t if self._enabled else 0.0)
        else:
            top = 0.5                                            # flat pill: colour changes only
        # The canvas background matches whatever it sits on (card surface or window bg).
        pbg = self._parent_bg()
        if getattr(self, "_bg_now", None) != pbg:
            self._bg_now = pbg
            self.configure(bg=pbg)
        if lip and not (self._down and self._enabled):
            self.create_polygon(round_rect_points(1, lip, w - 1, h - 1, (ph - 2) / 2), smooth=True,
                                fill=self.lip_color(fill), outline="", width=0)                  # soft lip, no outline
        self.create_polygon(round_rect_points(1, top, w - 1, top + ph - 1, (ph - 2) / 2), smooth=True,
                            fill=fill, outline="", width=0)                                         # no outline
        if self._focus:
            self.create_polygon(round_rect_points(3, top + 2, w - 3, top + ph - 3, (ph - 6) / 2), smooth=True,
                                fill="", outline=t.text, width=1.5)
        name = TEXT_ICONS.get(self.text) if icons else None
        img = icons.tk_icon(name, int(ph * 0.62), text) if name else None
        if img is not None:                          # crisp anti-aliased symbol (arrows, star, heart, note...)
            self.create_image(int(round(w / 2)), int(round(top + ph / 2)), image=img, anchor="center")
        elif self.text in ARROWS:                    # draw arrow shapes: the bundled fonts have no arrow glyphs
            cx, cy, a = w / 2, top + ph / 2, ph * 0.16
            d = ARROWS[self.text]
            self.create_line(cx + d * a * 0.6, cy - a, cx - d * a * 0.6, cy, cx + d * a * 0.6, cy + a,
                             fill=text, width=2.4, capstyle="round", joinstyle="round")
        else:
            self.create_text(w / 2, top + ph / 2, text=self.text, fill=text, font=self._font)

    def _parent_bg(self) -> str:
        if self.bg_role:
            return getattr(self._theme, self.bg_role)
        return self._theme.surface if self._on_card() else self._theme.bg

    def _on_card(self) -> bool:
        w = self.master
        while w is not None:
            if isinstance(w, RoundedPanel):
                return True
            w = getattr(w, "master", None)
        return False


class WaveText(tk.Canvas):
    """Heading text drawn letter by letter so it can ripple in rainbow colours (static text colour otherwise)."""

    SPACING = 0.055       # hue step between neighbouring letters
    BOB = 2.5             # pixels each letter rises/falls while waving

    def __init__(self, master, theme: Theme, text: str, size: int = 22):
        self._font = tkfont.Font(family=fonts.HEAD, size=size, weight="normal")
        self.text = text
        self._theme = theme
        self._xs = [self._font.measure(text[:i]) for i in range(len(text))]
        w = self._font.measure(text) + 6
        self._h = self._font.metrics("linespace") + 2 * round(self.BOB) + 2
        super().__init__(master, width=w, height=self._h, highlightthickness=0, bd=0)
        self._items = [self.create_text(3 + x, self._h / 2, text=ch, anchor="w", font=self._font, fill=theme.text)
                       for x, ch in zip(self._xs, text)]
        self.apply_theme(theme)

    def apply_theme(self, theme: Theme) -> None:
        self._theme = theme
        self.configure(bg=theme.bg)
        if not theme.rainbow:
            self.reset()

    def reset(self) -> None:
        for i, item in enumerate(self._items):
            self.itemconfigure(item, fill=self._theme.text)
            self.coords(item, 3 + self._xs[i], self._h / 2)

    def set_wave(self, phase: float) -> None:
        import math
        t = self._theme
        for i, item in enumerate(self._items):
            self.itemconfigure(item, fill=rainbow_text_color(phase - i * self.SPACING, t.dark, t.bg))
            dy = self.BOB * math.sin(2 * math.pi * (phase * 5 - i * 0.16))
            self.coords(item, 3 + self._xs[i], self._h / 2 + dy)


class CardBadge(tk.Canvas):
    """Card heading: a round numbered bubble followed by the section name, e.g. (1) SPOTIFY TRACK.

    ``title`` may be given as "01  SPOTIFY TRACK" (the number is split off automatically).
    """

    def __init__(self, master, theme: Theme, title: str):
        num, _, name = title.strip().partition("  ")
        if not name:
            num, name = "", title
        self.number = num.lstrip("0") or num
        self.title = name.strip()
        self._theme = theme
        self.phase = 0.0
        self._font = tkfont.Font(family=fonts.HEAD, size=10, weight="normal")
        self._num_font = tkfont.Font(family=fonts.HEAD, size=10, weight="normal")
        self.d = self._num_font.metrics("linespace") + 10                 # bubble diameter
        gap = 10 if self.number else 0
        w = (self.d + gap if self.number else 0) + self._font.measure(self.title) + 4
        super().__init__(master, width=w, height=self.d + 2, highlightthickness=0, bd=0)
        self._gap = gap
        self.apply_theme(theme)

    def colors(self):
        """(bubble fill, number colour, title colour) - exposed so tests can check contrast."""
        t = self._theme
        if t.rainbow:
            fill = rainbow_fill(self.phase)
            return fill, INK, t.muted
        return t.accent, t.accent_fg, t.muted

    def set_phase(self, phase: float) -> None:
        self.phase = phase
        self._draw()

    def apply_theme(self, theme: Theme) -> None:
        self._theme = theme
        self._draw()

    def _draw(self):
        self.delete("all")
        t = self._theme
        self.configure(bg=t.surface)
        fill, num_fg, title_fg = self.colors()
        d, x = self.d, 1
        cy = 1 + d / 2
        if self.number:
            self.create_oval(x, 1, x + d, 1 + d, fill=fill, outline="", width=0)
            self.create_text(x + d / 2, cy, text=self.number, fill=num_fg, font=self._num_font)
            x += d + self._gap
        self.create_text(x, cy, text=self.title, fill=title_fg, font=self._font, anchor="w")


# ------------------------------------------------------------------------------- responsive card grid
class ReflowRow(ttk.Frame):
    """A row of controls that WRAPS onto extra lines when its card gets narrow (a small flow grid).

    ``add(widget, stretch=True)`` makes that control share the spare width on its line (text boxes, the big
    buttons). The row only asks its parent for the width of its widest control, so it never forces a card wider:
    with less room, controls move to the next line instead of being cut off.
    """

    def __init__(self, master, style: str = "Card.TFrame", gap: int = 8, vgap: int = 6):
        super().__init__(master, style=style)
        self.gap, self.vgap = gap, vgap
        self.items = []                     # [widget, stretch, min_width, newline]
        self.lines = []                     # last layout: list of lists of widgets (for tests / debugging)
        self._job = None
        self._last = None
        self.grid_propagate(False)
        self.pack_propagate(False)
        self.bind("<Configure>", lambda e: self.schedule())

    def add(self, widget, stretch: bool = False, min_width: int = 0, newline: bool = False):
        self.items.append([widget, stretch, min_width, newline])
        widget.bind("<Configure>", lambda e: self.schedule(), add="+")      # a control changed size (new text...)
        self.layout()
        return widget

    def schedule(self):
        if self._job is None:
            try:
                self._job = self.after_idle(self._run)
            except (tk.TclError, AttributeError):
                self._job = None

    def _run(self):
        self._job = None
        self.layout()

    def _req(self, item):
        w, stretch, min_w, _ = item
        return max(min_w, int(w.winfo_reqwidth())), int(w.winfo_reqheight())

    def plan(self, width: int):
        """Split the controls into lines that fit ``width`` (pure; used by layout and tests)."""
        lines, cur, cur_w = [], [], 0
        for item in self.items:
            iw, _ = self._req(item)
            need = iw if not cur else cur_w + self.gap + iw
            if cur and (need > width or item[3]):
                lines.append(cur)
                cur, cur_w = [item], iw
            else:
                cur.append(item)
                cur_w = need
        if cur:
            lines.append(cur)
        return lines

    def layout(self):
        try:
            width = int(self.winfo_width())
        except tk.TclError:
            return
        min_w = max([self._req(i)[0] for i in self.items] or [1])
        if width <= 1:
            width = sum(self._req(i)[0] for i in self.items) + self.gap * max(0, len(self.items) - 1)
        lines = self.plan(width)
        y = 0
        placed = []
        for line in lines:
            sizes = [self._req(i) for i in line]
            h = max(sz[1] for sz in sizes)
            used = sum(sz[0] for sz in sizes) + self.gap * (len(line) - 1)
            stretchy = [i for i in line if i[1]]
            extra = max(0, width - used)
            share = extra // len(stretchy) if stretchy else 0
            x = 0
            for item, (iw, ih) in zip(line, sizes):
                w = item[0]
                if item[1]:
                    iw += share
                    w.place(x=x, y=y + (h - ih) // 2, width=iw)
                else:
                    w.place(x=x, y=y + (h - ih) // 2)
                placed.append((w, x, y))
                x += iw + self.gap
            y += h + self.vgap
        height = max(1, y - self.vgap)
        self.lines = [[i[0] for i in line] for line in lines]
        if self._last != (min_w, height):
            self._last = (min_w, height)
            self.configure(width=min_w, height=height)


class WrapLabel(ttk.Label):
    """Label whose text wraps to whatever width the card gives it (instead of a fixed wraplength).

    It requests only ``min_chars`` characters of width, so long sentences never force a card to be wider.
    Give it ``sticky="ew"`` in a grid (or ``stretch=True`` in a ReflowRow).
    """

    def __init__(self, master, min_chars: int = 16, **kw):
        kw.setdefault("justify", "left")
        kw.setdefault("wraplength", 200)
        kw.setdefault("anchor", "w")
        super().__init__(master, width=min_chars, **kw)
        self._wrap = kw["wraplength"]
        self.bind("<Configure>", self._on_size, add="+")

    def _on_size(self, e):
        new = max(60, int(e.width) - 4)
        if abs(new - self._wrap) > 3:
            self._wrap = new
            self.configure(wraplength=new)


class Well(tk.Canvas):
    """Rounded, slightly inset box that lists sit in (the list itself stays square inside the padding)."""

    def __init__(self, master, theme: Theme, radius: int = 16, pad: int = 6):
        super().__init__(master, highlightthickness=0, bd=0, width=10, height=10)
        self.radius, self.pad, self._theme = radius, pad, theme
        self.body = ttk.Frame(self, style="Well.TFrame")
        self._win = self.create_window(pad, pad, window=self.body, anchor="nw")
        self.bind("<Configure>", self._on_canvas)
        self.apply_theme(theme)

    def _on_canvas(self, _e=None):
        w, h = self.winfo_width(), self.winfo_height()
        if w < 4 or h < 4:
            return
        self.delete("shape")
        self.create_polygon(round_rect_points(0, 0, w, h, self.radius), smooth=True, fill=self._theme.bg,
                            outline="", width=0, tags=("shape",))
        self.tag_lower("shape")
        self.itemconfigure(self._win, width=max(1, w - 2 * self.pad), height=max(1, h - 2 * self.pad))

    def apply_theme(self, theme: Theme) -> None:
        self._theme = theme
        self.configure(bg=theme.surface)
        self._on_canvas()


class ScrollArea(ttk.Frame):
    """Holds the cards. Normally it is exactly as tall as its content; if the window (or screen) is too short,
    it scrolls vertically instead of letting the bottom of the cards (e.g. Preview/Export buttons) fall off.

    The scrollbar only appears when needed. The mouse wheel scrolls it anywhere over the cards, except over
    lists and drop-downs, which keep scrolling themselves.
    """

    def __init__(self, master, theme: Theme):
        super().__init__(master)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.canvas = tk.Canvas(self, highlightthickness=0, bd=0, width=10, height=10, bg=theme.bg)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.sbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.sbar.grid(row=0, column=1, sticky="ns", padx=(6, 0))
        self.sbar.grid_remove()
        self.canvas.configure(yscrollcommand=self.sbar.set)
        self.body = ttk.Frame(self.canvas)
        self._win = self.canvas.create_window(0, 0, window=self.body, anchor="nw")
        self.scrollable = False
        self._req = None
        self.body.bind("<Configure>", self._update, add="+")
        self.canvas.bind("<Configure>", self._update, add="+")
        try:
            self.bind_all("<MouseWheel>", self._on_wheel, add="+")
            self.bind_all("<Button-4>", lambda e: self._on_wheel(e, -1), add="+")
            self.bind_all("<Button-5>", lambda e: self._on_wheel(e, 1), add="+")
        except (tk.TclError, AttributeError):
            pass

    def _update(self, _e=None):
        bw, bh = int(self.body.winfo_reqwidth()), int(self.body.winfo_reqheight())
        if self._req != (bw, bh):                       # ask for the natural size, so normally no scrolling at all
            self._req = (bw, bh)
            self.canvas.configure(width=bw, height=bh)
        cw, ch = int(self.canvas.winfo_width()), int(self.canvas.winfo_height())
        if cw <= 1 or ch <= 1:
            return
        need_scroll = bh > ch + 1
        self.canvas.itemconfigure(self._win, width=cw, height=max(ch, bh))
        self.canvas.configure(scrollregion=(0, 0, cw, max(ch, bh)))
        if need_scroll != self.scrollable:
            self.scrollable = need_scroll
            if need_scroll:
                self.sbar.grid()
            else:
                self.sbar.grid_remove()
                self.canvas.yview_moveto(0)

    def _inside(self, widget) -> bool:
        """True if ``widget`` is one of the cards' descendants (walks up the parent chain)."""
        w, hops = widget, 0
        while w is not None and hops < 60:
            if w is self:
                return True
            w, hops = getattr(w, "master", None), hops + 1
        return False

    def _on_wheel(self, event, steps: int = 0):
        if not self.scrollable or not self._inside(getattr(event, "widget", None)):
            return None
        try:
            if event.widget.winfo_class() in ("Treeview", "Listbox", "TCombobox", "Text"):
                return None                             # those scroll their own content
        except Exception:
            pass
        if not steps:
            d = int(getattr(event, "delta", 0) or 0)
            steps = -int(d / 120) if abs(d) >= 120 else (-1 if d > 0 else 1)   # Windows: 120/notch; Mac: small deltas
        self.canvas.yview_scroll(steps, "units")
        return "break"

    def apply_theme(self, theme: Theme) -> None:
        self.canvas.configure(bg=theme.bg)
