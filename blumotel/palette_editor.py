"""Dialog for creating / editing a custom colour palette with a live preview."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Callable, Dict, Optional

from . import fonts
from .custom_palettes import (FIELDS, KEYS, CustomPalette, contrast_warnings, default_colors, normalize_hex,
                              validate_name)
from .color_picker import ColorPicker
from .themes import Theme
from .widgets import RoundButton, round_rect_points

PREVIEW_W, PREVIEW_H = 380, 300


def draw_preview(canvas: tk.Canvas, t: Theme) -> None:
    """A miniature of the app painted with theme ``t`` (same colours and bubbly shapes the real UI uses)."""
    from .bubbles import colours as bubble_colours
    from .themes import mix
    c = bubble_colours(t)
    canvas.delete("all")
    canvas.configure(bg=t.bg)
    H, B = fonts.HEAD, fonts.BODY
    lip = lambda f: mix(f, "#000000", 0.42 if t.dark else 0.16)
    canvas.create_text(16, 22, text="BLUMOTEL", anchor="w", fill=t.text, font=(H, 14))
    shadow = mix(t.bg, "#000000" if t.dark else mix(t.accent, "#000000", 0.6), 0.3 if t.dark else 0.07)
    canvas.create_polygon(round_rect_points(12, 50, PREVIEW_W - 8, PREVIEW_H - 6, 24), smooth=True, fill=shadow, outline="")
    canvas.create_polygon(round_rect_points(10, 44, PREVIEW_W - 10, PREVIEW_H - 10, 24), smooth=True, fill=t.surface, outline="")
    canvas.create_oval(24, 54, 44, 74, fill=t.accent, outline="")
    canvas.create_text(34, 64, text="1", fill=t.accent_fg, font=(H, 8))
    canvas.create_text(52, 64, text="SPOTIFY TRACK", anchor="w", fill=t.muted, font=(H, 8))
    canvas.create_text(24, 92, text="Song Title - Artist (1998) \u2605", anchor="w", fill=t.text, font=(B, 12))
    canvas.create_text(24, 114, text="Secondary text looks like this", anchor="w", fill=t.muted, font=(B, 10))
    canvas.create_polygon(round_rect_points(24, 137, 150, 166, 14), smooth=True, fill=lip(t.accent), outline="")
    canvas.create_polygon(round_rect_points(24, 133, 150, 163, 15), smooth=True, fill=t.accent, outline="")
    canvas.create_text(87, 148, text="Fetch Track", fill=t.accent_fg, font=(B, 10))
    canvas.create_polygon(round_rect_points(162, 137, 270, 166, 14), smooth=True, fill=lip(t.bg), outline="")
    canvas.create_polygon(round_rect_points(162, 133, 270, 163, 15), smooth=True, fill=t.bg, outline="")
    canvas.create_text(216, 148, text="Outline", fill=t.text, font=(B, 10))
    canvas.create_polygon(round_rect_points(20, 176, PREVIEW_W - 20, 238, 14), smooth=True, fill=c["well"], outline="")
    canvas.create_rectangle(28, 182, PREVIEW_W - 28, 206, fill=t.select_bg, outline="")
    canvas.create_text(36, 194, text="Selected list row", anchor="w", fill=t.select_fg, font=(B, 10))
    canvas.create_text(36, 220, text="Normal list row", anchor="w", fill=t.text, font=(B, 10))
    canvas.create_polygon(round_rect_points(24, 252, PREVIEW_W - 24, 260, 4), smooth=True, fill=c["track"], outline="")
    canvas.create_oval(158, 245, 180, 267, fill=c["knob_ring"], outline="")
    canvas.create_oval(161, 248, 177, 264, fill=c["knob"], outline="")


class PaletteEditor:
    def __init__(self, app, existing: Optional[CustomPalette], taken_names, on_save: Callable[[CustomPalette, Optional[str]], None],
                 start_dark: bool = False):
        self.app, self.on_save, self.taken = app, on_save, list(taken_names)
        self.editing = existing.name if existing else None
        base = existing or CustomPalette.from_accent("", "#CFC3EE")
        self.sets: Dict[str, Dict[str, str]] = {"light": base.colors(False), "dark": base.colors(True)}
        self.mode = "dark" if start_dark else "light"
        t = app.theme
        self.top = tk.Toplevel(app.root)
        self.top.title("Edit palette" if existing else "New palette")
        self.top.configure(bg=t.bg)
        self.top.transient(app.root)
        self.top.resizable(False, False)
        self.name_var = tk.StringVar(value=base.name)
        self.vars: Dict[str, tk.StringVar] = {k: tk.StringVar() for k in KEYS}
        self.swatches: Dict[str, tk.Canvas] = {}
        self._loading = False
        self._build()
        self._load_mode()
        for k, v in self.vars.items():
            v.trace_add("write", lambda *_: self._on_edit())
        self.name_var.trace_add("write", lambda *_: self._refresh_msg())
        try:
            self.top.grab_set()
        except tk.TclError:
            pass

    # ------------------------------------------------------------------ layout
    def _build(self):
        t = self.app.theme
        outer = ttk.Frame(self.top, padding=16)
        outer.grid(row=0, column=0)
        form = ttk.Frame(outer)
        form.grid(row=0, column=0, sticky="n", padx=(0, 18))
        ttk.Label(form, text="PALETTE NAME", style="Muted.TLabel").grid(row=0, column=0, columnspan=3, sticky="w")
        ttk.Entry(form, textvariable=self.name_var, width=26, style="Dialog.TEntry").grid(row=1, column=0, columnspan=3, sticky="ew", pady=(2, 10), ipady=2)
        tog = ttk.Frame(form)
        tog.grid(row=2, column=0, columnspan=3, sticky="w", pady=(0, 8))
        self.light_btn = RoundButton(tog, t, "Light colours", lambda: self._set_mode("light"), padx=12, pady=4)
        self.dark_btn = RoundButton(tog, t, "Dark colours", lambda: self._set_mode("dark"), padx=12, pady=4)
        self.light_btn.grid(row=0, column=0, padx=(0, 6))
        self.dark_btn.grid(row=0, column=1)
        for i, (key, label) in enumerate(FIELDS):
            r = 3 + i
            ttk.Label(form, text=label, style="TLabel").grid(row=r, column=0, sticky="w", pady=3, padx=(0, 10))
            ttk.Entry(form, textvariable=self.vars[key], width=10, style="Dialog.TEntry").grid(row=r, column=1, sticky="w", pady=3, ipady=2)
            sw = tk.Canvas(form, width=30, height=26, highlightthickness=0, bd=0, cursor="hand2")
            sw.grid(row=r, column=2, padx=(8, 0))
            sw.bind("<Button-1>", lambda e, k=key: self.open_picker(k))
            self.swatches[key] = sw
        ttk.Label(form, text="Click a colour square to pick it visually,\nor type a hex code.", style="Muted.TLabel",
                  justify="left").grid(row=3 + len(FIELDS), column=0, columnspan=3, sticky="w", pady=(8, 0))
        RoundButton(form, t, "Auto-fill from Buttons colour", self._autofill, padx=12, pady=4).grid(
            row=4 + len(FIELDS), column=0, columnspan=3, sticky="w", pady=(10, 0))
        side = ttk.Frame(outer)
        side.grid(row=0, column=1, sticky="n")
        ttk.Label(side, text="PREVIEW", style="Muted.TLabel").grid(row=0, column=0, sticky="w")
        self.preview = tk.Canvas(side, width=PREVIEW_W, height=PREVIEW_H, highlightthickness=0, bd=0)
        self.preview.grid(row=1, column=0, pady=(2, 8))
        self.msg = ttk.Label(side, text="", style="Muted.TLabel", wraplength=PREVIEW_W, justify="left")
        self.msg.grid(row=2, column=0, sticky="w")
        row = ttk.Frame(outer)
        row.grid(row=1, column=0, columnspan=2, sticky="e", pady=(14, 0))
        RoundButton(row, t, "Cancel", self.top.destroy, padx=18).grid(row=0, column=0, padx=(0, 8))
        RoundButton(row, t, "Save palette", self._save, kind="primary", padx=20).grid(row=0, column=1)

    def open_picker(self, key: str):
        """Colour area + hue slider + hex box for one colour (updates the field and preview live)."""
        if getattr(self, "_picker_open", False):
            return
        self._picker_open = True
        label = dict(FIELDS)[key]

        def changed(h, k=key):
            self.vars[k].set(h)

        def closed():
            self._picker_open = False

        picker = ColorPicker(self.app, self.top, normalize_hex(self.vars[key].get()) or self.sets[self.mode][key], changed,
                             title=label, anchor=self.swatches[key], on_close=closed)
        self.picker = picker
        return picker

    # ------------------------------------------------------------------ state
    def _set_mode(self, mode: str):
        self._store_current()
        self.mode = mode
        self._load_mode()

    def _store_current(self):
        for k, v in self.vars.items():
            h = normalize_hex(v.get())
            if h:
                self.sets[self.mode][k] = h

    def _load_mode(self):
        self._loading = True
        for k in KEYS:
            self.vars[k].set(self.sets[self.mode][k])
        self._loading = False
        self.light_btn.kind = "primary" if self.mode == "light" else "outline"
        self.dark_btn.kind = "primary" if self.mode == "dark" else "outline"
        self.light_btn.apply_theme(self.app.theme)
        self.dark_btn.apply_theme(self.app.theme)
        self._refresh()

    def _autofill(self):
        accent = normalize_hex(self.vars["accent"].get())
        if not accent:
            self.msg.configure(text="Type a valid Buttons colour first (for example #CFC3EE).")
            return
        self._loading = True
        for k, v in default_colors(accent, self.mode == "dark").items():
            self.vars[k].set(v)
        self._loading = False
        self._on_edit()

    def _on_edit(self):
        if self._loading:
            return
        self._store_current()
        self._refresh()

    def current_palette(self) -> CustomPalette:
        self._store_current()
        return CustomPalette(self.name_var.get().strip(), dict(self.sets["light"]), dict(self.sets["dark"]))

    def _refresh(self):
        pal = CustomPalette(self.name_var.get().strip() or "preview", dict(self.sets["light"]), dict(self.sets["dark"]))
        theme = pal.theme(self.mode == "dark")
        draw_preview(self.preview, theme)
        for k, sw in self.swatches.items():
            h = normalize_hex(self.vars[k].get())
            sw.configure(bg=h or self.app.theme.hover)                       # grey-ish square while the code is invalid
        self._refresh_msg()

    def _refresh_msg(self):
        bad = [lbl for k, lbl in FIELDS if not normalize_hex(self.vars[k].get())]
        if bad:
            self.msg.configure(text="Not a valid hex colour: " + ", ".join(bad) + "  (use e.g. #A1B2C3)", style="Error.TLabel")
            return
        pal = CustomPalette(self.name_var.get().strip() or "preview", dict(self.sets["light"]), dict(self.sets["dark"]))
        warn = contrast_warnings(pal.theme(self.mode == "dark"))
        self.msg.configure(text=("Heads-up: " + "; ".join(warn)) if warn else "Colours look readable.",
                           style="Muted.TLabel")

    def _save(self):
        err = validate_name(self.name_var.get(), self.taken, self.editing)
        if not err:
            bad = [lbl for k, lbl in FIELDS if not normalize_hex(self.vars[k].get())]
            if bad:
                err = "Fix the hex code for: " + ", ".join(bad)
        if err:
            self.msg.configure(text=err, style="Error.TLabel")
            return
        self._store_current()
        for mode in ("light", "dark"):
            if any(not normalize_hex(self.sets[mode].get(k, "")) for k in KEYS):
                self.msg.configure(text="Every colour needs a valid hex code.", style="Error.TLabel")
                return
        pal = self.current_palette()
        self.on_save(pal, self.editing)
        self.top.destroy()
