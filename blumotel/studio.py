"""Tk widgets for the Studio interface.

Plain ``tkinter`` only (no ttk), so every colour is under our control. Every widget has ``apply_theme(theme)``;
the app walks the window and calls it whenever the colours change (new cover, Night/Day).

Shapes are anti-aliased pictures (see icons.py) because Tk's canvas draws jagged circles on Windows.
Buttons animate: a soft colour ease on hover, and a slight press-in (they shrink a touch and darken) on click.
"""
from __future__ import annotations

import math
import sys
import time
import tkinter as tk
import tkinter.font as tkfont
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from . import fonts
from .themes import Theme, best_text_on, contrast_ratio, ensure_contrast, mix

try:
    from PIL import Image, ImageTk
    from . import icons, studio_art as art
except Exception:  # pragma: no cover
    Image = ImageTk = icons = art = None

RED = "#E5484D"
FRAME_MS = 16


# ============================================================================================ helpers
def F(role: str, size: int) -> tuple:
    """Font tuple for a role: display, serif (italic), body, soft (semibold), mono, mono_b."""
    if role == "display":
        return (fonts.DISPLAY, size)
    if role == "serif":
        return (fonts.SERIF, size, "italic")
    if role == "soft":
        return (fonts.SOFT, size)
    if role == "mono":
        # The typewriter face is hairline-thin on screen at small sizes: small labels use its bold weight,
        # one size up, so they stay readable.
        return (fonts.MONO, size + 1, "bold") if size <= 9 else (fonts.MONO, size)
    if role == "mono_b":
        return (fonts.MONO, max(size, 8), "bold")
    return (fonts.BODY, max(size, 9))                     # nothing smaller than 9 pt for body text


def spaced(text: str) -> str:
    """Letter-spaced small caps labels ('N O W  C L I P P I N G' look) for the mono font."""
    return " ".join(text.upper())


def hair(t: Theme) -> str:
    return mix(t.text, t.bg, 0.86)


def dim(t: Theme) -> str:
    """Quiet text (labels, years, view counts): softer than the main text but still easy to read."""
    return ensure_contrast(mix(t.text, t.bg, 0.5), t.bg, 3.8)


def ease(x: float) -> float:
    return 1 - (1 - x) ** 3


def photo(img):
    """ImageTk.PhotoImage, or None without a display (tests)."""
    if img is None or ImageTk is None:
        return None
    try:
        return ImageTk.PhotoImage(img)
    except Exception:
        return None


def put_image(cv: tk.Canvas, x, y, ph, anchor="nw", tags=()):
    if ph is not None:
        return cv.create_image(int(round(x)), int(round(y)), image=ph, anchor=anchor, tags=tags)
    return None


def smooth_pill(cv: tk.Canvas, x1, y1, x2, y2, fill: str, radius=None, ring=None, ring_w=0, tags=()):
    w, h = int(round(x2 - x1)), int(round(y2 - y1))
    if w < 2 or h < 2:
        return
    ph = icons.tk_shape("pill", w, h, fill, radius, ring, ring_w) if icons else None
    if put_image(cv, x1, y1, ph, tags=tags) is None:
        cv.create_rectangle(x1, y1, x2, y2, fill=fill, outline=ring or "", tags=tags)


def smooth_circle(cv: tk.Canvas, x1, y1, d, fill: str, ring=None, ring_w=0, tags=()):
    d = int(round(d))
    ph = icons.tk_shape("circle", d, d, fill, None, ring, ring_w) if icons else None
    if put_image(cv, x1, y1, ph, tags=tags) is None:
        cv.create_oval(x1, y1, x1 + d, y1 + d, fill=fill, outline=ring or "", tags=tags)


def draw_icon(cv: tk.Canvas, name: str, cx, cy, size, color, tags=()):
    ph = icons.tk_icon(name, int(size), color) if icons else None
    if put_image(cv, cx, cy, ph, anchor="center", tags=tags) is None:
        cv.create_text(cx, cy, text={"play": "▶", "pause": "II", "check": "✓"}.get(name, "•"),
                       fill=color, tags=tags)


class Themed:
    """Mixin: remember the theme, repaint on apply_theme."""
    _theme: Theme

    def apply_theme(self, t: Theme) -> None:
        self._theme = t
        self.paint()

    def paint(self) -> None:  # pragma: no cover - overridden
        pass


# ======================================================================================= plain pieces
class Box(tk.Frame):
    """Frame painted with a theme colour role ('bg', 'surface', or 'hair')."""

    def __init__(self, master, theme: Theme, role: str = "bg", **kw):
        super().__init__(master, bd=0, highlightthickness=0, **kw)
        self.role = role
        self.apply_theme(theme)

    def apply_theme(self, t: Theme) -> None:
        self._theme = t
        self.configure(bg=hair(t) if self.role == "hair" else getattr(t, self.role))


class Text(tk.Label):
    """Label with a colour role ('text', 'muted', 'dim', 'accent', 'error', 'ok') and a font role."""

    def __init__(self, master, theme: Theme, text: str = "", *, color: str = "text", font=("body", 11),
                 bg: str = "bg", textvariable=None, wrap: int = 0, justify="left", anchor="w", **kw):
        super().__init__(master, text=text, textvariable=textvariable, bd=0, padx=0, pady=0, justify=justify,
                         anchor=anchor, wraplength=wrap, **kw)
        self.color, self.font_role, self.bg_role = color, font, bg
        self.apply_theme(theme)

    def set_color(self, color: str) -> None:
        self.color = color
        self.apply_theme(self._theme)

    def apply_theme(self, t: Theme) -> None:
        self._theme = t
        fg = {"dim": dim(t), "hair": hair(t)}.get(self.color) or getattr(t, self.color, t.text)
        self.configure(bg=getattr(t, self.bg_role), fg=fg, font=F(*self.font_role))


class Link(Text):
    """Underlined text that acts like a button (colour eases to the accent on hover)."""

    def __init__(self, master, theme: Theme, text: str, command: Callable, *, font=("body", 10), color="muted",
                 bg="bg", **kw):
        self._hover = False                      # set first: Text.__init__ already paints (apply_theme)
        super().__init__(master, theme, text, color=color, font=font, bg=bg, cursor="hand2", **kw)
        self.command = command
        self.bind("<Enter>", lambda e: self._set(True))
        self.bind("<Leave>", lambda e: self._set(False))
        self.bind("<Button-1>", lambda e: self.command() if self.command else None)

    def _set(self, on):
        self._hover = on
        self.apply_theme(self._theme)

    def apply_theme(self, t: Theme) -> None:
        super().apply_theme(t)
        fam = F(*self.font_role)
        self.configure(font=fam + (("underline",) if len(fam) == 2 else ()),
                       fg=t.accent if self._hover else self.cget("fg"))


# ============================================================================================ buttons
class Pill(tk.Canvas):
    """The Studio button.

    kind: 'acc' (accent fill), 'solid' (ink fill), 'line' (hairline outline), 'ghost' (text only),
    'danger' (red), 'round' (circle with an icon), 'chip' (small circle, solid when ``selected``).
    Hover eases the colour; pressing shrinks it a touch and darkens it, then it springs back.
    """

    def __init__(self, master, theme: Theme, text: str = "", command: Optional[Callable] = None, *,
                 kind: str = "line", icon: str = "", height: int = 44, padx: int = 20, min_width: int = 0,
                 bg: str = "bg", k: float = 1.0, font=("soft", 11), symbol: str = "", icon_right: bool = False):
        self.k = k
        self.icon_right = icon_right                          # e.g. 'step 0.1 s ⌄' (a caret after the text)
        self.text, self.command, self.kind, self.icon, self.symbol = text, command, kind, icon, symbol
        self.h = int(height * k)
        self.padx, self.min_width, self.bg_role, self.font_role = int(padx * k), int(min_width * k), bg, font
        self._enabled = True
        self.selected = False
        self.animate = True
        self._hov = self._prs = 0.0
        self._hov_t = self._prs_t = 0.0
        self._inside = False
        self._job = None
        self._theme = theme
        self._font = tkfont.Font(font=F(*font))
        super().__init__(master, height=self.h, width=self._want_w(), highlightthickness=0, bd=0,
                         cursor="hand2", takefocus=1)
        self.bind("<Enter>", self._enter)
        self.bind("<Leave>", self._leave)
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<Return>", lambda e: self.invoke())
        self.bind("<space>", lambda e: self.invoke())
        self.bind("<FocusIn>", lambda e: self.paint())
        self.bind("<FocusOut>", lambda e: self.paint())
        self.apply_theme(theme)

    # ------------------------------------------------------------- API (RoundButton compatible)
    @property
    def enabled(self) -> bool:
        return self._enabled

    def set_enabled(self, on: bool) -> None:
        on = bool(on)
        if on != self._enabled:
            self._enabled = on
            self.configure(cursor="hand2" if on else "")
            self.paint()

    def set_text(self, text: str) -> None:
        if text != self.text:
            self.text = text
            self.configure(width=self._want_w())
            self.paint()

    def set_kind(self, kind: str) -> None:
        if kind != self.kind:
            self.kind = kind
            self.paint()

    def set_icon(self, icon: str) -> None:
        if icon != self.icon:
            self.icon = icon
            self.configure(width=self._want_w())
            self.paint()

    def set_selected(self, on: bool) -> None:
        if bool(on) != self.selected:
            self.selected = bool(on)
            self.paint()

    def invoke(self):
        if self._enabled and self.command:
            self.command()

    _invoke = invoke

    def _want_w(self) -> int:
        if self.kind in ("round", "chip"):
            return self.h
        tw = self._font.measure(self.text) if self.text else 0
        iw = int(self.h * 0.42) + (int(8 * self.k) if self.text else 0) if self.icon else 0
        return max(self.min_width, tw + iw + 2 * self.padx)

    # --------------------------------------------------------------------------- animation
    def _enter(self, e):
        self._inside = True
        self._go(hov=1.0)

    def _leave(self, e):
        self._inside = False
        self._go(hov=0.0, prs=0.0)

    def _press(self, e):
        if not self._enabled:
            return
        try:
            self.focus_set()
        except tk.TclError:
            pass
        self._go(prs=1.0)

    def _release(self, e):
        was = self._prs_t > 0
        self._go(prs=0.0)
        if was and self._inside and self._enabled:
            self.invoke()

    def _go(self, hov=None, prs=None):
        if hov is not None:
            self._hov_t = hov
        if prs is not None:
            self._prs_t = prs
        if not self.animate:
            self._hov, self._prs = self._hov_t, self._prs_t
            self.paint()
            return
        if self._job is None:
            self._tick()

    def _tick(self):
        self._job = None
        done = True
        for name, speed_up, speed_down in (("_hov", 0.22, 0.16), ("_prs", 0.45, 0.20)):
            cur, tgt = getattr(self, name), getattr(self, name + "_t")
            if abs(cur - tgt) > 0.01:
                step = speed_up if tgt > cur else speed_down
                cur = cur + (tgt - cur) * (step * 2.2)
                if abs(cur - tgt) < 0.03:
                    cur = tgt
                setattr(self, name, cur)
                done = done and cur == tgt
            else:
                setattr(self, name, tgt)
        self.paint()
        if not done:
            try:
                self._job = self.after(FRAME_MS, self._tick)
            except tk.TclError:
                self._job = None

    # ------------------------------------------------------------------------------- paint
    def colors(self) -> Tuple[str, str, Optional[str]]:
        """(fill, text/icon colour, ring colour) for the current state."""
        t = self._theme
        under = getattr(t, self.bg_role)
        kind = "solid" if (self.kind == "chip" and self.selected) else self.kind
        if kind == "acc":
            fill, fg, ring = t.accent, t.accent_fg, None
            hov = mix(t.accent, t.text, 0.14)
        elif kind == "solid":
            fill, fg, ring = t.text, under, None
            hov = mix(t.text, t.accent, 0.25)
        elif kind == "danger":
            fill, fg, ring = RED, "#FFFFFF", None
            hov = mix(RED, "#000000", 0.12)
        elif kind == "ghost":
            fill, fg, ring = under, t.text, None
            hov = mix(under, t.text, 0.08)
        else:                                   # line, round, chip
            fill, fg, ring = under, t.text if kind != "chip" else t.muted, hair(t)
            hov = mix(under, t.text, 0.07)
        q = round(self._hov * 6) / 6            # a few steps only: keeps the picture cache small
        fill = mix(fill, hov, q)
        if self._prs > 0:
            fill = mix(fill, under if kind in ("acc", "solid", "danger") else t.text, 0.10 * round(self._prs * 4) / 4)
        if not self._enabled:
            fill = mix(fill, under, 0.55) if kind in ("acc", "solid", "danger") else fill
            fg = mix(fg, under, 0.6)
            ring = mix(ring, under, 0.5) if ring else ring
        return fill, fg, ring

    def paint(self):
        self.delete("all")
        t = self._theme
        under = getattr(t, self.bg_role)
        self.configure(bg=under)
        w, h = self._want_w(), self.h
        fill, fg, ring = self.colors()
        inset = round(self._prs * 2.0 * self.k)                    # pressed: shrink a touch
        x1, y1, x2, y2 = inset, inset, w - inset, h - inset
        round_ = self.kind in ("round", "chip")
        if self.kind != "ghost" or self._hov > 0.05:
            if round_:
                smooth_circle(self, x1, y1, x2 - x1, fill, ring=ring, ring_w=1 if ring else 0)
            else:
                smooth_pill(self, x1, y1, x2, y2, fill, ring=ring, ring_w=1 if ring else 0)
        cx, cy = w / 2, h / 2
        if self.symbol and icons:                                    # e.g. ★ ♥ ♪ ∅ drawn as icons
            name = icons.TEXT_ICONS.get(self.symbol)
            if name:
                draw_icon(self, name, cx, cy, h * 0.56, fg)
            else:
                self.create_text(cx, cy, text=self.symbol, fill=fg, font=F("body", 12))
        elif self.icon and not self.text:
            draw_icon(self, self.icon, cx, cy, h * 0.5, fg)
        elif self.icon:
            isz = int(h * 0.42)
            tw = self._font.measure(self.text)
            gx = cx - (isz + 8 * self.k + tw) / 2
            if self.icon_right:
                self.create_text(gx, cy, text=self.text, anchor="w", fill=fg, font=self._font)
                draw_icon(self, self.icon, gx + tw + 8 * self.k + isz / 2, cy, isz, fg)
            else:
                draw_icon(self, self.icon, gx + isz / 2, cy, isz, fg)
                self.create_text(gx + isz + 8 * self.k, cy, text=self.text, anchor="w", fill=fg, font=self._font)
        else:
            self.create_text(cx, cy, text=self.text, fill=fg, font=self._font)
        try:
            focused = self.focus_get() is self
        except (tk.TclError, KeyError):
            focused = False
        if focused and self._enabled:
            self.create_line(x1 + h / 2, y2 - 2, x2 - h / 2, y2 - 2, fill=t.accent, width=2)

    def apply_theme(self, t: Theme) -> None:
        self._theme = t
        self.paint()


class Toggle(tk.Canvas):
    """On/off switch for the settings menu."""

    def __init__(self, master, theme: Theme, value: bool, on_change: Callable[[bool], None], k: float = 1.0,
                 bg: str = "surface"):
        self.k, self.value, self.on_change, self.bg_role = k, bool(value), on_change, bg
        self._pos = 1.0 if value else 0.0
        self._job = None
        super().__init__(master, width=int(42 * k), height=int(24 * k), highlightthickness=0, bd=0, cursor="hand2")
        self.bind("<Button-1>", lambda e: self.toggle())
        self.apply_theme(theme)

    def toggle(self):
        self.value = not self.value
        self._animate()
        self.on_change(self.value)

    def _animate(self):
        target = 1.0 if self.value else 0.0
        self._pos += (target - self._pos) * 0.45
        if abs(self._pos - target) < 0.04:
            self._pos = target
        self.paint()
        if self._pos != target:
            self._job = self.after(FRAME_MS, self._animate)

    def apply_theme(self, t: Theme) -> None:
        self._theme = t
        self.paint()

    def paint(self):
        self.delete("all")
        t, k = self._theme, self.k
        under = getattr(t, self.bg_role)
        self.configure(bg=under)
        w, h = int(42 * k), int(24 * k)
        smooth_pill(self, 0, 0, w, h, mix(mix(t.text, under, 0.75), t.accent, self._pos))
        d = h - int(6 * k)
        x = int(3 * k + (w - d - 6 * k) * ease(self._pos))
        smooth_circle(self, x, int(3 * k), d, "#FFFFFF" if not t.dark or self._pos < 0.5 else t.accent_fg)


# ============================================================================================= fields
class Field(tk.Frame):
    """A borderless text box on an underline (the line turns accent while typing). Optional italic
    placeholder, shown while empty."""

    def __init__(self, master, theme: Theme, var: tk.StringVar, *, placeholder: str = "", font=("body", 12),
                 mono: bool = False, bg: str = "bg", k: float = 1.0, width: int = 10):
        super().__init__(master, bd=0, highlightthickness=0)
        self.var, self.placeholder, self.font_role, self.bg_role, self.k = var, placeholder, font, bg, k
        self.entry = tk.Entry(self, textvariable=var, relief="flat", bd=0, highlightthickness=0, width=width)
        self.entry.grid(row=0, column=0, sticky="ew", pady=(0, int(5 * k)))
        self.ph = tk.Label(self, text=placeholder, bd=0, padx=0, anchor="w", cursor="xterm")
        self.ph.bind("<Button-1>", lambda e: self.entry.focus_set())
        for seq in ("<Button-3>",) + (("<Button-2>", "<Control-Button-1>") if sys.platform == "darwin" else ()):
            self.ph.bind(seq, self._ph_menu)               # right-click on the hint text = right-click in the box
        self.line = tk.Frame(self, height=1, bd=0, highlightthickness=0)
        self.line.grid(row=1, column=0, columnspan=3, sticky="ew")
        self.columnconfigure(0, weight=1)
        self._focus = False
        self.entry.bind("<FocusIn>", lambda e: self._set_focus(True), add="+")
        self.entry.bind("<FocusOut>", lambda e: self._set_focus(False), add="+")
        var.trace_add("write", lambda *_: self._sync_ph())
        self.apply_theme(theme)

    def add_right(self, widget, padx=(8, 0)):
        widget.grid(row=0, column=2, padx=padx, pady=(0, int(5 * self.k)))
        return widget

    def _set_focus(self, on):
        self._focus = on
        self.apply_theme(self._theme)

    def _ph_menu(self, e):
        if EditMenu.current is not None:
            return EditMenu.current.popup(_Ev(self.entry, e.x_root, e.y_root))
        return None

    def _sync_ph(self):
        show = not self.var.get() and not self._focus and bool(self.placeholder)
        if show:
            self.ph.place(in_=self.entry, x=0, rely=0.5, anchor="w")
        else:
            self.ph.place_forget()

    def apply_theme(self, t: Theme) -> None:
        self._theme = t
        under = getattr(t, self.bg_role)
        self.configure(bg=under)
        self.entry.configure(bg=under, fg=t.text, insertbackground=t.accent, font=F(*self.font_role),
                             selectbackground=mix(under, t.accent, 0.45), selectforeground=t.text,
                             disabledbackground=under, disabledforeground=t.muted)
        self.ph.configure(bg=under, fg=dim(t), font=F("serif", self.font_role[1] + 2))
        self.line.configure(bg=t.accent if self._focus else hair(t), height=2 if self._focus else 1)
        self._sync_ph()


class Kbd(tk.Label):
    """Small key-cap hint like '↵ FETCH'."""

    def __init__(self, master, theme: Theme, text: str, bg="bg", command=None):
        super().__init__(master, text=text, bd=0, padx=7, pady=2, cursor="hand2" if command else "")
        self.bg_role = bg
        if command:
            self.bind("<Button-1>", lambda e: command())
        self.apply_theme(theme)

    def apply_theme(self, t: Theme) -> None:
        self._theme = t
        self.configure(bg=getattr(t, self.bg_role), fg=t.muted, font=F("mono", 8), highlightthickness=1,
                       highlightbackground=hair(t), highlightcolor=hair(t))


# ======================================================================================= top bar bits
class Wordmark(tk.Canvas):
    def __init__(self, master, theme: Theme, k: float = 1.0, command=None):
        self.k = k
        super().__init__(master, height=int(44 * k), width=int(220 * k), highlightthickness=0, bd=0,
                         cursor="hand2" if command else "")
        if command:
            self.bind("<Button-1>", lambda e: command())
        self.apply_theme(theme)

    def apply_theme(self, t: Theme) -> None:
        self._theme = t
        self.delete("all")
        self.configure(bg=t.bg)
        f = tkfont.Font(font=F("display", 21))
        word = "B L U M O T E L".replace(" ", " ")
        self.create_text(0, int(24 * self.k), text=word, anchor="w", fill=t.text, font=f)
        self.configure(width=f.measure(word) + int(10 * self.k))


class StepCounter(tk.Canvas):
    """01 TRACK  02 SOURCE  03 CUT  04 POST - done steps get a tick; the current one is a solid chip.
    ``on_click(i)`` lets you jump back to a step."""

    STEPS = ("TRACK", "SOURCE", "CUT", "POST")

    def __init__(self, master, theme: Theme, on_click: Callable[[int], None], k: float = 1.0):
        self.k, self.on_click = k, on_click
        self.done, self.current, self.available = set(), 0, {0}
        self._boxes: List[Tuple[int, int]] = []
        super().__init__(master, height=int(34 * k), width=int(400 * k), highlightthickness=0, bd=0)
        self.bind("<Button-1>", self._click)
        self.bind("<Motion>", self._motion)
        self.apply_theme(theme)

    def set_state(self, done, current: int, available=None) -> None:
        self.done, self.current = set(done), current
        self.available = set(available) if available is not None else set(done) | {current}
        self.paint()

    def _hit(self, x) -> Optional[int]:
        for i, (a, b) in enumerate(self._boxes):
            if a <= x <= b:
                return i
        return None

    def _click(self, e):
        i = self._hit(e.x)
        if i is not None and i in self.available and i != self.current:
            self.on_click(i)

    def _motion(self, e):
        i = self._hit(e.x)
        self.configure(cursor="hand2" if i is not None and i in self.available and i != self.current else "")

    def apply_theme(self, t: Theme) -> None:
        self._theme = t
        self.paint()

    def paint(self):
        self.delete("all")
        t, k = self._theme, self.k
        self.configure(bg=t.bg)
        f = tkfont.Font(font=F("mono", 9))
        x, h = 0, int(34 * k)
        self._boxes = []
        for i, name in enumerate(self.STEPS):
            label = ("✓ " if i in self.done and i != self.current else f"0{i + 1} ") + spaced(name).replace(" ", "")
            tw = f.measure(label)
            w = tw + int(20 * k)
            on = i == self.current
            if on:
                smooth_pill(self, x, int(4 * k), x + w, h - int(4 * k), t.text, radius=int(4 * k))
                col = t.bg
            elif i in self.done:
                col = t.muted
            else:
                col = dim(t)
            if i in self.done and not on:
                self.create_text(x + int(10 * k), h / 2, text="✓", anchor="w", fill=t.accent, font=F("mono", 9))
                self.create_text(x + int(10 * k) + f.measure("✓ "), h / 2, text=label[2:], anchor="w", fill=col, font=f)
            else:
                self.create_text(x + int(10 * k), h / 2, text=label, anchor="w", fill=col, font=f)
            self._boxes.append((x, x + w))
            x += w + int(6 * k)
        self.configure(width=x)


# ======================================================================================= slim scrollbar
class SlimScroll(tk.Canvas):
    """A thin, rounded scrollbar (shown only while there is something to scroll)."""

    def __init__(self, master, theme: Theme, command: Callable, k: float = 1.0):
        self.k, self.command = k, command
        self.first, self.last = 0.0, 1.0
        self._drag = None
        super().__init__(master, width=int(10 * k), highlightthickness=0, bd=0)
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<B1-Motion>", self._move)
        self.bind("<Configure>", lambda e: self.paint())
        self.apply_theme(theme)

    def set(self, first, last):
        self.first, self.last = float(first), float(last)
        self.paint()

    def _press(self, e):
        h = max(1, self.winfo_height())
        f = e.y / h
        if self.first <= f <= self.last:
            self._drag = (e.y, self.first)
        else:
            self.command("moveto", max(0.0, f - (self.last - self.first) / 2))
            self._drag = (e.y, max(0.0, f - (self.last - self.first) / 2))

    def _move(self, e):
        if self._drag:
            y0, f0 = self._drag
            self.command("moveto", f0 + (e.y - y0) / max(1, self.winfo_height()))

    def apply_theme(self, t: Theme) -> None:
        self._theme = t
        self.paint()

    def paint(self):
        self.delete("all")
        t = self._theme
        self.configure(bg=t.bg)
        if self.last - self.first >= 0.999:
            return
        h = max(1, self.winfo_height())
        w = int(10 * self.k)
        y1, y2 = self.first * h, max(self.first * h + 20 * self.k, self.last * h)
        smooth_pill(self, int(3 * self.k), y1 + 2, w - int(3 * self.k), y2 - 2, mix(t.text, t.bg, 0.72))


def bind_wheel(widget, scroll: Callable[[int], None]):
    """Mouse wheel over ``widget`` scrolls it (Windows, macOS and Linux)."""
    def on_wheel(e):
        if getattr(e, "num", None) == 4:
            scroll(-1)
        elif getattr(e, "num", None) == 5:
            scroll(1)
        elif e.delta:
            step = -e.delta // 120 if abs(e.delta) >= 120 else -e.delta
            scroll(int(step) or (-1 if e.delta > 0 else 1))

    def enter(_):
        widget.bind_all("<MouseWheel>", on_wheel)
        widget.bind_all("<Button-4>", on_wheel)
        widget.bind_all("<Button-5>", on_wheel)

    def leave(_):
        for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            try:
                widget.unbind_all(seq)
            except tk.TclError:
                pass

    widget.bind("<Enter>", enter, add="+")
    widget.bind("<Leave>", leave, add="+")


# =========================================================================================== lists
class CanvasList(tk.Frame):
    """A list drawn on a canvas so rows can mix fonts (big numbers, italic channel names...).

    ``render(cv, i, item, x, y, w, h, selected)`` draws one row. Click selects (``on_select(i)``),
    double-click activates (``on_activate(i)``). Up/Down move the selection. Only the visible rows are drawn,
    so long playlists stay fast."""

    def __init__(self, master, theme: Theme, render: Callable, *, row_h: int = 60, k: float = 1.0,
                 on_select: Optional[Callable[[int], None]] = None, on_activate: Optional[Callable[[int], None]] = None,
                 empty_text: str = ""):
        super().__init__(master, bd=0, highlightthickness=0)
        self.k, self.render, self.row_h = k, render, int(row_h * k)
        self.on_select, self.on_activate, self.empty_text = on_select, on_activate, empty_text
        self.items: list = []
        self.selected: Optional[int] = None
        self.hover: Optional[int] = None
        self.cv = tk.Canvas(self, highlightthickness=0, bd=0, takefocus=1, yscrollincrement=1, width=int(120 * k),
                            height=int(120 * k))
        self.sb = SlimScroll(self, theme, self.cv.yview, k)
        self.cv.configure(yscrollcommand=self._on_yscroll)
        self.cv.grid(row=0, column=0, sticky="nsew")
        self.sb.grid(row=0, column=1, sticky="ns")
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.cv.bind("<Configure>", lambda e: self.redraw())
        self.cv.bind("<Button-1>", self._click)
        self.cv.bind("<Double-Button-1>", self._double)
        self.cv.bind("<Motion>", self._motion)
        self.cv.bind("<Leave>", lambda e: self._set_hover(None))
        self.cv.bind("<Up>", lambda e: self._step(-1))
        self.cv.bind("<Down>", lambda e: self._step(1))
        self.cv.bind("<Return>", lambda e: self._activate_sel())
        bind_wheel(self.cv, lambda n: self._wheel(n))
        self._photos = []
        self._theme = theme
        self.apply_theme(theme)

    def _on_yscroll(self, first, last):
        self.sb.set(first, last)
        self._draw_visible()

    def _wheel(self, n):
        self.cv.yview_scroll(n * self.row_h // 2, "units")

    def set_items(self, items: Sequence, keep_scroll: bool = False) -> None:
        self.items = list(items)
        if self.selected is not None and self.selected >= len(self.items):
            self.selected = None
        if not keep_scroll:
            self.cv.yview_moveto(0)
        self.redraw()

    def select(self, i: Optional[int], notify: bool = False, see: bool = True) -> None:
        self.selected = i
        if i is not None and see:
            self.see(i)
        self._draw_visible()
        if notify and i is not None and self.on_select:
            self.on_select(i)

    def see(self, i: int) -> None:
        total = max(1, len(self.items) * self.row_h)
        h = max(1, self.cv.winfo_height())
        top = self.cv.canvasy(0)
        y = i * self.row_h
        if y < top:
            self.cv.yview_moveto(y / total)
        elif y + self.row_h > top + h:
            self.cv.yview_moveto((y + self.row_h - h) / total)

    def _index_at(self, y) -> Optional[int]:
        i = int(self.cv.canvasy(y) // self.row_h)
        return i if 0 <= i < len(self.items) else None

    def _click(self, e):
        try:
            self.cv.focus_set()
        except tk.TclError:
            pass
        i = self._index_at(e.y)
        if i is not None:
            self.select(i, notify=True, see=False)

    def _double(self, e):
        i = self._index_at(e.y)
        if i is not None and self.on_activate:
            self.on_activate(i)

    def _activate_sel(self):
        if self.selected is not None and self.on_activate:
            self.on_activate(self.selected)

    def _step(self, d):
        if not self.items:
            return "break"
        i = 0 if self.selected is None else max(0, min(len(self.items) - 1, self.selected + d))
        self.select(i, notify=True)
        return "break"

    def _motion(self, e):
        self._set_hover(self._index_at(e.y))

    def _set_hover(self, i):
        if i != self.hover:
            self.hover = i
            self._draw_visible()

    def redraw(self):
        w = max(1, self.cv.winfo_width())
        self.cv.configure(scrollregion=(0, 0, w, max(1, len(self.items) * self.row_h)))
        self._draw_visible()

    def _draw_visible(self):
        cv = self.cv
        cv.delete("all")
        self._photos = []
        t = self._theme
        w = max(1, cv.winfo_width())
        if not self.items:
            if self.empty_text:
                cv.create_text(w / 2, int(40 * self.k), text=self.empty_text, fill=dim(t), font=F("serif", 14),
                               width=max(100, w - 40))
            return
        top = cv.canvasy(0)
        h = max(1, cv.winfo_height())
        first = max(0, int(top // self.row_h) - 1)
        last = min(len(self.items), int((top + h) // self.row_h) + 2)
        for i in range(first, last):
            y = i * self.row_h
            sel = i == self.selected
            if sel and art is not None:
                ph = photo(art.row_glow(w, self.row_h, t.accent, t.bg))
                if ph is not None:
                    self._photos.append(ph)
                    cv.create_image(0, y, image=ph, anchor="nw")
            elif i == self.hover:
                cv.create_rectangle(0, y, w, y + self.row_h, fill=mix(t.bg, t.text, 0.05), outline="")
            if not sel:
                cv.create_line(0, y + self.row_h - 1, w, y + self.row_h - 1, fill=hair(t))
            self.render(cv, i, self.items[i], 0, y, w, self.row_h, sel)

    def apply_theme(self, t: Theme) -> None:
        self._theme = t
        self.configure(bg=t.bg)
        self.cv.configure(bg=t.bg)
        self.sb.apply_theme(t)
        self._draw_visible()


# ============================================================================================ record
class RecordPanel(tk.Canvas):
    """Left column: the cover as a record sleeve (the vinyl slides out and spins while previewing), the
    big title, 'by Artist', the facts, and the Edit details / Re-fetch / Reset to Spotify links."""

    def __init__(self, master, theme: Theme, k: float = 1.0, links: Sequence[Tuple[str, Callable]] = ()):
        self.k = k
        super().__init__(master, highlightthickness=0, bd=0, width=int(360 * k))
        self._theme = theme
        self.pal = art.DEFAULT_PALETTE if art else None
        self.cover = None
        self.title, self.artist, self.facts = "", "", []
        self.label_l, self.label_r = "NOW CLIPPING", "SIDE A"
        self.links = list(links)
        self.link_enabled: Dict[str, bool] = {}
        self.empty = True
        self.spinning = False
        self._angle = 0.0
        self._slide = 1.0              # 0 = vinyl hidden in the sleeve, 1 = peeking out
        self._spin_job = self._slide_job = self._draw_job = None
        self._ph: Dict[str, object] = {}
        self._geom = None
        self.bind("<Configure>", lambda e: self.schedule())
        self.apply_theme(theme)

    # -------------------------------------------------------------------------------- state
    def set_content(self, *, title: str, artist: str = "", facts=(), empty: bool = False,
                    label_l: str = "NOW CLIPPING", label_r: str = "SIDE A") -> None:
        self.title, self.artist, self.facts, self.empty = title, artist, list(facts), empty
        self.label_l, self.label_r = label_l, label_r
        self.schedule()

    def set_cover(self, img, pal=None, slide: bool = True) -> None:
        changed = img is not self.cover
        self.cover = img
        if pal is not None:
            self.pal = pal
        if changed and slide and img is not None:
            self._slide = 0.0
            self._animate_slide()
        self.schedule()

    def set_link_enabled(self, name: str, on: bool) -> None:
        if self.link_enabled.get(name, True) != bool(on):
            self.link_enabled[name] = bool(on)
            self.schedule()

    def set_spinning(self, on: bool) -> None:
        if on == self.spinning:
            return
        self.spinning = on
        if on and self._spin_job is None:
            self._spin()

    def _spin(self):
        self._spin_job = None
        if not self.spinning:
            return
        self._angle = (self._angle + 9) % 360
        self._draw_vinyl()
        self._spin_job = self.after(70, self._spin)

    def _animate_slide(self):
        self._slide_job = None
        self._slide = min(1.0, self._slide + 0.08)
        self._draw_vinyl()
        if self._slide < 1.0:
            self._slide_job = self.after(FRAME_MS, self._animate_slide)

    def apply_theme(self, t: Theme, pal=None) -> None:
        self._theme = t
        if pal is not None:
            self.pal = pal
        self.configure(bg=t.bg)
        self.schedule()

    def schedule(self):
        if self._draw_job is None:
            try:
                self._draw_job = self.after(25, self.redraw)
            except tk.TclError:
                self._draw_job = None

    # --------------------------------------------------------------------------------- drawing
    def _layout(self, w, h):
        k = self.k
        pad = int(30 * k)
        sleeve = int(max(120 * k, min(w - 2 * pad - 70 * k, h * 0.40, 330 * k)))
        return pad, sleeve

    def redraw(self):
        self._draw_job = None
        t, k = self._theme, self.k
        try:
            w, h = max(50, self.winfo_width()), max(50, self.winfo_height())
        except tk.TclError:
            return
        self.delete("all")
        self._ph = {}
        pad, sleeve = self._layout(w, h)
        self._geom = (pad, sleeve)
        if art is not None:
            g = photo(art.glow(w, h, self.pal, t.dark, t.bg, self.cover))
            if g is not None:
                self._ph["glow"] = g
                self.create_image(0, 0, image=g, anchor="nw")
        y = int(28 * k)
        self.create_text(pad, y, text=spaced(self.label_l), anchor="w", fill=dim(t), font=F("mono", 8))
        self.create_text(w - pad, y, text=spaced(self.label_r), anchor="e", fill=dim(t), font=F("mono", 8))
        self._sleeve_y = y + int(22 * k)
        self._draw_vinyl()
        if art is not None:
            sl = photo(art.sleeve(self.cover, sleeve, t.bg, mix(t.bg, t.text, 0.05), dim(t)))
            if sl is not None:
                self._ph["sleeve"] = sl
                m = sleeve // 10
                self.create_image(pad - m, self._sleeve_y - m, image=sl, anchor="nw", tags=("sleeve",))
        ty = self._sleeve_y + sleeve + int(30 * k)
        # title: the biggest size that fits in three lines
        tw = w - 2 * pad
        title = (self.title or "").upper()
        size = 60
        for size in (60, 54, 48, 42, 36, 32, 28, 24, 20):
            f = tkfont.Font(font=F("display", size))
            if self._lines(title, f, tw) <= (2 if size >= 42 else 3) and f.measure(max(title.split() or [""], key=len)) <= tw:
                break
        f = tkfont.Font(font=F("display", size))
        tid = self.create_text(pad, ty, text=title, anchor="nw", fill=t.text if not self.empty else dim(t), font=f,
                               width=tw)
        bbox = self.bbox(tid) or (pad, ty, pad, ty + 40)
        y = bbox[3] + int(6 * k)
        if self.artist:
            fb = tkfont.Font(font=F("serif", 22))
            self.create_text(pad, y, text="by", anchor="nw", fill=t.muted, font=fb)
            aid = self.create_text(pad + fb.measure("by "), y, text=self.artist, anchor="nw", fill=t.text, font=fb,
                                   width=tw - fb.measure("by "))
            y = (self.bbox(aid) or (0, 0, 0, y + 30))[3] + int(16 * k)
        else:
            y += int(10 * k)
        col2 = pad + int(96 * k)
        for label, value in self.facts:
            self.create_text(pad, y, text=label.upper(), anchor="nw", fill=dim(t), font=F("mono", 9))
            val, flag = (value if isinstance(value, tuple) else (value, ""))
            vid = self.create_text(col2, y, text=val or "—", anchor="nw", fill=t.text, font=F("mono", 9),
                                   width=max(40, w - pad - col2))
            if flag:
                bb = self.bbox(vid)
                self.create_text(bb[2] + int(6 * k), y, text=f"({flag})", anchor="nw", fill=t.accent, font=F("mono", 9))
            y = (self.bbox(vid) or (0, 0, 0, y + 16))[3] + int(5 * k)
        y += int(14 * k)
        x = pad
        fl = tkfont.Font(font=F("body", 10))
        for name, cmd in self.links:
            on = self.link_enabled.get(name, True)
            tag = "link_" + name.replace(" ", "_")
            col = t.muted if on else dim(t)
            self.create_text(x, y, text=name, anchor="nw", fill=col, font=fl, tags=(tag, "link"))
            lw = fl.measure(name)
            self.create_line(x, y + fl.metrics("linespace") + 1, x + lw, y + fl.metrics("linespace") + 1,
                             fill=hair(t), tags=(tag + "_u",))
            if on:
                self.tag_bind(tag, "<Button-1>", lambda e, c=cmd: c())
                self.tag_bind(tag, "<Enter>", lambda e, tg=tag: (self.itemconfigure(tg, fill=self._theme.accent),
                                                                 self.configure(cursor="hand2")))
                self.tag_bind(tag, "<Leave>", lambda e, tg=tag: (self.itemconfigure(tg, fill=self._theme.muted),
                                                                 self.configure(cursor="")))
            x += lw + int(20 * k)
            if x > w - pad - 60 * k:
                x = pad
                y += fl.metrics("linespace") + int(10 * k)

    @staticmethod
    def _lines(text, f, width) -> int:
        lines, cur = 1, 0
        space = f.measure(" ")
        for wd in text.split():
            ww = f.measure(wd)
            if cur and cur + space + ww > width:
                lines += 1
                cur = ww
            else:
                cur += (space if cur else 0) + ww
        return lines

    def _draw_vinyl(self):
        if self._geom is None or art is None:
            return
        pad, sleeve = self._geom
        self.delete("vinyl")
        if self.empty and self.cover is None:
            return
        size = int(sleeve * 0.96)
        v = photo(art.vinyl(size, self.cover, self._angle))
        if v is None:
            return
        self._ph["vinyl"] = v
        out = sleeve * (0.22 + 0.20 * ease(self._slide) + (0.04 if self.spinning else 0))
        self.create_image(pad + out, self._sleeve_y + (sleeve - size) / 2, image=v, anchor="nw", tags=("vinyl",))
        try:
            self.tag_lower("vinyl", "sleeve")
        except tk.TclError:
            pass


# =========================================================================================== monitor
class Monitor(tk.Label):
    """Holds the preview picture; ``show(img)`` pastes into the existing picture when the size is unchanged
    (no flicker, and fast enough for playback)."""

    def __init__(self, master, theme: Theme, on_click: Optional[Callable] = None):
        super().__init__(master, bd=0, highlightthickness=0, cursor="hand2" if on_click else "")
        self._ph = None
        if on_click:
            self.bind("<Button-1>", lambda e: on_click())
        self.apply_theme(theme)

    def show(self, img) -> None:
        if ImageTk is None or img is None:
            return
        try:
            if self._ph is None or (self._ph.width(), self._ph.height()) != img.size:
                self._ph = ImageTk.PhotoImage(img)
                self.configure(image=self._ph)
            else:
                self._ph.paste(img)
        except Exception:
            pass

    def apply_theme(self, t: Theme) -> None:
        self._theme = t
        self.configure(bg=t.bg)


# ========================================================================================= filmstrip
class FilmStrip(tk.Canvas):
    """Frames of the video with the waveform under them. Drag the glowing window's edges (IN / OUT); the
    arrow keys nudge the last-used edge. ``on_change(which, seconds)``, ``on_key(which, steps)``."""

    def __init__(self, master, theme: Theme, on_change: Callable[[str, float], None],
                 on_key: Callable[[str, int], None], k: float = 1.0):
        self.k = k
        self.top = int(26 * k)          # IN / OUT labels
        self.film_h = int(64 * k)
        self.body_h = int(116 * k)
        self.ruler = int(22 * k)
        super().__init__(master, height=self.top + self.body_h + self.ruler, width=int(200 * k), highlightthickness=0,
                         bd=0, takefocus=1, cursor="sb_h_double_arrow")
        self._theme = theme
        self.on_change, self.on_key = on_change, on_key
        self.thumbs: List = []
        self.bars: List[float] = []
        self.start = self.end = self.duration = 0.0
        self.playhead: Optional[float] = None
        self.active = "start"
        self._drag: Optional[str] = None
        self._base = None
        self._base_key = None
        self._ph = None
        self._job = None
        self.bind("<Configure>", lambda e: self.schedule(full=True))
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<B1-Motion>", self._motion)
        self.bind("<ButtonRelease-1>", lambda e: setattr(self, "_drag", None))
        for seq, d in (("<Left>", -1), ("<Right>", 1), ("<Shift-Left>", -10), ("<Shift-Right>", 10)):
            self.bind(seq, lambda e, dd=d: self.on_key(self.active, dd))
        self.bind("<Tab>", lambda e: self._swap())

    @property
    def enabled(self) -> bool:
        return self.duration > 0

    def _swap(self):
        self.active = "end" if self.active == "start" else "start"
        self.schedule()
        return "break"

    def set_thumbs(self, thumbs) -> None:
        self.thumbs = list(thumbs)
        self._base_key = None
        self.schedule()

    def set_bars(self, bars) -> None:
        self.bars = list(bars)
        self.schedule()

    def set_range(self, start: float, end: float, duration: float) -> None:
        self.start, self.end, self.duration = start, end, duration
        self.schedule()

    def set_playhead(self, sec: Optional[float]) -> None:
        self.playhead = sec
        self.schedule()

    def apply_theme(self, t: Theme) -> None:
        self._theme = t
        self.configure(bg=t.bg)
        self._base_key = None
        self.schedule(full=True)

    # ------------------------------------------------------------------------------ geometry
    def _width_px(self) -> int:          # (not '_w': tkinter keeps every widget's Tcl name in self._w)
        try:
            return max(40, self.winfo_width())
        except tk.TclError:
            return 400

    def sec_at(self, x: float) -> float:
        return max(0.0, min(1.0, x / self._width_px())) * self.duration

    def _press(self, e):
        try:
            self.focus_set()
        except tk.TclError:
            pass
        if not self.enabled:
            return
        w = self._width_px()
        xa, xb = self.start / self.duration * w, self.end / self.duration * w
        self._drag = "start" if abs(e.x - xa) <= abs(e.x - xb) else "end"
        self.active = self._drag
        self._motion(e)

    def _motion(self, e):
        if self._drag and self.enabled:
            self.on_change(self._drag, self.sec_at(e.x))

    # -------------------------------------------------------------------------------- paint
    def schedule(self, full: bool = False):
        if self._job is None:
            try:
                self._job = self.after_idle(self.paint)
            except tk.TclError:
                self._job = None

    def paint(self):
        self._job = None
        t, k = self._theme, self.k
        w = self._width_px()
        self.delete("all")
        if art is None:
            return
        key = (w, len(self.thumbs), sum(1 for x in self.thumbs if x is not None), t.bg)
        if key != self._base_key:
            self._base = art.strip_base(self.thumbs, w, self.film_h, t.bg) if self.thumbs else None
            self._base_key = key
        dur = self.duration or 1
        a, b = (self.start / dur, self.end / dur) if self.enabled else (0.3, 0.44)
        ph = (self.playhead / dur) if (self.playhead is not None and self.enabled) else None
        film_h = self.film_h if self.thumbs else 0          # audio only (no frames): the waveform fills the strip
        img = art.strip(self._base, self.bars or [0.25] * 120, (w, self.body_h), film_h=film_h, bg=t.bg,
                        ink=t.text, quiet=mix(t.text, t.bg, 0.72), accent=t.accent, a=a, b=b, playhead=ph,
                        active=self.active if self.enabled else "", enabled=self.enabled, k=k)
        p = photo(img)
        if p is not None:
            self._ph = p
            self.create_image(0, self.top, image=p, anchor="nw")
        if self.enabled:
            from .timeline import format_time, to_ms
            for frac, lab, sec, key2 in ((a, "IN", self.start, "start"), (b, "OUT", self.end, "end")):
                x = frac * w
                anchor = "e" if key2 == "start" and frac > 0.06 else "w"
                if key2 == "end" and frac > 0.94:
                    anchor = "e"
                txt = f"{lab} {format_time(to_ms(sec))[3:]}"
                col = t.accent if self.active == key2 else t.muted
                self.create_text(x + (-6 if anchor == "e" else 6) * k, self.top / 2, text=txt, anchor=anchor,
                                 fill=col, font=F("mono_b", 9))
        # ruler
        y = self.top + self.body_h + int(6 * k)
        n = 8
        for i in range(n):
            frac = i / (n - 1)
            sec = frac * (self.duration if self.enabled else 0)
            m, s = divmod(int(sec), 60)
            anchor = "nw" if i == 0 else ("ne" if i == n - 1 else "n")
            self.create_text(frac * w, y, text=f"{m:02d}:{s:02d}" if self.enabled else "", anchor=anchor,
                             fill=dim(t), font=F("mono", 8))


# ========================================================================================= readouts
class TimeReadout(tk.Canvas):
    """IN / LENGTH / OUT in typewriter digits."""

    def __init__(self, master, theme: Theme, k: float = 1.0):
        self.k = k
        self.values = ("—", "—", "—")
        super().__init__(master, height=int(48 * k), width=int(330 * k), highlightthickness=0, bd=0)
        self.apply_theme(theme)

    def set(self, a: str, length: str, b: str) -> None:
        if (a, length, b) != self.values:
            self.values = (a, length, b)
            self.paint()

    def apply_theme(self, t: Theme) -> None:
        self._theme = t
        self.paint()

    def paint(self):
        t, k = self._theme, self.k
        self.delete("all")
        self.configure(bg=t.bg)
        f = tkfont.Font(font=F("mono_b", 14))
        x = 0
        for (lab, val), col in zip((("IN", self.values[0]), ("LENGTH", self.values[1]), ("OUT", self.values[2])),
                                   (t.text, t.accent, t.text)):
            self.create_text(x, int(4 * k), text=spaced(lab), anchor="nw", fill=dim(t), font=F("mono", 8))
            self.create_text(x, int(20 * k), text=val, anchor="nw", fill=col, font=f)
            x += max(f.measure(val), f.measure("00:00:00.000")) + int(26 * k)
        self.configure(width=x)


class Segmented(tk.Canvas):
    """Two-way switch (e.g. Trim video | Cover + audio)."""

    def __init__(self, master, theme: Theme, options: Sequence[Tuple[str, str]], value: str,
                 on_change: Callable[[str], None], k: float = 1.0, bg: str = "bg"):
        self.k, self.options, self.value, self.on_change, self.bg_role = k, list(options), value, on_change, bg
        self._f = tkfont.Font(font=F("body", 10))
        self._boxes = []
        h = int(40 * k)
        super().__init__(master, height=h, highlightthickness=0, bd=0, cursor="hand2")
        self.bind("<Button-1>", self._click)
        self.apply_theme(theme)

    def set(self, value: str) -> None:
        if value != self.value:
            self.value = value
            self.paint()

    def _click(self, e):
        for (key, _), (a, b) in zip(self.options, self._boxes):
            if a <= e.x <= b and key != self.value:
                self.value = key
                self.paint()
                self.on_change(key)

    def apply_theme(self, t: Theme) -> None:
        self._theme = t
        self.paint()

    def paint(self):
        t, k = self._theme, self.k
        under = getattr(t, self.bg_role)
        self.delete("all")
        self.configure(bg=under)
        h = int(40 * k)
        widths = [self._f.measure(lbl) + int(28 * k) for _, lbl in self.options]
        total = sum(widths) + int(8 * k)
        smooth_pill(self, 0, 0, total, h, under, ring=hair(t), ring_w=1)
        x = int(4 * k)
        self._boxes = []
        for (key, lbl), wd in zip(self.options, widths):
            on = key == self.value
            if on:
                smooth_pill(self, x, int(4 * k), x + wd, h - int(4 * k), t.text)
            self.create_text(x + wd / 2, h / 2, text=lbl, fill=under if on else t.muted, font=self._f)
            self._boxes.append((x, x + wd))
            x += wd
        self.configure(width=total)


class Tabs(tk.Canvas):
    """'CAPTION   LIBRARY · 12' tabs in the small typewriter caps."""

    def __init__(self, master, theme: Theme, tabs: Sequence[Tuple[str, str]], on_change: Callable[[str], None],
                 k: float = 1.0):
        self.k, self.tabs, self.on_change = k, list(tabs), on_change
        self.current = self.tabs[0][0]
        self._boxes = []
        super().__init__(master, height=int(30 * k), width=int(120 * k), highlightthickness=0, bd=0, cursor="hand2")
        self.bind("<Button-1>", self._click)
        self.apply_theme(theme)

    def set_label(self, key: str, label: str) -> None:
        self.tabs = [(kk, label if kk == key else ll) for kk, ll in self.tabs]
        self.paint()

    def select(self, key: str) -> None:
        if key != self.current:
            self.current = key
            self.paint()
            self.on_change(key)

    def _click(self, e):
        for (key, _), (a, b) in zip(self.tabs, self._boxes):
            if a <= e.x <= b:
                self.select(key)

    def apply_theme(self, t: Theme) -> None:
        self._theme = t
        self.paint()

    def paint(self):
        t, k = self._theme, self.k
        self.delete("all")
        self.configure(bg=t.bg)
        f = tkfont.Font(font=F("mono", 9))
        x = 0
        self._boxes = []
        for key, label in self.tabs:
            on = key == self.current
            txt = spaced(label)
            self.create_text(x, int(12 * k), text=txt, anchor="w", fill=t.text if on else dim(t), font=f)
            wd = f.measure(txt)
            if on:
                self.create_line(x, int(26 * k), x + wd, int(26 * k), fill=t.accent, width=max(2, int(2 * k)))
            self._boxes.append((x - 4, x + wd + 4))
            x += wd + int(26 * k)


class CoverChoice(tk.Canvas):
    """'Spotify 640 × 640' / 'Custom choose…' card with a thumbnail; outlined when selected."""

    def __init__(self, master, theme: Theme, title: str, sub: str, command: Callable, k: float = 1.0):
        self.k, self.title, self.sub, self.command = k, title, sub, command
        self.thumb = None
        self.selected = False
        self._enabled = True
        self._hover = False
        self._ph = None
        super().__init__(master, height=int(64 * k), width=int(120 * k), highlightthickness=0, bd=0, cursor="hand2")
        self.bind("<Configure>", lambda e: self.paint())
        self.bind("<Button-1>", lambda e: self.invoke())
        self.bind("<Enter>", lambda e: self._set_hover(True))
        self.bind("<Leave>", lambda e: self._set_hover(False))
        self.apply_theme(theme)

    @property
    def enabled(self):
        return self._enabled

    def set_enabled(self, on):
        self._enabled = bool(on)
        self.paint()

    def invoke(self):
        if self._enabled and self.command:
            self.command()

    def set(self, title=None, sub=None, thumb=None, selected=None):
        if title is not None:
            self.title = title
        if sub is not None:
            self.sub = sub
        if thumb is not None:
            self.thumb = thumb or None
        if selected is not None:
            self.selected = bool(selected)
        self.paint()

    def _set_hover(self, on):
        self._hover = on
        self.paint()

    def apply_theme(self, t: Theme) -> None:
        self._theme = t
        self.paint()

    def paint(self):
        t, k = self._theme, self.k
        self.delete("all")
        self.configure(bg=t.bg)
        try:
            w = max(80, self.winfo_width())
        except tk.TclError:
            w = 200
        h = int(64 * k)
        ring = t.text if self.selected else (mix(hair(t), t.text, 0.3) if self._hover else hair(t))
        smooth_pill(self, 0, 0, w, h, t.bg, radius=int(10 * k), ring=ring, ring_w=2 if self.selected else 1)
        s = h - int(20 * k)
        x0 = int(10 * k)
        if self.thumb is not None and art is not None:
            self._ph = photo(art.thumb_square(self.thumb, s, int(3 * k)))
            put_image(self, x0, int(10 * k), self._ph)
        else:
            smooth_pill(self, x0, int(10 * k), x0 + s, int(10 * k) + s, t.bg, radius=int(4 * k), ring=hair(t), ring_w=1)
            draw_icon(self, "plus", x0 + s / 2, int(10 * k) + s / 2, int(s * 0.5), t.muted)
        tx = x0 + s + int(14 * k)
        col = t.text if self._enabled else dim(t)
        self.create_text(tx, h / 2 - int(9 * k), text=self.title, anchor="w", fill=col, font=F("body", 11))
        self.create_text(tx, h / 2 + int(11 * k), text=self.sub, anchor="w", fill=dim(t), font=F("mono", 8))


# ============================================================================================ toast
class Toast(tk.Canvas):
    """Bottom-centre pill: 'EXPORTED  Morgan Stop - Kitty Ray.mp4 · caption on your clipboard  [Show in folder]'."""

    def __init__(self, master, theme: Theme, k: float = 1.0):
        self.k = k
        self.title = self.sub = ""
        self.action: Optional[Tuple[str, Callable]] = None
        self.visible = False
        self._job = self._anim = None
        self._y = 0.0
        super().__init__(master, height=int(56 * k), width=int(600 * k), highlightthickness=0, bd=0)
        self._theme = theme
        self.bind("<Button-1>", self._click)

    def apply_theme(self, t: Theme) -> None:
        self._theme = t
        if self.visible:
            self.paint()

    def show(self, title: str, sub: str, action: Optional[Tuple[str, Callable]] = None, ms: int = 6000,
             animate: bool = True, accent: Optional[str] = None):
        self.title, self.sub, self.action = title, sub, action
        self.paint()
        self.visible = True
        self._y = 24.0 if animate else 0.0
        self._place()
        tk.Misc.tkraise(self)                       # (Canvas.lift would raise a canvas item instead)
        if animate:
            self._slide()
        if self._job is not None:
            try:
                self.after_cancel(self._job)
            except tk.TclError:
                pass
        self._job = self.after(ms, self.hide)

    def _place(self):
        self.place(relx=0.5, rely=1.0, anchor="s", y=-int((62 - 0) * self.k) + int(self._y * self.k))

    def _slide(self):
        self._anim = None
        if self._y <= 0:
            return
        self._y = max(0.0, self._y * 0.62 - 0.5)
        self._place()
        self._anim = self.after(FRAME_MS, self._slide)

    def hide(self):
        self._job = None
        self.visible = False
        try:
            self.place_forget()
        except tk.TclError:
            pass

    def _click(self, e):
        if self.action and e.x >= self._action_x:
            self.hide()
            self.action[1]()
        else:
            self.hide()

    def paint(self):
        t, k = self._theme, self.k
        self.delete("all")
        f1, f2, f3 = tkfont.Font(font=F("display", 13)), tkfont.Font(font=F("body", 11)), tkfont.Font(font=F("body", 9))
        h = int(56 * k)
        pad = int(22 * k)
        w1, w2 = f1.measure(self.title), f2.measure(self.sub)
        aw = f3.measure(self.action[0]) + int(28 * k) if self.action else 0
        w = pad + w1 + int(16 * k) + w2 + (int(18 * k) + aw if aw else 0) + int(10 * k) + (0 if aw else pad - int(10 * k))
        self.configure(width=w, bg=t.bg)
        smooth_pill(self, 0, 0, w, h, t.text)
        self.create_text(pad, h / 2, text=self.title, anchor="w", fill=t.bg, font=f1)
        self.create_text(pad + w1 + int(16 * k), h / 2, text=self.sub, anchor="w", fill=mix(t.bg, t.text, 0.25), font=f2)
        self._action_x = w
        if self.action:
            x2 = w - int(10 * k)
            x1 = x2 - aw
            self._action_x = x1
            smooth_pill(self, x1, int(10 * k), x2, h - int(10 * k), t.bg)
            self.create_text((x1 + x2) / 2, h / 2, text=self.action[0], fill=t.text, font=f3)


# ============================================================================================ status
class Dot(tk.Canvas):
    """Glowing status dot: idle / busy / ok / error / preview."""

    def __init__(self, master, theme: Theme, k: float = 1.0):
        self.k, self.kind = k, "idle"
        s = int(14 * k)
        super().__init__(master, width=s, height=s, highlightthickness=0, bd=0)
        self.apply_theme(theme)

    def set_kind(self, kind: str) -> None:
        if kind != self.kind:
            self.kind = kind
            self.paint()

    def apply_theme(self, t: Theme) -> None:
        self._theme = t
        self.paint()

    def paint(self):
        t = self._theme
        self.delete("all")
        self.configure(bg=t.bg)
        c = {"ok": t.accent, "busy": t.accent, "error": t.error, "preview": RED}.get(self.kind, dim(t))
        s = int(14 * self.k)
        smooth_circle(self, 0, 0, s, c, ring=mix(c, t.bg, 0.72), ring_w=s * 0.22)


class ThinProgress(tk.Canvas):
    def __init__(self, master, theme: Theme, k: float = 1.0):
        self.k, self.value = k, 0.0
        super().__init__(master, width=int(160 * k), height=int(6 * k), highlightthickness=0, bd=0)
        self.apply_theme(theme)

    def configure_value(self, v: float) -> None:
        self.value = max(0.0, min(1.0, float(v or 0)))
        self.paint()

    def apply_theme(self, t: Theme) -> None:
        self._theme = t
        self.paint()

    def paint(self):
        t, k = self._theme, self.k
        self.delete("all")
        self.configure(bg=t.bg)
        w, h = int(160 * k), int(6 * k)
        smooth_pill(self, 0, 0, w, h, hair(t))
        if self.value > 0:
            smooth_pill(self, 0, 0, max(h, int(w * self.value)), h, t.accent)


# ===================================================================================== edit menu
class EditMenu:
    """Right-click menu for every text box (Cut / Copy / Paste / Select all), in the app's colours.
    ``install(root, theme_of)`` binds it once for all Entry widgets, including ones made later."""

    current: Optional["EditMenu"] = None                  # the installed menu (the hint labels use it too)

    def __init__(self, root, theme_of: Callable[[], Theme]):
        self.root, self.theme_of = root, theme_of

    @classmethod
    def install(cls, root, theme_of: Callable[[], Theme]) -> "EditMenu":
        m = cls(root, theme_of)
        seqs = ["<Button-3>"]
        if sys.platform == "darwin":                       # Mac: right button is 2, or Control-click
            seqs += ["<Button-2>", "<Control-Button-1>"]
        for seq in seqs:
            root.bind_class("Entry", seq, m.popup, add="+")
        cls.current = m
        return m

    @staticmethod
    def state(entry, clipboard: str) -> dict:
        """Which items make sense right now."""
        try:
            has_sel = bool(entry.selection_present())
        except (tk.TclError, AttributeError):
            has_sel = False
        try:
            editable = str(entry.cget("state")) not in ("disabled", "readonly")
        except tk.TclError:
            editable = True
        try:
            has_text = bool(entry.get())
        except (tk.TclError, AttributeError):
            has_text = False
        return {"Cut": has_sel and editable, "Copy": has_sel, "Paste": editable and bool(clipboard),
                "Select all": has_text}

    def _clipboard(self) -> str:
        try:
            return self.root.clipboard_get()
        except (tk.TclError, AttributeError):
            return ""

    def build(self, entry) -> "tk.Menu":
        t = self.theme_of()
        menu = tk.Menu(self.root, tearoff=0, bg=t.surface, fg=t.text, activebackground=t.accent,
                       activeforeground=best_text_on(t.accent), disabledforeground=dim(t), bd=0, relief="flat",
                       font=F("body", 10))
        ok = self.state(entry, self._clipboard())
        mod = "Cmd" if sys.platform == "darwin" else "Ctrl"
        for label, event, key in (("Cut", "<<Cut>>", "X"), ("Copy", "<<Copy>>", "C"), ("Paste", "<<Paste>>", "V")):
            menu.add_command(label=label, accelerator=f"{mod}+{key}", state="normal" if ok[label] else "disabled",
                             command=lambda ev=event: self._do(entry, ev))
        menu.add_separator()
        menu.add_command(label="Select all", accelerator=f"{mod}+A",
                         state="normal" if ok["Select all"] else "disabled", command=lambda: self._select_all(entry))
        return menu

    def _do(self, entry, event: str) -> None:
        try:
            if event == "<<Paste>>":
                try:                                        # paste replaces the selection, like everywhere else
                    if entry.selection_present():
                        entry.delete("sel.first", "sel.last")
                except tk.TclError:
                    pass
                entry.insert("insert", self._clipboard())
            else:
                entry.event_generate(event)
        except tk.TclError:
            pass

    @staticmethod
    def _select_all(entry) -> None:
        try:
            entry.selection_range(0, "end")
            entry.icursor("end")
        except tk.TclError:
            pass

    def popup(self, event) -> str:
        entry = event.widget
        try:
            entry.focus_set()
        except (tk.TclError, AttributeError):
            pass
        menu = self.build(entry)
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            try:
                menu.grab_release()
            except tk.TclError:
                pass
        return "break"


class _Ev:
    """Just the parts of a Tk event the edit menu reads."""

    def __init__(self, widget, x_root, y_root):
        self.widget, self.x_root, self.y_root = widget, x_root, y_root
