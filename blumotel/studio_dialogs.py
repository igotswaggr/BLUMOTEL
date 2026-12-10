"""Pop-ups for the Studio interface: the settings menu, Edit details, and Spotify setup."""
from __future__ import annotations

import tkinter as tk
import webbrowser
from typing import Dict

from .studio import Box, Field, Link, Pill, Segmented, Text, Toggle, dim, hair, spaced
from .themes import MODE_DARK, MODE_LIGHT, MODE_SYSTEM


def _pill(app, parent, text, cmd, kind="line", bg="surface", **kw):
    p = Pill(parent, app.theme, text, cmd, kind=kind, k=app.k, bg=bg, **kw)
    p.animate = app.animations_on()
    return p


def _section(parent, app, text, row, top=16):
    Text(parent, app.theme, spaced(text), color="dim", font=("mono", 7), bg="surface").grid(
        row=row, column=0, sticky="w", pady=(int(top * app.k), int(6 * app.k)))


class SettingsMenu:
    """The gear menu: a panel inside the app window, pinned under the gear at the top right (so it moves with
    the window and never sticks out of it). Closes when you click anywhere outside it or press Escape.

    ``right`` = gap from the window's right edge, ``y`` = top of the panel, both in window pixels."""

    def __init__(self, app, right: int, y: int):
        self.app = app
        t, k = app.theme, app.k
        self.closed = False
        top = self.top = tk.Frame(app.root, bg=hair(t), bd=0, highlightthickness=0)
        top.place(relx=1.0, x=-max(0, right), y=max(0, y), anchor="ne")
        top.tkraise()                       # (a Frame: tkraise is the real "raise", unlike on a Canvas)
        body = Box(top, t, "surface")
        body.pack(fill="both", expand=True, padx=1, pady=1)
        inner = Box(body, t, "surface")
        inner.pack(fill="both", expand=True, padx=int(22 * k), pady=int(18 * k))
        inner.columnconfigure(0, weight=1)
        r = 0
        _section(inner, app, "appearance", r, top=0)
        r += 1
        mode = app.mode_var.get()
        self.seg = Segmented(inner, t, ((MODE_DARK, "Night"), (MODE_LIGHT, "Day"), (MODE_SYSTEM, "Match computer")),
                             mode, self._mode, k, bg="surface")
        self.seg.grid(row=r, column=0, sticky="w")
        r += 1
        _section(inner, app, "options", r)
        r += 1
        self.switches: Dict[str, Toggle] = {}
        for key, text, hint in (("export_sound", "Chime when an export finishes", ""),
                                ("auto_search", "Search YouTube right after Fetch", ""),
                                ("auto_copy", "Copy the caption after export", ""),
                                ("animations", "Animations", "Spinning record, button press, pop-ups")):
            row = Box(inner, t, "surface")
            row.grid(row=r, column=0, sticky="ew", pady=int(4 * k))
            row.columnconfigure(0, weight=1)
            r += 1
            Text(row, t, text, font=("body", 10), bg="surface").grid(row=0, column=0, sticky="w")
            if hint:
                Text(row, t, hint, color="muted", font=("body", 8), bg="surface").grid(row=1, column=0, sticky="w")
            sw = Toggle(row, t, app.prefs.get(key) is not False, lambda v, kk=key: app.set_option(kk, v), k)
            sw.grid(row=0, column=1, rowspan=2, padx=(int(18 * k), 0))
            self.switches[key] = sw
        _section(inner, app, "sound sync", r)
        r += 1
        sync = Box(inner, t, "surface")
        sync.grid(row=r, column=0, sticky="ew")
        sync.columnconfigure(3, weight=1)
        r += 1
        _pill(app, sync, "", lambda: self._offset(-20), kind="round", icon="chev_l", height=32).grid(row=0, column=0)
        self.off_var = tk.StringVar()
        Text(sync, t, textvariable=self.off_var, font=("mono_b", 10), bg="surface", anchor="center", width=8).grid(
            row=0, column=1, padx=int(6 * k))
        _pill(app, sync, "", lambda: self._offset(20), kind="round", icon="chev_r", height=32).grid(row=0, column=2)
        self.off_hint = Text(sync, t, "", color="muted", font=("body", 8), bg="surface", wrap=int(170 * k))
        self.off_hint.grid(row=0, column=3, sticky="w", padx=(int(10 * k), 0))
        self._show_offset()
        _section(inner, app, "export folder", r)
        r += 1
        ex = Box(inner, t, "surface")
        ex.grid(row=r, column=0, sticky="ew")
        ex.columnconfigure(0, weight=1)
        r += 1
        Text(ex, t, app.out_var.get(), color="muted", font=("mono", 8), bg="surface", wrap=int(300 * k)).grid(
            row=0, column=0, columnspan=3, sticky="w", pady=(0, int(6 * k)))
        _pill(app, ex, "Change…", lambda: (self.close(), app.choose_output()), height=32, padx=14,
              font=("body", 9)).grid(row=1, column=0, sticky="w")
        _pill(app, ex, "Open", lambda: (self.close(), app.open_output_folder()), height=32, padx=14,
              font=("body", 9)).grid(row=1, column=1, padx=(int(6 * k), 0))
        _section(inner, app, "spotify & updates", r)
        r += 1
        up = Box(inner, t, "surface")
        up.grid(row=r, column=0, sticky="ew")
        up.columnconfigure(2, weight=1)
        r += 1
        _pill(app, up, "Spotify setup", lambda: (self.close(), app.open_spotify_setup()), height=32, padx=14,
              font=("body", 9)).grid(row=0, column=0)
        self.update_btn = _pill(app, up, "Check for updates", lambda: (self.close(), app.check_for_updates()),
                                kind="solid", height=32, padx=14, font=("body", 9))
        self.update_btn.grid(row=0, column=1, padx=(int(6 * k), 0))
        Text(inner, t, app.version_label(), color="dim", font=("mono", 7), bg="surface").grid(
            row=r, column=0, sticky="w", pady=(int(8 * k), 0))
        try:
            app.root.bind_all("<Escape>", lambda e: self.close(), add="+")
            app.root.bind_all("<Button-1>", self._click_anywhere, add="+")
        except (tk.TclError, AttributeError):
            pass

    def _mode(self, value):
        self.app.mode_var.set(value)
        self.app.on_mode()
        self.close()

    def _offset(self, delta):
        v = int(self.app.prefs.get("av_offset_ms") or 0) + delta
        self.app.set_option("av_offset_ms", max(-500, min(500, v)))
        self._show_offset()

    def _show_offset(self):
        v = int(self.app.prefs.get("av_offset_ms") or 0)
        self.off_var.set(f"{v:+d} ms" if v else "0 ms")
        self.off_hint.configure(text="in sync (default)" if v == 0 else
                                ("picture later than sound" if v > 0 else "picture earlier than sound"))

    def _click_anywhere(self, e):
        w = getattr(e, "widget", None)
        while w is not None:                                    # a click inside the panel (or on the gear) stays
            if w is self.top or w is self.app.gear:
                return
            w = getattr(w, "master", None)
        self.close()

    def close(self):
        if self.closed:
            return
        self.closed = True
        try:
            self.app.root.unbind_all("<Button-1>")
            self.app.root.unbind_all("<Escape>")
        except (tk.TclError, AttributeError):
            pass
        try:
            self.top.destroy()
        except tk.TclError:
            pass
        self.app.settings_menu = None


class DetailsDialog:
    """Edit the caption fields (edited values are marked, and Reset to Spotify brings them back)."""

    LABELS = (("title", "Title"), ("artist", "Caption artist"), ("artists", "All artists (Spotify)"),
              ("album", "Album"), ("year", "Year"))

    def __init__(self, app):
        self.app = app
        t, k = app.theme, app.k
        top = self.top = tk.Toplevel(app.root)
        top.title("Edit details")
        top.configure(bg=t.surface)
        top.transient(app.root)
        top.resizable(False, False)
        body = Box(top, t, "surface")
        body.pack(fill="both", expand=True, padx=int(28 * k), pady=int(24 * k))
        body.columnconfigure(0, weight=1)
        Text(body, t, "EDIT DETAILS", font=("display", 20), bg="surface").grid(row=0, column=0, sticky="w")
        Text(body, t, "Spotify filled these in. Anything you change is marked, and goes into the caption.",
             color="muted", font=("body", 9), bg="surface", wrap=int(420 * k)).grid(row=1, column=0, sticky="w",
                                                                                   pady=(int(2 * k), int(12 * k)))
        self.marks = {}
        r = 2
        for key, label in self.LABELS:
            lab = Text(body, t, spaced(label), color="dim", font=("mono", 7), bg="surface")
            lab.grid(row=r, column=0, sticky="w", pady=(int(12 * k), 0))
            self.marks[key] = lab
            f = Field(body, t, app._field_vars[key], font=("body", 12), bg="surface", k=k, width=40)
            f.grid(row=r + 1, column=0, sticky="ew")
            r += 2
        btns = Box(body, t, "surface")
        btns.grid(row=r, column=0, sticky="ew", pady=(int(22 * k), 0))
        btns.columnconfigure(0, weight=1)
        self.reset = _pill(app, btns, "Reset to Spotify", app.reset_fields, height=38, padx=16, font=("body", 10))
        self.reset.grid(row=0, column=1, padx=(0, int(8 * k)))
        _pill(app, btns, "Done", self.close, kind="solid", height=38, padx=20, font=("soft", 10)).grid(row=0, column=2)
        self._traces = []
        for key, var in app._field_vars.items():
            var.trace_add("write", lambda *_: self._refresh())
        self._refresh()
        top.bind("<Escape>", lambda e: self.close())
        top.bind("<Return>", lambda e: self.close())

    def _refresh(self):
        try:
            if self.top.winfo_exists() == 0:
                return
        except tk.TclError:
            return
        app = self.app
        any_edit = False
        for key, label in self.LABELS:
            edited = bool(app.baseline) and app._field_vars[key].get().strip() != app.baseline.get(key, "").strip()
            any_edit = any_edit or edited
            try:
                self.marks[key].configure(text=spaced(label) + ("   •  E D I T E D" if edited else ""))
                self.marks[key].set_color("accent" if edited else "dim")
            except tk.TclError:
                pass
        try:
            self.reset.set_enabled(any_edit)
        except tk.TclError:
            pass

    def close(self):
        try:
            self.top.destroy()
        except tk.TclError:
            pass


class SetupDialog:
    """Spotify setup: which keys were found, the playlist sign-in address, and shortcuts."""

    def __init__(self, app, status: Dict[str, bool], redirect: str, signed_in: bool, env_path: str):
        self.app = app
        t, k = app.theme, app.k
        top = self.top = tk.Toplevel(app.root)
        top.title("Spotify setup")
        top.configure(bg=t.surface)
        top.transient(app.root)
        body = Box(top, t, "surface")
        body.pack(fill="both", expand=True, padx=int(28 * k), pady=int(24 * k))
        body.columnconfigure(0, weight=1)
        Text(body, t, "SPOTIFY SETUP", font=("display", 20), bg="surface").grid(row=0, column=0, sticky="w")
        Text(body, t, "BLUMOTEL reads your keys from the .env file in its folder:", color="muted", font=("body", 10),
             bg="surface").grid(row=1, column=0, sticky="w", pady=(int(4 * k), 0))
        Text(body, t, env_path, color="dim", font=("mono", 8), bg="surface", wrap=int(520 * k)).grid(
            row=2, column=0, sticky="w")
        box = Box(body, t, "surface")
        box.grid(row=3, column=0, sticky="ew", pady=(int(16 * k), 0))
        box.columnconfigure(0, weight=1)
        rows = (("SPOTIFY_CLIENT_ID", "Spotify Client ID", False), ("SPOTIFY_CLIENT_SECRET", "Spotify Client Secret", False),
                ("YOUTUBE_API_KEY", "YouTube API key (optional)", True))
        for i, (key, text, optional) in enumerate(rows):
            Text(box, t, text, font=("body", 11), bg="surface").grid(row=i, column=0, sticky="w", pady=int(4 * k))
            found = status.get(key)
            Text(box, t, "found ✓" if found else ("not set" if optional else "missing"),
                 color="accent" if found else ("muted" if optional else "error"), font=("mono_b", 9),
                 bg="surface").grid(row=i, column=1, sticky="e")
        ready = status.get("SPOTIFY_CLIENT_ID") and status.get("SPOTIFY_CLIENT_SECRET")
        Text(body, t, "Song links are ready to use." if ready else
             "Create an app at developer.spotify.com/dashboard, copy its Client ID and Client Secret into .env, "
             "save, then click Fetch.", color="accent" if ready else "muted", font=("body", 10), bg="surface",
             wrap=int(520 * k)).grid(row=4, column=0, sticky="w", pady=(int(10 * k), 0))
        Text(body, t, spaced("for playlist links"), color="dim", font=("mono", 7), bg="surface").grid(
            row=5, column=0, sticky="w", pady=(int(20 * k), int(4 * k)))
        Text(body, t, "In your Spotify app's settings, add this Redirect URI and save. You sign in once in your browser.",
             font=("body", 10), bg="surface", wrap=int(520 * k)).grid(row=6, column=0, sticky="w")
        code = Box(body, t, "surface")
        code.grid(row=7, column=0, sticky="ew", pady=(int(8 * k), 0))
        code.columnconfigure(0, weight=1)
        Text(code, t, redirect, font=("mono_b", 10), bg="surface").grid(row=0, column=0, sticky="w")
        _pill(app, code, "Copy", lambda: self._copy(redirect), height=32, padx=14, font=("body", 9)).grid(row=0, column=1)
        Text(body, t, ("Signed in to Spotify ✓" if signed_in else "Not signed in yet") +
             " · Spotify only shares songs from playlists you own or collaborate on.", color="muted",
             font=("body", 9), bg="surface", wrap=int(520 * k)).grid(row=8, column=0, sticky="w", pady=(int(10 * k), 0))
        btns = Box(body, t, "surface")
        btns.grid(row=9, column=0, sticky="e", pady=(int(20 * k), 0))
        from .config import app_dir
        _pill(app, btns, "Open BLUMOTEL folder", lambda: app.open_folder(app_dir()), height=38, padx=14,
              font=("body", 10)).grid(row=0, column=0, padx=(0, int(8 * k)))
        _pill(app, btns, "Spotify dashboard", lambda: webbrowser.open("https://developer.spotify.com/dashboard"),
              height=38, padx=14, font=("body", 10)).grid(row=0, column=1, padx=(0, int(8 * k)))
        _pill(app, btns, "Done", self.close, kind="solid", height=38, padx=20, font=("soft", 10)).grid(row=0, column=2)
        top.bind("<Escape>", lambda e: self.close())

    def _copy(self, text):
        self.app._copy_text(text)
        self.app.set_status("Redirect URI copied.")

    def close(self):
        try:
            self.top.destroy()
        except tk.TclError:
            pass
