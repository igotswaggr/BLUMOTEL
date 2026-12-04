"""Visual colour picker: saturation/brightness area + hue slider + hex box (live updates)."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Callable

from .colorutil import (hex_to_hsv, hsv_to_hex, hue_bar_image, hue_from_x, point_from_sv, sv_from_point,
                        sv_image)
from .custom_palettes import normalize_hex
from .widgets import RoundButton

try:
    from PIL import ImageTk
except ImportError:  # pragma: no cover
    ImageTk = None

AREA_W, AREA_H, BAR_H = 264, 172, 18


class ColorPicker:
    def __init__(self, app, parent, initial_hex: str, on_change: Callable[[str], None], title: str = "Pick a colour",
                 anchor=None, on_close: Callable[[], None] = None):
        self.app, self.parent, self.on_change, self._on_close = app, parent, on_change, on_close
        h, s, v = hex_to_hsv(normalize_hex(initial_hex) or "#CCCCCC")
        self.h, self.s, self.v = h, s, v
        t = app.theme
        self.top = tk.Toplevel(parent)
        self.top.title(title)
        self.top.configure(bg=t.bg)
        self.top.transient(parent)
        self.top.resizable(False, False)
        if anchor is not None:
            try:
                self.top.geometry(f"+{anchor.winfo_rootx() + 40}+{anchor.winfo_rooty() - 20}")
            except Exception:
                pass
        self._photos = {}
        self.hex_var = tk.StringVar(value=hsv_to_hex(h, s, v))
        body = ttk.Frame(self.top, padding=12)
        body.grid(row=0, column=0)
        self.area = tk.Canvas(body, width=AREA_W, height=AREA_H, highlightthickness=0, bd=0, cursor="crosshair")
        self.area.grid(row=0, column=0, columnspan=2)
        self.bar = tk.Canvas(body, width=AREA_W, height=BAR_H, highlightthickness=0, bd=0, cursor="sb_h_double_arrow")
        self.bar.grid(row=1, column=0, columnspan=2, pady=(10, 8))
        self.swatch = tk.Canvas(body, width=34, height=34, highlightthickness=0, bd=0)
        self.swatch.grid(row=2, column=0, sticky="w")
        ttk.Entry(body, textvariable=self.hex_var, width=10, style="Dialog.TEntry").grid(row=2, column=0, sticky="w", padx=(44, 0), ipady=2)
        RoundButton(body, t, "Done", self.close, kind="primary", padx=18, pady=4).grid(row=2, column=1, sticky="e")
        for c in (self.area, self.bar, self.swatch):
            c.configure(bg=t.bg)
        self.area.bind("<Button-1>", self._area_event)
        self.area.bind("<B1-Motion>", self._area_event)
        self.bar.bind("<Button-1>", self._bar_event)
        self.bar.bind("<B1-Motion>", self._bar_event)
        self.top.bind("<Escape>", lambda e: self.close())
        self.top.protocol("WM_DELETE_WINDOW", self.close)
        self._bar_img = self._photo(hue_bar_image(AREA_W, BAR_H))
        self._typing = False
        self.hex_var.trace_add("write", lambda *_: self._on_hex())
        self._redraw(rebuild_area=True)
        try:
            self.top.grab_set()
        except tk.TclError:
            pass

    # ----------------------------------------------------------------- helpers
    def _photo(self, im):
        try:
            return ImageTk.PhotoImage(im) if ImageTk else None
        except Exception:
            return None

    @property
    def hex(self) -> str:
        return hsv_to_hex(self.h, self.s, self.v)

    def _emit(self):
        self.on_change(self.hex)

    # ------------------------------------------------------------------ events
    def _area_event(self, e):
        self.s, self.v = sv_from_point(e.x, e.y, AREA_W, AREA_H)
        self._redraw()
        self._emit()

    def _bar_event(self, e):
        self.h = hue_from_x(e.x, AREA_W)
        self._redraw(rebuild_area=True)
        self._emit()

    def _on_hex(self):
        if self._typing:
            return
        h = normalize_hex(self.hex_var.get())
        if h:
            self.h, self.s, self.v = hex_to_hsv(h)
            self._redraw(rebuild_area=True, set_entry=False)
            self.on_change(h)

    def set_hex(self, value: str):
        """Programmatic change (used by tests and the Entry)."""
        h = normalize_hex(value)
        if h:
            self.h, self.s, self.v = hex_to_hsv(h)
            self._redraw(rebuild_area=True)
            self._emit()

    # ----------------------------------------------------------------- drawing
    def _redraw(self, rebuild_area: bool = False, set_entry: bool = True):
        if rebuild_area:
            self._area_img = self._photo(sv_image(self.h, AREA_W, AREA_H))
        self.area.delete("all")
        if getattr(self, "_area_img", None) is not None:
            self.area.create_image(0, 0, image=self._area_img, anchor="nw")
        else:
            self.area.configure(bg=hsv_to_hex(self.h, 1, 1))
        x, y = point_from_sv(self.s, self.v, AREA_W, AREA_H)
        self.area.create_oval(x - 7, y - 7, x + 7, y + 7, outline="#000000", width=2)
        self.area.create_oval(x - 6, y - 6, x + 6, y + 6, outline="#FFFFFF", width=2)
        self.bar.delete("all")
        if self._bar_img is not None:
            self.bar.create_image(0, 0, image=self._bar_img, anchor="nw")
        bx = self.h * AREA_W
        self.bar.create_oval(bx - 8, 1, bx + 8, BAR_H - 1, outline="#FFFFFF", width=2)
        self.bar.create_oval(bx - 9, 0, bx + 9, BAR_H, outline="#000000", width=1)
        self.swatch.configure(bg=self.hex)
        if set_entry:
            self._typing = True
            self.hex_var.set(self.hex)
            self._typing = False

    def close(self):
        try:
            self.top.grab_release()
        except tk.TclError:
            pass
        try:
            self.parent.grab_set()
        except tk.TclError:
            pass
        self.top.destroy()
        if self._on_close:
            self._on_close()
