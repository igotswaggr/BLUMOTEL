"""BLUMOTEL - Tkinter user interface.

All slow work (Spotify, yt-dlp, FFmpeg) runs on worker threads through ``TaskRunner``; callbacks
come back on the UI thread. Pure logic lives in the other modules and is unit tested.
"""
from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
import webbrowser
from io import BytesIO
from pathlib import Path
from typing import Dict, Optional

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from . import APP_NAME, fonts
from .artwork import fetch_cover, fetch_image_bytes, prepare_custom_cover
from .captions import append_caption
from .config import Preferences, app_data_dir, app_dir, default_output_dir, ensure_env_template, env_file_path, load_env, resource_path
from .layout import MIN_HEIGHT, MIN_WIDTH, WEIGHTS, LayoutSpec, choose_spec, layout_for, required_size
from .media import (FFMPEG_HELP, MODE_COVER, MODE_VIDEO, MediaError, MediaInfo, find_tool, plan_export,
                    probe_media, run_export, safe_filename, start_preview)
from .custom_palettes import CustomPalette
from .metadata import MAX_SUFFIX_LEN, TrackMetadata, build_caption, filter_tracks, parse_spotify_link
from .palette_editor import PaletteEditor
from .player import DECODE_BOX, ClipPlayer, fit_size, grab_frame
from . import sound, updater
from .spotify_auth import AuthError, SpotifyUserAuth
from . import splash as splash_plan
from .spotify import PlaylistInfo, SpotifyClient, SpotifyError
from .tasks import TaskRunner
from .themes import (ALL_PALETTE_NAMES, MODE_SYSTEM, MODES, Theme, blend_themes, build_theme, detect_system_dark,
                     detect_taskbar_dark, mix,
                     rainbow_fill, rainbow_text_color, resolve_dark)
from .timeline import ClipRange, format_time, to_ms
from .setup_help import setup_message
from .bubbles import BubbleTheme, round_corners
from .widgets import CardBadge, ReflowRow, RoundButton, RoundedPanel, ScrollArea, WaveText, Well, WrapLabel
from .youtube import (DownloadCancelled, VideoResult, YouTubeError, download_media, search_api, search_ytdlp,
                      stream_url)

try:
    from PIL import Image, ImageTk
except ImportError:  # pragma: no cover
    Image = ImageTk = None

STEP_CHOICES = {"1 second": 1000, "0.1 second": 100, "0.01 second": 10, "1 millisecond": 1}
FIELD_LABELS = {"title": "Title", "artist": "Caption artist", "artists": "All artists (Spotify)",
                "album": "Album", "year": "Year"}
RAINBOW_SPEED = 0.07          # colour cycles per second
RAINBOW_FPS_MS = 66
THEME_FADE_STEPS, THEME_FADE_MS = 11, 24
PLAYLIST_BOX_H = 260
END_FRAME_BACK = 0.045        # seconds before the End point that the viewer shows
WEBSITE = "https://x.com/blumotel"
LOGO_SCALES = (1.0, 1.06, 1.12)     # hover zoom steps
LEGAL_NOTE = ("Only download media you are authorised to use. Availability depends on YouTube and its terms; "
              "some videos cannot be downloaded.")


class App:
    def __init__(self, root: tk.Tk, prefs: Optional[Preferences] = None, env: Optional[Dict[str, str]] = None,
                 spotify: Optional[SpotifyClient] = None, runner: Optional[TaskRunner] = None,
                 splash: bool = True, auth: Optional[SpotifyUserAuth] = None):
        self.root = root
        self._splash_on = splash
        if splash:
            try:
                root.attributes("-alpha", 0.0)      # invisible until the start-up animation runs
            except tk.TclError:
                self._splash_on = False
        self.prefs = prefs or Preferences()
        self.env = env if env is not None else load_env()
        self.spotify = spotify or SpotifyClient(self.env.get("SPOTIFY_CLIENT_ID", ""),
                                                self.env.get("SPOTIFY_CLIENT_SECRET", ""))
        self.runner = runner or TaskRunner()
        self.auth = auth or SpotifyUserAuth(self.env.get("SPOTIFY_CLIENT_ID", ""), app_data_dir() / "spotify_login.json")
        self.playlist: Optional[PlaylistInfo] = None
        self._logo_frames = []
        self._logo_idx, self._logo_target, self._logo_job = 0, 0, None
        self.overlay = None
        self._tween_job = None
        self._rb_job = None
        self._rb_labels, self._rb_buttons = [], []
        self._theme_ready = False
        self._popdown_bound = set()
        self._pl_indexes = []
        self.track: Optional[TrackMetadata] = None
        self.results = []
        self.selected: Optional[VideoResult] = None
        self.media: Optional[MediaInfo] = None
        self.cover_path: Optional[Path] = None
        self.custom_cover: Optional[Path] = None          # picture chosen from this computer (overrides the album cover)
        self.custom_cover_name = ""
        self.clip = ClipRange()
        self.baseline: Dict[str, str] = {}
        self.cancel = threading.Event()
        self.preview_proc: Optional[subprocess.Popen] = None     # ffplay window for "Play preview" of a YouTube result
        self.player = ClipPlayer()                              # in-app clip preview (picture in the card + sound)
        self._play_job = None
        self._decode_size = None                                # (w, h) frames are decoded at for this media
        self._view_frame = None                                 # last frame shown (PIL image), re-fitted on resize
        self._view_photo = None
        self._view_mask = {}
        self._scrub_target: Optional[float] = None
        self._scrub_busy = False
        self._scrub_job = None
        self._scrub_token = 0
        self._last_export: Optional[Path] = None
        self._pending_search = False
        self._guard = False
        self._busy = set()
        self._photos: Dict[str, object] = {}
        self._cover_img = None
        self._thumb_token = 0
        self._cfg_job = None
        self._spec: Optional[LayoutSpec] = None
        self._cards = []
        self._combos = []
        self._last_dark: Optional[bool] = None
        self.theme: Theme = build_theme(self.prefs.get("palette"), False, self.prefs.custom_palettes())

        root.title(APP_NAME)
        root.minsize(MIN_WIDTH, MIN_HEIGHT)
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        root.geometry(f"{min(1240, sw - 80)}x{min(800, sh - 100)}")
        fonts.register_fonts()
        fonts.resolve_families(root)
        self._set_icon()
        self._make_vars()
        for cls in ("TEntry", "TCombobox"):             # text boxes and drop-downs use the body font, like labels
            root.option_add(f"*{cls}.font", (fonts.BODY, 12))
        root.option_add("*TCombobox*Listbox.font", (fonts.BODY, 12))
        self.style = ttk.Style(root)
        self.style.theme_use("clam")
        self.bubbles = BubbleTheme(root, self.style, scale=self._screen_scale())
        self.bubbles.install(self.theme)          # rounded entries, drop-downs, lists, sliders (falls back to flat clam)
        self._build_ui()
        self.apply_theme()
        self._theme_ready = True
        root.bind("<Configure>", self._on_configure)
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        if sys.platform == "darwin":
            try:
                root.createcommand("tk::mac::Quit", self.on_close)         # Cmd+Q / app menu Quit
            except tk.TclError:
                pass
        root.after(50, self._pump)
        root.after(3000, self._poll_system_theme)
        root.after(800, self._announce_update)
        root.after(120, lambda: self._relayout(force=True))
        root.after(600, self._tick_minsize)
        self._sync_clip()
        self.update_caption()
        self.set_status("Ready - paste a Spotify song or playlist link and click Fetch Track.")
        self._start_splash()

    # ------------------------------------------------------------------ variables
    def _make_vars(self):
        P = self.prefs
        self.palette_var = tk.StringVar(value=P.get("palette"))   # built-in or custom palette name
        self.mode_var = tk.StringVar(value=P.get("mode"))          # Light / Dark / Match computer settings
        self.url_var = tk.StringVar()
        self.title_var, self.artist_var = tk.StringVar(), tk.StringVar()
        self.artists_var, self.album_var, self.year_var = tk.StringVar(), tk.StringVar(), tk.StringVar()
        self.suffix_var = tk.StringVar(value=P.get("suffix"))
        self.query_var = tk.StringVar()
        self.export_mode_var = tk.StringVar(value=P.get("export_mode"))
        self.out_var = tk.StringVar(value=P.get("output_dir") or default_output_dir())
        step_label = next((k for k, v in STEP_CHOICES.items() if v == P.get("fine_step_ms")), "0.1 second")
        self.step_var = tk.StringVar(value=step_label)
        self.caption_var = tk.StringVar()
        self.status_var = tk.StringVar()
        self.media_var = tk.StringVar(value="No media selected yet")
        self.info_var = tk.StringVar(value="Source \u2014   Clip \u2014")
        self.start_var, self.end_var = tk.DoubleVar(value=0.0), tk.DoubleVar(value=0.0)
        self.start_txt, self.end_txt = tk.StringVar(value=format_time(0)), tk.StringVar(value=format_time(0))
        self.yt_title_var = tk.StringVar(value="No video selected")
        self.yt_meta_var = tk.StringVar(value="Search, then click a result to see its thumbnail and details.")
        self._field_vars = {"title": self.title_var, "artist": self.artist_var, "artists": self.artists_var,
                            "album": self.album_var, "year": self.year_var}
        for v in self._field_vars.values():
            v.trace_add("write", lambda *_: self._on_field_edit())
        self.suffix_var.trace_add("write", lambda *_: self._on_suffix())
        self.out_var.trace_add("write", lambda *_: self.prefs.update(output_dir=self.out_var.get()))
        self.export_mode_var.trace_add("write", lambda *_: self._on_export_mode())

    def _screen_scale(self) -> float:
        """Screen scale factor vs. 96 dpi, so the rounded images match the (DPI-scaled) fonts."""
        try:
            return max(1.0, float(self.root.winfo_fpixels("1i")) / 96.0)
        except Exception:
            return 1.0

    # ----------------------------------------------------------------------- icon
    def icon_files(self, dark: bool):
        """Icon images (largest first) for a dark or light taskbar/Dock.

        Windows: the bare B - white on a dark taskbar, black on a light one (big + small sizes, the small ones
        drawn with a single bead so they stay crisp). macOS: the Dock shows tiles, so a dark or light tile."""
        if sys.platform == "darwin":
            return ["tile_dark.png" if dark else "tile_light.png"]
        tone = "dark" if dark else "light"
        return [f"icon_{tone}.png", f"icon_{tone}_32.png", f"icon_{tone}_16.png"]

    def _set_icon(self, force: bool = False):
        """Window/taskbar/Dock icon that follows the computer's appearance (re-checked every few seconds)."""
        if sys.platform == "win32" and not getattr(self, "_appid_set", False):
            self._appid_set = True
            try:
                import ctypes
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("BLUMOTEL.App")
            except Exception:
                pass
        dark = detect_taskbar_dark()
        if dark is None:
            dark = self.current_dark() if hasattr(self, "mode_var") else False
        if not force and dark == getattr(self, "_icon_dark", None):
            return
        self._icon_dark = dark
        try:
            if Image and ImageTk:
                photos = [ImageTk.PhotoImage(Image.open(resource_path("assets", n)).convert("RGBA"))
                          for n in self.icon_files(dark)]
                self._photos["icon"] = photos                       # keep references alive
                self.root.iconphoto(True, *photos)
                return
        except Exception:
            pass
        try:
            self.root.iconbitmap(default=str(resource_path("assets", "icon.ico")))
        except Exception:
            pass

    # ------------------------------------------------------------------- UI build
    def _card(self, parent, title: str):
        card = RoundedPanel(parent, self.theme)
        self._cards.append(card)
        card.badge = CardBadge(card.body, self.theme, title)          # numbered bubble + section name
        card.badge.grid(row=0, column=0, sticky="w", pady=(0, 10))
        return card

    def _btn(self, parent, text, command, kind="outline", **kw):
        b = RoundButton(parent, self.theme, text, command, kind=kind, **kw)
        b.animate = self.animations_on()
        return b

    def animations_on(self) -> bool:
        return bool(self.prefs.get("animations"))

    def _combo(self, parent, var, values, width, on_select, style="TCombobox"):
        cb = ttk.Combobox(parent, textvariable=var, values=list(values), state="readonly", width=width, style=style)
        cb.bind("<<ComboboxSelected>>", lambda e: on_select())
        self._combos.append(cb)
        return cb

    def _build_ui(self):
        r = self.root
        r.columnconfigure(0, weight=1)
        r.rowconfigure(2, weight=1)

        # ---- header: brand (top-left) + palette / appearance
        self.header = ttk.Frame(r)
        self.header.grid(row=0, column=0, sticky="ew")
        self.header.columnconfigure(1, weight=1)
        self.logo_box = ttk.Frame(self.header)
        self.logo_box.grid(row=0, column=0, padx=(0, 12))
        self.logo_box.grid_propagate(False)
        self.logo_label = ttk.Label(self.logo_box, cursor="hand2")
        self.logo_label.place(relx=0.5, rely=0.5, anchor="center")
        self.logo_label.bind("<Enter>", lambda e: self._logo_hover(True))
        self.logo_label.bind("<Leave>", lambda e: self._logo_hover(False))
        self.logo_label.bind("<Button-1>", lambda e: self.open_website())
        self.brand = WaveText(self.header, self.theme, "BLUMOTEL", size=22)
        self.brand.grid(row=0, column=1, sticky="w")
        pick = ttk.Frame(self.header)
        pick.grid(row=0, column=2, sticky="e")
        ttk.Label(pick, text="Palette", style="Muted.TLabel").grid(row=0, column=0, padx=(0, 6))
        self.palette_combo = self._combo(pick, self.palette_var, self.palette_values(), 16, self.on_palette, style="Header.TCombobox")
        self.palette_combo.grid(row=0, column=1, padx=(0, 6))
        self.add_pal_btn = self._btn(pick, "+", self.new_palette, padx=11, pady=3, min_width=34)
        self.add_pal_btn.grid(row=0, column=2, padx=(0, 4))
        self.edit_pal_btn = self._btn(pick, "Edit", self.edit_palette, padx=10, pady=3)
        self.edit_pal_btn.grid(row=0, column=3, padx=(0, 4))
        self.del_pal_btn = self._btn(pick, "Delete", self.delete_palette, padx=10, pady=3)
        self.del_pal_btn.grid(row=0, column=4, padx=(0, 14))
        ttk.Label(pick, text="Appearance", style="Muted.TLabel").grid(row=0, column=5, padx=(0, 6))
        self._combo(pick, self.mode_var, MODES, 22, self.on_mode, style="Header.TCombobox").grid(row=0, column=6)

        # ---- Spotify card
        self.spotify_card = self._card(r, "01  SPOTIFY TRACK")
        self.spotify_card.grid(row=1, column=0, sticky="ew")
        sb = self.spotify_card.body
        sb.columnconfigure(0, weight=1)
        row = ReflowRow(sb)
        row.grid(row=1, column=0, sticky="ew")
        self.url_entry = ttk.Entry(row, textvariable=self.url_var, width=10)
        self.url_entry.bind("<Return>", lambda e: self.fetch_track())
        row.add(self.url_entry, stretch=True, min_width=220)
        self.fetch_btn = row.add(self._btn(row, "Fetch Track", self.fetch_track, kind="primary", padx=22, pady=9))
        self.setup_btn = row.add(self._btn(row, "Spotify setup", self.open_spotify_setup))

        grid = ttk.Frame(sb, style="Card.TFrame")
        grid.grid(row=2, column=0, sticky="ew", pady=(10, 0))
        for c, w in enumerate((4, 3, 1)):
            grid.columnconfigure(c, weight=w)
        self.field_labels: Dict[str, ttk.Label] = {}
        layout = [("title", 0, 0, 1), ("artist", 0, 1, 1), ("year", 0, 2, 1), ("artists", 2, 0, 2), ("album", 2, 2, 1)]
        for key, rr, cc, span in layout:
            lbl = ttk.Label(grid, text=FIELD_LABELS[key], style="CardMuted.TLabel")
            lbl.grid(row=rr, column=cc, columnspan=span, sticky="w", padx=(0, 8))
            ent = ttk.Entry(grid, textvariable=self._field_vars[key], width=6)
            ent.grid(row=rr + 1, column=cc, columnspan=span, sticky="ew", padx=(0, 8), pady=(2, 8), ipady=2)
            self.field_labels[key] = lbl
        grid.columnconfigure(2, weight=2)
        note = ReflowRow(sb)
        note.grid(row=3, column=0, sticky="ew")
        note.add(WrapLabel(note, text="Spotify supplies the caption: title, artists, album, year and cover. "
                                      "Edited values are marked.", style="CardMuted.TLabel"), stretch=True, min_width=200)
        self.reset_btn = note.add(self._btn(note, "Reset to Spotify", self.reset_fields, padx=12, pady=4))
        self.reset_btn.set_enabled(False)
        self._build_playlist_area(sb)

        # The cards live in a scroll area: if the screen is too short for them, it scrolls instead of cutting off.
        self.main_area = ScrollArea(r, self.theme)
        self.main_area.grid(row=2, column=0, sticky="nsew")
        self.main = self.main_area.body
        self._build_youtube_card()
        self._build_clip_card()
        self._build_caption_card()

        # ---- status bar
        self.status_bar = ttk.Frame(r)
        self.status_bar.grid(row=3, column=0, sticky="ew")
        self.status_bar.columnconfigure(0, weight=1)
        self.status_label = WrapLabel(self.status_bar, textvariable=self.status_var, style="Muted.TLabel", min_chars=20)
        self.status_label.grid(row=0, column=0, sticky="ew")
        self.progress = ttk.Progressbar(self.status_bar, mode="determinate", maximum=1.0, length=170)
        self.progress.grid(row=0, column=1, padx=(10, 0))
        self.cancel_btn = self._btn(self.status_bar, "Cancel", self.cancel_task, padx=12, pady=3)
        self.cancel_btn.grid(row=0, column=2, padx=(8, 0))
        self.cancel_btn.grid_remove()

    def _list_well(self, parent, columns, height):
        """A rounded inset well holding a Treeview + scrollbar. Returns (container, tree)."""
        box = ttk.Frame(parent, style="Card.TFrame")
        box.columnconfigure(0, weight=1)
        box.rowconfigure(0, weight=1)
        box.grid_propagate(False)                       # the list must never dictate the card's size
        box.configure(width=10, height=height)
        well = Well(box, self.theme)
        well.grid(row=0, column=0, sticky="nsew")
        body = well.body
        body.columnconfigure(0, weight=1)
        body.rowconfigure(0, weight=1)
        tree = ttk.Treeview(body, columns=[c[0] for c in columns], show="headings", selectmode="browse", height=4)
        for col, text, w, stretch, anchor in columns:
            tree.heading(col, text=text)
            tree.column(col, width=w, minwidth=40, stretch=stretch, anchor=anchor)
        sbar = ttk.Scrollbar(body, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=sbar.set)
        tree.grid(row=0, column=0, sticky="nsew")
        sbar.grid(row=0, column=1, sticky="ns", padx=(4, 0))
        return box, tree

    def _build_youtube_card(self):
        self.yt_card = self._card(self.main, "02  YOUTUBE SOURCE")
        b = self.yt_card.body
        b.columnconfigure(0, weight=1)
        b.rowconfigure(2, weight=1)
        srow = ReflowRow(b)
        srow.grid(row=1, column=0, sticky="ew")
        e = ttk.Entry(srow, textvariable=self.query_var, width=10)
        e.bind("<Return>", lambda ev: self.search_youtube())
        srow.add(e, stretch=True, min_width=180)
        self.search_btn = srow.add(self._btn(srow, "Search YouTube", self.search_youtube, kind="primary"))

        tf, self.tree = self._list_well(b, (("title", "Video", 160, True, "w"), ("channel", "Channel", 110, False, "w"),
                                            ("length", "Length", 60, False, "e")), 150)
        tf.grid(row=2, column=0, sticky="nsew", pady=(10, 10))
        self.tree.bind("<<TreeviewSelect>>", lambda ev: self.on_select_result())

        pv = ttk.Frame(b, style="Card.TFrame")
        pv.grid(row=3, column=0, sticky="ew")
        pv.columnconfigure(1, weight=1)
        self.thumb_label = ttk.Label(pv, style="CardMuted.TLabel", anchor="center")
        self.thumb_label.grid(row=0, column=0, rowspan=2, sticky="n", padx=(0, 12))
        self.yt_title_lbl = WrapLabel(pv, textvariable=self.yt_title_var, style="CardBold.TLabel", min_chars=12)
        self.yt_title_lbl.grid(row=0, column=1, sticky="new")
        self.yt_meta_lbl = WrapLabel(pv, textvariable=self.yt_meta_var, style="CardMuted.TLabel", min_chars=12)
        self.yt_meta_lbl.grid(row=1, column=1, sticky="new", pady=(2, 6))
        btns = ReflowRow(pv)
        btns.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(4, 0))
        self.open_btn = btns.add(self._btn(btns, "Open in browser", self.open_in_browser, padx=12, pady=5))
        self.play_btn = btns.add(self._btn(btns, "Play preview", self.play_stream_preview, padx=12, pady=5))
        self.download_btn = btns.add(self._btn(btns, "Download source", self.download_selected, kind="primary", padx=14, pady=5))
        self.legal_lbl = WrapLabel(b, text=LEGAL_NOTE, style="CardMuted.TLabel")
        self.legal_lbl.grid(row=4, column=0, sticky="ew", pady=(8, 0))

    def _slider_row(self, parent, row, label, var, txt_var, which):
        ttk.Label(parent, text=label, style="CardMuted.TLabel").grid(row=row, column=0, sticky="w")
        ttk.Label(parent, textvariable=txt_var, style="Time.TLabel").grid(row=row, column=1, columnspan=3, sticky="e")
        left = self._btn(parent, "\u25C0", lambda: self._nudge(which, -1), padx=8, pady=2, min_width=36)
        right = self._btn(parent, "\u25B6", lambda: self._nudge(which, +1), padx=8, pady=2, min_width=36)
        sc = ttk.Scale(parent, from_=0, to=1, orient="horizontal", variable=var, length=60,
                       command=(self._on_start_scale if which == "start" else self._on_end_scale))
        left.grid(row=row + 1, column=0, padx=(0, 6), pady=(2, 8))
        sc.grid(row=row + 1, column=1, columnspan=2, sticky="ew", pady=(2, 8))
        right.grid(row=row + 1, column=3, padx=(6, 0), pady=(2, 8))
        for seq, delta in (("<Left>", -1), ("<Right>", 1), ("<Shift-Left>", -10), ("<Shift-Right>", 10),
                           ("<Down>", -1), ("<Up>", 1), ("<Prior>", 10), ("<Next>", -10)):
            sc.bind(seq, lambda e, d=delta: self._key_nudge(which, d))
        sc.bind("<Home>", lambda e: self._jump(which, "min"))
        sc.bind("<End>", lambda e: self._jump(which, "max"))
        sc.bind("<Button-1>", lambda e: sc.focus_set(), add="+")
        return sc, left, right

    def _build_clip_card(self):
        self.clip_card = self._card(self.main, "03  CLIP & EXPORT")
        b = self.clip_card.body
        b.columnconfigure(1, weight=1)
        mrow = ReflowRow(b)
        mrow.grid(row=1, column=0, columnspan=4, sticky="ew")
        self.media_lbl = mrow.add(WrapLabel(mrow, textvariable=self.media_var, style="Card.TLabel", min_chars=14),
                                  stretch=True, min_width=120)
        mrow.add(self._btn(mrow, "Use local file\u2026", self.choose_local, padx=12, pady=4))
        # in-app viewer: shows the frame at the Start/End handle while trimming and plays the preview
        self.view_box = ttk.Frame(b, style="Card.TFrame")
        self.view_box.grid(row=2, column=0, columnspan=4, sticky="ew", pady=(10, 0))
        self.view_box.columnconfigure(0, weight=1)
        self.viewer = ttk.Label(self.view_box, style="CardMuted.TLabel", anchor="center")
        self.viewer.grid(row=0, column=0, sticky="n")
        self.view_var = tk.StringVar(value="")
        self.view_lbl = ttk.Label(self.view_box, textvariable=self.view_var, style="CardMuted.TLabel", anchor="center")
        self.view_lbl.grid(row=1, column=0, sticky="n", pady=(4, 0))
        self.view_box.grid_remove()                     # appears once a file is loaded
        WrapLabel(b, textvariable=self.info_var, style="CardMuted.TLabel").grid(row=3, column=0, columnspan=4, sticky="ew", pady=(4, 8))
        self.start_scale, self.start_l, self.start_r = self._slider_row(b, 4, "Start", self.start_var, self.start_txt, "start")
        self.end_scale, self.end_l, self.end_r = self._slider_row(b, 6, "End", self.end_var, self.end_txt, "end")
        frow = ReflowRow(b)
        frow.grid(row=8, column=0, columnspan=4, sticky="ew")
        frow.add(ttk.Label(frow, text="Fine step", style="CardMuted.TLabel"))
        frow.add(self._combo(frow, self.step_var, STEP_CHOICES, 12, self._on_step))
        frow.add(WrapLabel(frow, text="Click a slider, then use the arrow keys (Shift = 10x)", style="CardMuted.TLabel"),
                 stretch=True, newline=True)
        ttk.Label(b, text="Output", style="CardMuted.TLabel").grid(row=9, column=0, columnspan=4, sticky="w", pady=(10, 0))
        self._combo(b, self.export_mode_var, (MODE_COVER, MODE_VIDEO), 14, lambda: None).grid(row=10, column=0, columnspan=4, sticky="ew", pady=(2, 6))
        orow = ReflowRow(b)
        orow.grid(row=11, column=0, columnspan=4, sticky="ew")
        orow.add(ttk.Entry(orow, textvariable=self.out_var, width=8), stretch=True, min_width=140)
        orow.add(self._btn(orow, "Browse\u2026", self.choose_output, padx=12, pady=4))
        self.open_out_btn = orow.add(self._btn(orow, "Open folder", self.open_output_folder, padx=12, pady=4))
        brow = ReflowRow(b)
        brow.grid(row=12, column=0, columnspan=4, sticky="ew", pady=(10, 0))
        self.preview_btn = brow.add(self._btn(brow, "Preview clip", self.preview_clip, min_width=130), stretch=True)
        self.export_btn = brow.add(self._btn(brow, "Export MP4", self.export, kind="primary", pady=9, min_width=130), stretch=True)

    def _build_caption_card(self):
        self.cap_card = self._card(self.main, "04  CAPTION & COVER")
        b = self.cap_card.body
        b.columnconfigure(0, weight=1)
        self.caption_lbl = WrapLabel(b, textvariable=self.caption_var, style="Caption.TLabel", min_chars=12)
        self.caption_lbl.grid(row=1, column=0, sticky="ew")
        self._btn(b, "Copy caption", self.copy_caption, padx=14).grid(row=2, column=0, sticky="w", pady=(8, 10))
        WrapLabel(b, text="Add suffix (replaces \u2605; empty = none)", style="CardMuted.TLabel").grid(row=3, column=0, sticky="ew")
        ttk.Entry(b, textvariable=self.suffix_var, width=8).grid(row=4, column=0, sticky="w", pady=(2, 6), ipady=2)
        self.cap_note = WrapLabel(b, text="Each export adds one line to captions.txt in the output folder.", style="CardMuted.TLabel")
        self.cap_note.grid(row=5, column=0, sticky="ew")
        self.cover_src_var = tk.StringVar(value="Cover: Spotify album cover")
        self.cover_src_lbl = WrapLabel(b, textvariable=self.cover_src_var, style="Card.TLabel")
        self.cover_src_lbl.grid(row=6, column=0, sticky="ew", pady=(12, 4))
        crow = ReflowRow(b)
        crow.grid(row=7, column=0, sticky="ew")
        self.custom_cover_btn = crow.add(self._btn(crow, "Custom cover\u2026", self.choose_custom_cover, padx=12, pady=5))
        self.spotify_cover_btn = crow.add(self._btn(crow, "Use Spotify cover", self.use_spotify_cover, padx=12, pady=5))
        self.spotify_cover_btn.set_enabled(False)
        self.cover_label = WrapLabel(b, style="CardMuted.TLabel", anchor="center", justify="center", min_chars=10,
                                     text="The cover appears here after you fetch a track.")
        self.cover_label.grid(row=8, column=0, sticky="n", pady=(10, 0))

    # ------------------------------------------------------------------- theming
    def current_dark(self) -> bool:
        mode = self.mode_var.get()
        return resolve_dark(mode, detect_system_dark() if mode == MODE_SYSTEM else None)

    def apply_theme(self, animate: bool = False):
        """Repaint everything for the chosen palette/mode; ``animate`` cross-fades from the current colours."""
        dark = self.current_dark()
        target = build_theme(self.palette_var.get(), dark, self.prefs.custom_palettes())
        self._last_dark = dark
        self._cancel_fade()
        if animate and self._theme_ready and self.animations_on() and target != self.theme:
            self._start_theme_fade(self.theme, target)
        else:
            self._paint_theme(target, dark, final=True)

    def _cancel_fade(self):
        if self._tween_job is not None:
            try:
                self.root.after_cancel(self._tween_job)
            except tk.TclError:
                pass
            self._tween_job = None

    def _start_theme_fade(self, a: Theme, b: Theme):
        frames = [splash_plan.smooth((i + 1) / THEME_FADE_STEPS) for i in range(THEME_FADE_STEPS)]
        self._fade_i = 0

        def step():
            self._tween_job = None
            k = self._fade_i
            self._fade_i += 1
            last = k >= len(frames) - 1
            self._paint_theme(b if last else blend_themes(a, b, frames[k]), b.dark, final=last)
            if k == len(frames) // 2 and not last:
                self._update_logo(b.dark)               # swap the black/white logo at the midpoint of the fade
            if not last:
                self._tween_job = self.root.after(THEME_FADE_MS, step)

        step()

    def _paint_theme(self, t: Theme, dark: bool, final: bool = True):
        self.theme = t
        self.root.configure(bg=t.bg)
        s, H, B = self.style, fonts.HEAD, fonts.BODY
        s.configure(".", background=t.bg, foreground=t.text, font=(B, 12), bordercolor=t.bg, focuscolor=t.bg)
        s.configure("TFrame", background=t.bg)
        s.configure("Card.TFrame", background=t.surface)
        s.configure("Well.TFrame", background=t.bg)           # inside the rounded list wells
        for name, bg, fg, font in (("TLabel", t.bg, t.text, (B, 12)), ("Muted.TLabel", t.bg, t.muted, (B, 12)),
                                   ("Error.TLabel", t.bg, t.error, (B, 12)), ("Card.TLabel", t.surface, t.text, (B, 12)),
                                   ("CardMuted.TLabel", t.surface, t.muted, (B, 12)),
                                   ("CardBold.TLabel", t.surface, t.text, (B, 14)),
                                   ("CardTitle.TLabel", t.surface, t.muted, (H, 10)),
                                   ("Caption.TLabel", t.surface, t.text, (B, 16)),
                                   ("Brand.TLabel", t.bg, t.text, (H, 22)),
                                   ("Time.TLabel", t.surface, t.text, (B, 15))):
            s.configure(name, background=bg, foreground=fg, font=font)
        # No outlines anywhere: every border colour equals the fill it surrounds; a focused field tints instead.
        # Rounded element images are re-rendered at the end of a palette fade (and every 4th frame), not every frame.
        if final or getattr(self, "_fade_i", 0) % 4 == 0:
            self.bubbles.update(t)
        bubbly = self.bubbles.ok
        # Tk fills the see-through corners of the rounded images with the style's *background*, so it must be
        # the colour each control sits on (cards = surface, window = bg, list wells = bg).
        s.configure("TEntry", fieldbackground=t.bg, foreground=t.text, insertcolor=t.text, bordercolor=t.bg,
                    lightcolor=t.bg, darkcolor=t.bg, padding=(2, 4) if bubbly else 5, borderwidth=0, relief="flat",
                    background=t.surface if bubbly else t.bg)
        s.configure("Dialog.TEntry", background=t.bg)                   # entries placed directly on a dialog/window
        s.map("TEntry", bordercolor=[("focus", t.focus)], lightcolor=[("focus", t.focus)], darkcolor=[("focus", t.focus)],
              fieldbackground=[("disabled", t.disabled_bg), ("focus", t.focus)], foreground=[("disabled", t.disabled_fg)])
        for name, fill, under in (("TCombobox", t.bg, t.surface), ("Header.TCombobox", t.surface, t.bg)):   # header boxes sit on the window
            s.configure(name, fieldbackground=fill, background=under if bubbly else fill, foreground=t.text, arrowcolor=t.text,
                        bordercolor=fill, lightcolor=fill, darkcolor=fill, padding=(2, 3) if bubbly else 4, borderwidth=0, relief="flat",
                        selectbackground=fill, selectforeground=t.text)
            s.map(name, fieldbackground=[("disabled", t.disabled_bg), ("readonly", "focus", t.focus), ("readonly", fill)],
                  foreground=[("readonly", t.text), ("disabled", t.disabled_fg)],
                  background=[] if bubbly else [("readonly", fill), ("active", t.hover)],
                  selectbackground=[("readonly", "focus", t.focus), ("readonly", fill)], selectforeground=[("readonly", t.text)],
                  arrowcolor=[("disabled", t.disabled_fg)], bordercolor=[("focus", t.focus)],
                  lightcolor=[("focus", t.focus)], darkcolor=[("focus", t.focus)])
        well = t.bg                                 # lists sit in a rounded, slightly inset "well"
        s.configure("Treeview", background=well, fieldbackground=well, foreground=t.text, rowheight=32,
                    borderwidth=0, relief="flat", bordercolor=well, lightcolor=well, darkcolor=well)
        s.map("Treeview", background=[("selected", t.select_bg)], foreground=[("selected", t.select_fg)])
        head_bg = well
        s.configure("Treeview.Heading", background=head_bg, foreground=t.muted, relief="flat", padding=(8, 6),
                    font=(H, 9), bordercolor=head_bg, lightcolor=head_bg, darkcolor=head_bg)
        s.map("Treeview.Heading", background=[("active", t.hover)], foreground=[("active", t.text)])
        if bubbly:      # image-drawn: background = what they sit on (wells / cards / window)
            s.configure("Vertical.TScrollbar", background=well, troughcolor=well, bordercolor=well,
                        arrowcolor=t.text, lightcolor=well, darkcolor=well)
            s.map("Vertical.TScrollbar", background=[])
        else:
            s.configure("Vertical.TScrollbar", background=t.hover, troughcolor=well, bordercolor=well,
                        arrowcolor=t.text, lightcolor=t.hover, darkcolor=t.hover)
            s.map("Vertical.TScrollbar", background=[("active", t.accent)])
        trough = mix(t.outline, t.surface, 0.55)
        if bubbly:
            s.configure("Horizontal.TScale", background=t.surface, troughcolor=trough, bordercolor=trough,
                        lightcolor=t.surface, darkcolor=t.surface)
            s.map("Horizontal.TScale", background=[])
            s.configure("Horizontal.TProgressbar", background=t.bg, troughcolor=t.hover, bordercolor=t.hover,
                        lightcolor=t.bg, darkcolor=t.bg)
        else:
            s.configure("Horizontal.TScale", background=t.accent, troughcolor=trough, bordercolor=trough,
                        lightcolor=t.accent, darkcolor=t.accent)
            s.map("Horizontal.TScale", background=[("disabled", t.disabled_fg), ("active", t.accent)])
            s.configure("Horizontal.TProgressbar", background=t.accent, troughcolor=t.hover, bordercolor=t.hover,
                        lightcolor=t.accent, darkcolor=t.accent)
        self.root.option_add("*TCombobox*Listbox.background", t.surface)
        self.root.option_add("*TCombobox*Listbox.foreground", t.text)
        self.root.option_add("*TCombobox*Listbox.selectBackground", t.select_bg)
        self.root.option_add("*TCombobox*Listbox.selectForeground", t.select_fg)
        self._paint_tree(self.root)
        self._update_status_style()
        if final:
            for cb in self._combos:
                self._style_popdown(cb)
            self._refresh_palette_ui()
            self._update_logo(dark)
            self._set_titlebar(dark)
            self._rainbow_sync()

    def _paint_tree(self, widget):
        for child in widget.winfo_children():
            if hasattr(child, "apply_theme"):
                child.apply_theme(self.theme)
            self._paint_tree(child)

    def _style_popdown(self, combo):
        t = self.theme
        try:
            popdown = self.root.tk.eval(f"ttk::combobox::PopdownWindow {combo}")
            self.root.tk.call(f"{popdown}.f.l", "configure", "-background", t.surface, "-foreground", t.text,
                              "-selectbackground", t.select_bg, "-selectforeground", t.select_fg,
                              "-highlightthickness", 0, "-borderwidth", 0)
            if self.animations_on() and popdown not in self._popdown_bound:
                self._popdown_bound.add(popdown)
                self._bind_popdown_fade(popdown)
        except tk.TclError:
            pass

    def _bind_popdown_fade(self, popdown: str):
        """Drop-down lists fade in. Safe by design: if the events never fire the list simply stays fully visible."""
        tcl = self.root.tk

        def alpha(v: float):
            try:
                tcl.call("wm", "attributes", popdown, "-alpha", v)
            except tk.TclError:
                pass

        def fade(i=0, steps=7):
            alpha(splash_plan.ease_out((i + 1) / steps))
            if i + 1 < steps:
                self.root.after(16, lambda: fade(i + 1, steps))

        def on_map():
            alpha(0.0)
            fade()

        def on_unmap():
            alpha(1.0)

        try:
            tcl.call("bind", popdown, "<Map>", self.root.register(on_map))
            tcl.call("bind", popdown, "<Unmap>", self.root.register(on_unmap))
        except tk.TclError:
            pass

    # ------------------------------------------------------------- small animations
    def _reveal(self, widget, target_h: int):
        """Grow a fixed-height frame from 0 to ``target_h`` (used when the playlist list appears)."""
        if not self.animations_on():
            widget.configure(height=target_h)
            return
        steps = 14
        widget.configure(height=1)

        def step(i=1):
            widget.configure(height=max(1, round(target_h * splash_plan.ease_out(i / steps))))
            if i < steps:
                self.root.after(16, lambda: step(i + 1))

        step()

    # ----------------------------------------------------------------- rainbow
    def _rainbow_sync(self):
        """Start/stop the Rainbow palette animation (waving title, moving label and button colours)."""
        if self.theme.rainbow:
            labels, buttons = [], []

            def walk(w):
                for c in w.winfo_children():
                    if isinstance(c, ttk.Label) and c is not self.thumb_label and c is not self.cover_label and c is not self.logo_label:
                        labels.append(c)
                    elif isinstance(c, (RoundButton, CardBadge)):
                        buttons.append(c)
                    walk(c)

            walk(self.root)
            self._rb_labels, self._rb_buttons = labels, buttons
            if self._rb_job is None:
                self._rainbow_tick()
        else:
            if self._rb_job is not None:
                try:
                    self.root.after_cancel(self._rb_job)
                except tk.TclError:
                    pass
                self._rb_job = None
            for lbl in self._rb_labels:
                try:
                    lbl.configure(foreground="")          # back to the style's colour
                except tk.TclError:
                    pass
            self._rb_labels, self._rb_buttons = [], []
            self.brand.reset()

    def _rainbow_tick(self):
        self._rb_job = None
        t = self.theme
        if not t.rainbow:
            return
        phase = time.monotonic() * RAINBOW_SPEED
        rx, ry = self.root.winfo_rootx(), self.root.winfo_rooty()
        self.brand.set_wave(phase)
        for lbl in self._rb_labels:
            try:
                if not lbl.winfo_ismapped():
                    continue
                on_card = str(lbl.cget("style")).startswith(("Card", "Time", "Caption"))
                pos = (lbl.winfo_rootx() - rx) / 950.0 + (lbl.winfo_rooty() - ry) / 1500.0
                lbl.configure(foreground=rainbow_text_color(phase - pos, t.dark, t.surface if on_card else t.bg))
            except tk.TclError:
                pass
        for b in self._rb_buttons:
            try:
                b.set_phase(phase - (b.winfo_rootx() - rx) / 1100.0)
            except tk.TclError:
                pass
        self._rb_job = self.root.after(RAINBOW_FPS_MS, self._rainbow_tick)

    def _set_titlebar(self, dark: bool):
        if sys.platform != "win32":
            return
        try:
            import ctypes
            hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id())
            val = ctypes.c_int(1 if dark else 0)
            for attr in (20, 19):
                ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(val), ctypes.sizeof(val))
        except Exception:
            pass

    def _logo_photo(self, dark: bool, height: int, scale: float = 1.0):
        """Logo for the current mode (white on dark, black on light), cropped, aspect ratio preserved."""
        name = "logo_white.png" if dark else "logo_black.png"
        im = Image.open(resource_path("assets", name)).convert("RGBA")
        bbox = im.getchannel("A").getbbox()
        if bbox:
            im = im.crop(bbox)
        h = max(1, round(height * scale))
        return ImageTk.PhotoImage(im.resize((max(1, round(im.width * h / im.height)), h), Image.LANCZOS))

    def _update_logo(self, dark: bool):
        if not (Image and ImageTk):
            return
        try:
            base_h = 46
            self._logo_frames = [self._logo_photo(dark, base_h, sc) for sc in LOGO_SCALES]
            biggest = self._logo_frames[-1]
            self.logo_box.configure(width=biggest.width() + 4, height=biggest.height() + 4)
            self.logo_label.configure(image=self._logo_frames[self._logo_idx])
            self._photos["logo_frames"] = self._logo_frames
        except Exception:
            pass

    def _logo_hover(self, on: bool):
        self._logo_target = len(self._logo_frames) - 1 if on else 0
        if self._logo_job is None:
            self._logo_tick()

    def _logo_tick(self):
        self._logo_job = None
        if not self._logo_frames or self._logo_idx == self._logo_target:
            return
        self._logo_idx += 1 if self._logo_target > self._logo_idx else -1
        self.logo_label.configure(image=self._logo_frames[self._logo_idx])
        self._logo_job = self.root.after(28, self._logo_tick)

    def open_website(self):
        webbrowser.open(WEBSITE)

    def palette_values(self):
        return list(ALL_PALETTE_NAMES) + sorted(self.prefs.custom_palettes(), key=str.lower)

    def _refresh_palette_ui(self):
        self.palette_combo.configure(values=self.palette_values())
        custom = self.palette_var.get() in self.prefs.custom_palettes()
        self.edit_pal_btn.set_enabled(custom)
        self.del_pal_btn.set_enabled(custom)

    def on_palette(self):
        if self.palette_var.get() not in self.palette_values():
            self.palette_var.set(self.prefs.get("palette"))
        self.prefs.update(palette=self.palette_var.get())
        self._refresh_palette_ui()
        self.apply_theme(animate=True)

    def new_palette(self):
        PaletteEditor(self, None, list(self.prefs.custom_palettes()), self._save_palette, start_dark=self.theme.dark)

    def edit_palette(self):
        cur = self.prefs.custom_palettes().get(self.palette_var.get())
        if cur:
            PaletteEditor(self, cur, list(self.prefs.custom_palettes()), self._save_palette, start_dark=self.theme.dark)

    def delete_palette(self):
        name = self.palette_var.get()
        if name not in self.prefs.custom_palettes():
            return
        if not messagebox.askyesno("Delete palette", f"Delete the palette \"{name}\"?"):
            return
        rest = [c.to_json() for n, c in self.prefs.custom_palettes().items() if n != name]
        self.palette_var.set("Lavender Mist")
        self.prefs.update(custom_palettes=rest, palette="Lavender Mist")
        self._refresh_palette_ui()
        self.apply_theme(animate=True)
        self.set_status(f"Deleted palette \"{name}\".")

    def _save_palette(self, pal: CustomPalette, old_name: Optional[str]):
        customs = {n: c for n, c in self.prefs.custom_palettes().items() if n != old_name}
        customs[pal.name] = pal
        self.prefs.update(custom_palettes=[c.to_json() for c in customs.values()], palette=pal.name)
        self.palette_var.set(pal.name)
        self._refresh_palette_ui()
        self.apply_theme(animate=True)
        self.set_status(f"Saved palette \"{pal.name}\".")

    def on_mode(self):
        self.prefs.update(mode=self.mode_var.get())
        self.apply_theme()                       # Light/Dark switches are instant (no cross-fade)

    def _poll_system_theme(self):
        try:
            if self.mode_var.get() == MODE_SYSTEM and self.current_dark() != self._last_dark:
                self.apply_theme()                   # following the OS appearance is instant too
            self._set_icon()                         # taskbar/Dock icon follows the computer, whatever the app mode
        finally:
            self.root.after(3000, self._poll_system_theme)

    # ------------------------------------------------------------------ updates
    UPDATE_CHECK_MS = 3 * 60 * 60 * 1000          # while open, look for a newer version every 3 hours

    def _announce_update(self):
        """After an auto-update: say so once. Then keep an eye out for newer versions while the app is open."""
        app_dir = resource_path()
        note = updater.take_update_note(app_dir)
        if note:
            self.set_status(f"BLUMOTEL was updated to the latest version ({note}).")
        self.root.after(15000, self._check_for_newer)

    def _check_for_newer(self):
        def done(latest):
            if latest:
                self.set_status("A new version of BLUMOTEL is available - it installs automatically next time you open the app.")
        if not getattr(sys, "frozen", False):          # packaged .exe builds are updated by re-installing
            self.runner.run(lambda: updater.newer_version_available(resource_path()), done, lambda e: None)
        try:
            self.root.after(self.UPDATE_CHECK_MS, self._check_for_newer)
        except Exception:
            pass

    # -------------------------------------------------------------------- layout
    def _on_configure(self, event):
        if event.widget is not self.root:
            return
        if self._cfg_job is not None:
            self.root.after_cancel(self._cfg_job)
        self._cfg_job = self.root.after(80, self._relayout)

    def _measure(self, spec: LayoutSpec, flush: bool = True):
        """Content size (incl. card padding) of each card plus the fixed top/bottom bars.

        ``flush`` forces Tk to finish pending geometry first (needed after a re-grid); the periodic safety check
        skips it, because Tk keeps requested sizes current on its own and forcing it every tick made the app stutter."""
        if flush:
            self.root.update_idletasks()
        pad = 2 * spec.card_pad
        size = lambda c: (c.body.winfo_reqwidth() + pad + c.extra_w, c.body.winfo_reqheight() + pad + c.extra_h)
        sp = self.spotify_card
        top_w = max(sp.body.winfo_reqwidth() + pad + sp.extra_w, self.header.winfo_reqwidth())
        top_h = self.header.winfo_reqheight() + sp.body.winfo_reqheight() + pad + sp.extra_h
        return size(self.yt_card), size(self.clip_card), size(self.cap_card), top_w, top_h, self.status_bar.winfo_reqheight()

    def _pick_spec(self, w: int, h: int) -> LayoutSpec:
        first = layout_for(w, h)
        yt, clip, cap, tw, th, sh = self._measure(first)
        return choose_spec(w, h, yt, clip, cap, tw, th, sh)

    def _apply_minsize(self, flush: bool = True):
        """Never let the window get smaller than what its content needs (so nothing is cut off)."""
        spec = self._spec or layout_for(self.root.winfo_width(), self.root.winfo_height())
        yt, clip, cap, tw, th, sh = self._measure(spec, flush)
        need_w, need_h = required_size(spec, yt, clip, cap, tw, th, sh)
        compact = layout_for(MIN_WIDTH, MIN_HEIGHT)
        cw, _ = required_size(compact, *self._measure(compact, flush=False))
        sw, sh_ = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        want = (min(max(MIN_WIDTH, min(need_w, cw if spec.name == "compact" else need_w)), sw - 20),
                min(max(MIN_HEIGHT, need_h), sh_ - 60))
        if getattr(self, "_min_applied", None) != want:
            self._min_applied = want
            self.root.minsize(*want)
            cur_w, cur_h = self.root.winfo_width(), self.root.winfo_height()
            if cur_w > 1 and (cur_w < want[0] or cur_h < want[1]):
                self.root.geometry(f"{max(cur_w, want[0])}x{max(cur_h, want[1])}")

    def _tick_minsize(self):
        try:
            self._apply_minsize(flush=False)
        finally:
            self.root.after(1200, self._tick_minsize)

    def _relayout(self, force: bool = False):
        self._cfg_job = None
        w, h = self.root.winfo_width(), self.root.winfo_height()
        spec = self._pick_spec(w, h)
        if not force and spec == self._spec:
            return
        self._spec = spec
        p, g = spec.outer_pad, spec.gap
        self.header.grid_configure(padx=p, pady=(p, g))
        self.spotify_card.grid_configure(padx=p, pady=(0, g), sticky="ew")
        self.main_area.grid_configure(padx=p, pady=(0, g))
        self.status_bar.grid_configure(padx=p, pady=(0, p))
        for c in self._cards:
            c.set_pad(spec.card_pad)
        m = self.main
        for c in range(3):
            m.columnconfigure(c, weight=0, minsize=0)
            m.rowconfigure(c, weight=0, minsize=0)
        for card in (self.yt_card, self.clip_card, self.cap_card):
            card.grid_forget()
        # Columns keep a fixed share of the extra space, so content changes (or a palette switch) never
        # make one card grow at the expense of the others.
        if spec.name == "wide":
            for c, wt in enumerate(WEIGHTS["wide"]):
                m.columnconfigure(c, weight=wt, uniform="main")
            m.rowconfigure(0, weight=1)
            self.yt_card.grid(row=0, column=0, sticky="nsew", padx=(0, g))
            self.clip_card.grid(row=0, column=1, sticky="nsew", padx=(0, g))
            self.cap_card.grid(row=0, column=2, sticky="nsew")
        elif spec.name == "medium":
            for c, wt in enumerate(WEIGHTS["medium"]):
                m.columnconfigure(c, weight=wt, uniform="main")
            m.rowconfigure(1, weight=1)
            self.yt_card.grid(row=0, column=0, rowspan=2, sticky="nsew", padx=(0, g))
            self.cap_card.grid(row=0, column=1, sticky="nsew", pady=(0, g))
            self.clip_card.grid(row=1, column=1, sticky="nsew")
        else:
            m.columnconfigure(0, weight=1, uniform="main")
            m.columnconfigure(1, weight=1, uniform="main")
            m.rowconfigure(0, weight=3)
            m.rowconfigure(1, weight=2)
            self.yt_card.grid(row=0, column=0, columnspan=2, sticky="nsew", pady=(0, g))
            self.cap_card.grid(row=1, column=0, sticky="nsew", padx=(0, g))
            self.clip_card.grid(row=1, column=1, sticky="nsew")
        if spec.cover_px:
            self.cover_label.grid()
        else:
            self.cover_label.grid_remove()
        if spec.thumb_w:
            self.thumb_label.grid()
        else:
            self.thumb_label.grid_remove()
        self._render_cover()
        self._render_thumb(getattr(self, "_thumb_bytes", None))
        if self._view_frame is not None:
            self._show_frame(self._view_frame)          # re-fit the viewer to the new layout size
        self._apply_minsize()

    # -------------------------------------------------------------- status/progress
    def _update_status_style(self):
        self.status_label.configure(style="Error.TLabel" if getattr(self, "_status_error", False) else "Muted.TLabel")

    def set_status(self, msg: str, error: bool = False):
        self._status_error = error
        self.status_var.set(msg)
        self._update_status_style()

    def _progress(self, msg: str, frac: Optional[float]):
        self.set_status(msg)
        self.progress.configure(value=frac or 0.0)

    def _set_busy(self, name: str, on: bool):
        (self._busy.add if on else self._busy.discard)(name)
        buttons = {"fetch": self.fetch_btn, "search": self.search_btn, "download": self.download_btn,
                   "export": self.export_btn}
        if name in buttons:
            buttons[name].set_enabled(not on)
        if {"download", "export"} & self._busy:
            self.cancel_btn.grid()
        else:
            self.cancel_btn.grid_remove()
            self.progress.configure(value=0)

    def cancel_task(self):
        self.cancel.set()
        self.set_status("Cancelling\u2026")

    def _pump(self):
        try:
            self.runner.pump()
        finally:
            self.root.after(50, self._pump)

    # ------------------------------------------------------------ Spotify & fields
    def _reload_credentials(self) -> bool:
        """Re-read .env so edits take effect without restarting. True if a Client ID + Secret are now present."""
        self.env = load_env()
        cid, sec = self.env.get("SPOTIFY_CLIENT_ID", ""), self.env.get("SPOTIFY_CLIENT_SECRET", "")
        self.spotify.client_id, self.spotify.client_secret = cid, sec
        self.auth.client_id = cid
        return bool(cid and sec)

    def open_spotify_setup(self):
        """Explain the .env location, show what is found, then open the BLUMOTEL folder."""
        self._reload_credentials()
        folder = app_dir()
        path = env_file_path()
        if not path.exists():
            try:
                path = ensure_env_template(folder)
            except OSError:
                pass
        messagebox.showinfo("Spotify setup", setup_message(self.env, path, self.auth.has_saved_login()))
        self.open_folder(folder)

    def fetch_track(self):
        """Fetch button: accepts a song link OR (optionally) a playlist link."""
        if "fetch" in self._busy:
            return
        url = self.url_var.get()
        try:
            kind, _ = parse_spotify_link(url)
        except ValueError as exc:
            self.set_status(str(exc), error=True)
            messagebox.showerror("Spotify link", str(exc))
            return
        if not (self.spotify.client_id and self.spotify.client_secret):
            self._reload_credentials()                  # the user may just have saved the .env file
        self._set_busy("fetch", True)
        if kind == "track":
            self._hide_playlist()
            self.set_status("Contacting Spotify\u2026")
            self.runner.run(lambda: self.spotify.fetch_track(url), self._on_track, self._on_track_error)
        else:
            self.set_status("Spotify will ask you to approve access in your browser (first time only)\u2026")

            def work():
                token = self.auth.get_token(interactive=True)
                return self.spotify.fetch_playlist(url, token)

            self.runner.run(work, self._on_playlist, self._on_track_error)

    def _build_playlist_area(self, sb):
        self.pl_frame = ttk.Frame(sb, style="Card.TFrame")
        self.pl_frame.grid(row=4, column=0, sticky="ew", pady=(10, 0))
        self.pl_frame.columnconfigure(0, weight=1)
        self.pl_label = WrapLabel(self.pl_frame, text="", style="CardMuted.TLabel")
        self.pl_label.grid(row=0, column=0, sticky="ew", pady=(0, 4))
        srow = ReflowRow(self.pl_frame)
        srow.grid(row=1, column=0, sticky="ew", pady=(0, 6))
        srow.add(ttk.Label(srow, text="Search", style="CardMuted.TLabel"))
        self.pl_query = tk.StringVar()
        self.pl_search = srow.add(ttk.Entry(srow, textvariable=self.pl_query, width=10), stretch=True, min_width=160)
        self.pl_query.trace_add("write", lambda *_: self._filter_playlist())
        self.pl_clear = srow.add(self._btn(srow, "Clear", lambda: self.pl_query.set(""), padx=12, pady=3))
        srow.add(ttk.Label(srow, text="matches song, artist or album", style="CardMuted.TLabel"), newline=True)
        self.pl_box, self.pl_tree = self._list_well(
            self.pl_frame, (("title", "Song", 200, True, "w"), ("artist", "Artist", 140, False, "w"),
                            ("album", "Album", 140, False, "w"), ("year", "Year", 52, False, "w")), PLAYLIST_BOX_H)
        self.pl_box.grid(row=2, column=0, sticky="ew")
        self.pl_tree.bind("<<TreeviewSelect>>", lambda e: self.on_select_playlist_track())
        self.pl_frame.grid_remove()

    def _filter_playlist(self):
        """Show only songs whose title, any artist or album matches every word typed."""
        if not self.playlist:
            return
        tracks = self.playlist.tracks
        self._pl_indexes = filter_tracks(tracks, self.pl_query.get())
        self.pl_tree.delete(*self.pl_tree.get_children())
        for i in self._pl_indexes:
            t = tracks[i]
            self.pl_tree.insert("", "end", iid=str(i), values=(t.title, t.caption_artist, t.album, t.year))
        extra = f" ({self.playlist.skipped} non-song items skipped)" if self.playlist.skipped else ""
        shown = f"{len(self._pl_indexes)} of {len(tracks)} songs" if self.pl_query.get().strip() else f"{len(tracks)} songs"
        self.pl_label.configure(text=f"Playlist: {self.playlist.name}  \u2014  {shown}{extra}. Click a song to use it.")

    def _hide_playlist(self):
        self.playlist = None
        self.pl_frame.grid_remove()

    def _on_playlist(self, info: PlaylistInfo):
        self._set_busy("fetch", False)
        self.playlist = info
        self.pl_query.set("")
        self._filter_playlist()
        self.pl_frame.grid()
        self._reveal(self.pl_box, PLAYLIST_BOX_H)
        self.set_status(f"Playlist loaded: {len(info.tracks)} songs. Search or click one to load its details.")
        if not info.tracks:
            messagebox.showinfo("Empty playlist", "No songs were found in that playlist.")

    def on_select_playlist_track(self):
        sel = self.pl_tree.selection()
        if not sel or not self.playlist:
            return
        meta = self.playlist.tracks[int(sel[0])]
        if meta.year and meta.cover_url:
            self._on_track(meta)
            return
        self.set_status("Loading song details from Spotify\u2026")        # playlist entry lacked album details
        self._set_busy("fetch", True)
        self.runner.run(lambda: self.spotify.fetch_track(meta.track_id), self._on_track, self._on_track_error)

    def _on_track_error(self, exc):
        self._set_busy("fetch", False)
        msg = str(exc) if isinstance(exc, (SpotifyError, AuthError)) else f"Unexpected error: {exc}"
        self.set_status("Spotify: " + msg, error=True)
        messagebox.showerror("Spotify lookup failed", msg)

    def _on_track(self, track: TrackMetadata):
        self._set_busy("fetch", False)
        self.track = track
        self.baseline = {"title": track.title, "artist": track.caption_artist, "artists": track.artists_display,
                         "album": track.album, "year": track.year}
        for k, v in self.baseline.items():
            self._field_vars[k].set(v)
        self.query_var.set(f"{track.title} {track.artists[0] if track.artists else track.caption_artist}".strip())   # search by main artist
        had_custom = self.custom_cover is not None
        self.cover_path = None
        self._cover_img = None
        if had_custom:
            self._clear_custom_cover()                  # a new song starts with its own album cover again
        self._render_cover()
        self._on_field_edit()
        self.set_status(f"Spotify loaded: {track.title} \u2014 {track.caption_artist} ({track.year or 'no year'})."
                        + (" Custom cover cleared - using this song's album cover." if had_custom else ""))
        if not track.year:
            messagebox.showwarning("No release year", "Spotify did not return a release date for this album, "
                                   "so the caption is incomplete. You can type the year manually (it will be marked as edited).")
        cache = app_data_dir() / "cache" / f"cover_{track.track_id or 'track'}.jpg"
        self.runner.run(lambda: fetch_cover(track.cover_url, cache), self._on_cover,
                        lambda e: self.set_status(f"Album cover unavailable: {e}", error=True))
        self.search_youtube(auto=True)                  # find the song on YouTube straight away

    def active_cover_path(self) -> Optional[Path]:
        """The picture that will be used for exports: your custom cover if set, else the Spotify album cover."""
        if self.custom_cover and Path(self.custom_cover).exists():
            return Path(self.custom_cover)
        return self.cover_path

    def choose_custom_cover(self):
        p = filedialog.askopenfilename(title="Choose a cover image", filetypes=[
            ("Pictures", "*.png *.jpg *.jpeg *.webp *.bmp *.gif *.tif *.tiff"), ("All files", "*.*")])
        if p:
            self.set_custom_cover(p)

    def set_custom_cover(self, src: str):
        dest = app_data_dir() / "cache" / "custom_cover.jpg"
        self.set_status("Preparing your cover image\u2026")
        name = Path(src).name

        def ok(path):
            self.custom_cover, self.custom_cover_name = Path(path), name
            self._photos.pop("cover", None)
            self._cover_changed()
            self.set_status(f"Custom cover set: {name}. It is used for exports in \"Cover + audio\" mode.")

        def fail(exc):
            msg = str(exc) if isinstance(exc, MediaError) else f"Unexpected error: {exc}"
            self.set_status(msg, error=True)
            messagebox.showerror("Cannot use this image", msg)

        self.runner.run(lambda: prepare_custom_cover(src, dest), ok, fail)

    def use_spotify_cover(self):
        self._clear_custom_cover()
        self._cover_changed()
        self.set_status("Using the Spotify album cover.")

    def _clear_custom_cover(self):
        self.custom_cover, self.custom_cover_name = None, ""

    def _cover_changed(self):
        custom = self.custom_cover is not None
        self.cover_src_var.set(f"Cover: {self.custom_cover_name} (custom)" if custom else "Cover: Spotify album cover")
        self.spotify_cover_btn.set_enabled(custom)
        self._render_cover()

    def _on_cover(self, path: Path):
        self.cover_path = path
        self._cover_changed()

    def _render_cover(self):
        if not (Image and ImageTk) or not self._spec:
            return
        px = self._spec.cover_px
        active = self.active_cover_path()
        if not px or not active or not Path(active).exists():
            return
        try:
            im = Image.open(active)
            im.thumbnail((px, px))
            im = round_corners(im, max(10, px // 9))                 # soft rounded artwork
            self._photos["cover"] = ImageTk.PhotoImage(im)
            self.cover_label.configure(image=self._photos["cover"], text="")
        except Exception:
            pass

    def _on_field_edit(self):
        edited_any = False
        for key, var in self._field_vars.items():
            edited = bool(self.baseline) and var.get().strip() != self.baseline.get(key, "").strip()
            edited_any = edited_any or edited
            self.field_labels[key].configure(text=FIELD_LABELS[key] + ("  \u2022 edited" if edited else ""))
        self.reset_btn.set_enabled(edited_any)
        self.update_caption()

    def reset_fields(self):
        for k, v in self.baseline.items():
            self._field_vars[k].set(v)

    def _on_suffix(self):
        if len(self.suffix_var.get()) > MAX_SUFFIX_LEN:
            self.suffix_var.set(self.suffix_var.get()[:MAX_SUFFIX_LEN])
            return
        self.prefs.update(suffix=self.suffix_var.get())
        self.update_caption()

    def update_caption(self):
        if not self.track:
            self.caption_var.set("Fetch a Spotify track to see the caption")
            return
        cap = build_caption(self.title_var.get(), self.artist_var.get(), self.year_var.get(), self.suffix_var.get())
        self.caption_var.set(cap or "Caption incomplete \u2014 title, artist and year are required")

    def current_caption(self) -> str:
        if not self.track:
            return ""
        return build_caption(self.title_var.get(), self.artist_var.get(), self.year_var.get(), self.suffix_var.get())

    def copy_caption(self):
        cap = self.current_caption()
        if not cap:
            messagebox.showinfo("Nothing to copy", "Fetch a Spotify track first (title, artist and year are needed).")
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(cap)
        self.set_status("Caption copied to the clipboard.")

    # ------------------------------------------------------------------- YouTube
    def search_youtube(self, auto: bool = False):
        """Search YouTube. ``auto`` = started by Fetch Track: no pop-ups, and if a search is already running
        the new song is searched as soon as it finishes (so the results always match the loaded song)."""
        if "search" in self._busy:
            if auto:
                self._pending_search = True
            return
        q = self.query_var.get().strip()
        if not q:
            if not auto:
                messagebox.showinfo("Nothing to search", "Fetch a Spotify track first, or type a search.")
            return
        self._search_auto = auto
        self._status_before_search = self.status_var.get().strip() if auto else ""
        key = self.env.get("YOUTUBE_API_KEY", "")

        def work():
            try:
                return search_ytdlp(q, 100), "yt-dlp"
            except YouTubeError:
                if key:
                    return search_api(q, key), "YouTube API (max 50)"
                raise

        self._set_busy("search", True)
        before = self._status_before_search
        self.set_status((before + "  " if before else "") + "Searching YouTube\u2026")
        self.runner.run(work, self._on_results, self._on_search_error)

    def _run_pending_search(self) -> bool:
        if self._pending_search:
            self._pending_search = False
            self.search_youtube(auto=True)
            return True
        return False

    def _on_search_error(self, exc):
        self._set_busy("search", False)
        if self._run_pending_search():
            return
        if getattr(self, "_search_auto", False):        # keep the "Spotify loaded" message, add the problem after it
            before = self._status_before_search
            self.set_status((before + "  " if before else "") + "YouTube search failed: " + str(exc), error=True)
        else:
            self.set_status("YouTube search failed: " + str(exc), error=True)
            messagebox.showerror("YouTube search failed", str(exc))

    def _on_results(self, payload):
        self._set_busy("search", False)
        if self._run_pending_search():                  # a newer song was fetched meanwhile: search that instead
            return
        results, via = payload
        self.results = results
        self.selected = None
        self.tree.delete(*self.tree.get_children())
        for i, v in enumerate(results):
            self.tree.insert("", "end", iid=str(i), values=(v.title, v.channel, v.duration_text))
        self.yt_title_var.set("No video selected")
        self.yt_meta_var.set("Click a result to see its thumbnail and details.")
        if results:
            self.set_status(f"{len(results)} YouTube results via {via}. Pick the right version, then Download source.")
        else:
            self.set_status("No YouTube results. Try editing the search words.", error=True)

    def on_select_result(self):
        sel = self.tree.selection()
        if not sel:
            return
        v = self.results[int(sel[0])]
        self.selected = v
        self.yt_title_var.set(v.title)
        self.yt_meta_var.set(f"{v.channel or 'Unknown channel'}  \u00b7  {v.duration_text}")
        self._thumb_token += 1
        token = self._thumb_token
        self._thumb_bytes = None
        self.thumb_label.configure(image="", text="Loading thumbnail\u2026")
        self.runner.run(lambda: fetch_image_bytes(v.thumbnail),
                        lambda data, t=token: self._on_thumb(data, t), lambda e: None)

    def _on_thumb(self, data, token):
        if token != self._thumb_token:
            return
        self._thumb_bytes = data
        self._render_thumb(data)

    def _render_thumb(self, data):
        if not (Image and ImageTk) or not self._spec or not self._spec.thumb_w:
            return
        if not data:
            if self.selected:
                self.thumb_label.configure(image="", text="No thumbnail")
            return
        try:
            im = Image.open(BytesIO(data)).convert("RGB")
            w = self._spec.thumb_w
            im = im.resize((w, int(w * 9 / 16)), Image.LANCZOS)
            im = round_corners(im, max(8, w // 16))
            self._photos["thumb"] = ImageTk.PhotoImage(im)
            self.thumb_label.configure(image=self._photos["thumb"], text="")
        except Exception:
            self.thumb_label.configure(image="", text="No thumbnail")

    def open_in_browser(self):
        if not self.selected:
            messagebox.showinfo("Select a result", "Click a YouTube result first.")
            return
        webbrowser.open(self.selected.url)

    def play_stream_preview(self):
        """Stream the selected result in ffplay (a separate window). Not a download."""
        if not self.selected:
            messagebox.showinfo("Select a result", "Click a YouTube result first.")
            return
        ffplay = find_tool("ffplay")
        if not ffplay:
            messagebox.showerror("ffplay not found", "Playing a preview needs ffplay (part of the full FFmpeg download).\n\n"
                                 + FFMPEG_HELP + "\n\nYou can still use \"Open in browser\".")
            return
        url = self.selected.url
        title = self.selected.title
        self.set_status("Preparing preview stream\u2026")

        def work():
            return stream_url(url)

        def ok(stream):
            try:
                self._stop_preview()
                self.preview_proc = subprocess.Popen(
                    [ffplay, "-hide_banner", "-loglevel", "error", "-autoexit", "-window_title", title[:80], stream],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0)
                self.set_status("Preview window opened. Close it when finished.")
            except OSError as exc:
                self.set_status(f"Could not start ffplay: {exc}", error=True)

        def fail(exc):
            self.set_status(str(exc), error=True)
            messagebox.showerror("Preview failed", str(exc) + "\n\nUse \"Open in browser\" to watch it instead.")

        self.runner.run(work, ok, fail)

    def download_selected(self):
        if "download" in self._busy:
            return
        if not self.selected:
            messagebox.showinfo("Select a result", "Click a YouTube result first.")
            return
        audio_only = False          # always fetch the video too: it is shown in the Clip & Export viewer while trimming
        if not find_tool("ffmpeg"):
            messagebox.showerror("FFmpeg needed", FFMPEG_HELP)
            return
        dest = Path(self.out_var.get()).expanduser() / "Source Downloads"
        v = self.selected
        self.cancel.clear()
        self._set_busy("download", True)
        self.set_status("Starting download\u2026")

        def work():
            return download_media(v.url, dest, audio_only=audio_only, video_id=v.id, cancel=self.cancel,
                                  progress=lambda m, f: self.runner.post(self._progress, m, f))

        self.runner.run(work, self._on_downloaded, self._on_download_error)

    def _on_downloaded(self, path: Path):
        self._set_busy("download", False)
        self.set_status("Download complete: " + Path(path).name)
        self.load_media(str(path))

    def _on_download_error(self, exc):
        self._set_busy("download", False)
        if isinstance(exc, DownloadCancelled):
            self.set_status("Download cancelled.")
            return
        msg = str(exc) if isinstance(exc, YouTubeError) else f"Unexpected error: {exc}"
        self.set_status(msg, error=True)
        messagebox.showerror("Download failed", msg + "\n\n" + LEGAL_NOTE)

    # ----------------------------------------------------------------- media/clip
    def choose_local(self):
        p = filedialog.askopenfilename(title="Choose an audio or video file", filetypes=[
            ("Audio / video", "*.mp3 *.m4a *.aac *.wav *.flac *.ogg *.opus *.mp4 *.mov *.mkv *.webm *.m4v"),
            ("All files", "*.*")])
        if p:
            self.load_media(p)

    def load_media(self, path: str):
        self.set_status("Reading media\u2026")
        self.runner.run(lambda: probe_media(path), self._on_probed, self._on_probe_error)

    def _on_probe_error(self, exc):
        msg = str(exc) if isinstance(exc, MediaError) else f"Unexpected error: {exc}"
        self.set_status(msg, error=True)
        messagebox.showerror("Cannot use this file", msg)

    def _on_probed(self, info: MediaInfo):
        self.stop_clip_preview()
        self.media = info
        self.media_var.set(Path(info.path).name)
        self.clip.set_duration(info.duration)      # start = 0, end = full duration
        self._sync_clip()
        self._setup_viewer(info)
        kind = "video" if info.has_video else "audio"
        self.set_status(f"Loaded {kind}: {format_time(to_ms(info.duration))}. Choose the start and end of your clip.")

    def _step_ms(self) -> int:
        return STEP_CHOICES.get(self.step_var.get(), 100)

    def _on_step(self):
        self.prefs.update(fine_step_ms=self._step_ms())

    def _on_export_mode(self):
        self.prefs.update(export_mode=self.export_mode_var.get())

    def _sync_clip(self):
        self._guard = True
        try:
            has = self.clip.has_media
            top = (self.clip.duration_ms or 1000) / 1000.0
            for sc in (self.start_scale, self.end_scale):
                sc.configure(from_=0, to=top)
                sc.state(["!disabled"] if has else ["disabled"])
            self.start_var.set(self.clip.start_s)
            self.end_var.set(self.clip.end_s)
            self.start_txt.set(format_time(self.clip.start_ms))
            self.end_txt.set(format_time(self.clip.end_ms))
            for b in (self.start_l, self.start_r, self.end_l, self.end_r, self.preview_btn):
                b.set_enabled(has)
            if has:
                self.info_var.set(f"Source {format_time(self.clip.duration_ms)}   Clip {format_time(self.clip.clip_ms)}")
            else:
                self.info_var.set("Source \u2014   Clip \u2014")
        finally:
            self._guard = False

    def _on_start_scale(self, value):
        if self._guard or not self.clip.has_media:
            return
        self.clip.set_start(to_ms(float(value)))
        self._sync_clip()
        self._scrub("start")

    def _on_end_scale(self, value):
        if self._guard or not self.clip.has_media:
            return
        self.clip.set_end(to_ms(float(value)))
        self._sync_clip()
        self._scrub("end")

    def _nudge(self, which: str, direction: int, mult: int = 1):
        if not self.clip.has_media:
            return
        delta = direction * self._step_ms() * mult
        (self.clip.nudge_start if which == "start" else self.clip.nudge_end)(delta)
        self._sync_clip()
        self._scrub(which)

    def _key_nudge(self, which: str, delta: int):
        self._nudge(which, 1 if delta > 0 else -1, abs(delta))
        return "break"

    def _jump(self, which: str, where: str):
        if self.clip.has_media:
            if which == "start":
                self.clip.set_start(0 if where == "min" else self.clip.end_ms - 1)
            else:
                self.clip.set_end(self.clip.start_ms + 1 if where == "min" else self.clip.duration_ms)
            self._sync_clip()
            self._scrub(which)
        return "break"

    def choose_output(self):
        d = filedialog.askdirectory(title="Choose the output folder", initialdir=self.out_var.get() or None)
        if d:
            self.out_var.set(d)

    # ------------------------------------------------------------- preview/export
    def _stop_preview(self):
        if self.preview_proc and self.preview_proc.poll() is None:
            try:
                self.preview_proc.terminate()
            except OSError:
                pass
        self.preview_proc = None

    def preview_clip(self):
        """Play start..end inside the app (picture in the viewer + sound). Pressing again stops it."""
        if self.player.playing:
            self.stop_clip_preview(status="Preview stopped.")
            return
        try:
            if not self.media:
                raise MediaError("Choose or download a media file first.")
            self.clip.validate()
            self._stop_preview()                        # close any YouTube "Play preview" window first
            size = self._decode_size if self.media.has_video else None
            self.player.play(self.media.path, self.clip.start_s, self.clip.end_s, size, has_audio=self.media.has_audio)
        except (MediaError, ValueError) as exc:
            self.set_status(str(exc), error=True)
            messagebox.showerror("Cannot preview", str(exc))
            return
        self._scrub_token += 1                          # ignore any still frame that is on its way
        self.preview_btn.set_text("Stop preview")
        sound = "" if self.player.has_audio_output or not self.media.has_audio else \
            " (no sound: ffplay was not found - install the full FFmpeg to hear previews)"
        self.set_status(f"Previewing {format_time(self.clip.start_ms)} \u2192 {format_time(self.clip.end_ms)}{sound}.",
                        error=bool(sound))
        self._play_tick()

    def _play_tick(self):
        self._play_job = None
        p = self.player
        if not p.playing:
            return
        frame = p.latest()
        if frame is not None and frame[0] != getattr(self, "_shown_frame_no", None) and self._decode_size:
            self._shown_frame_no = frame[0]
            try:
                self._show_frame(Image.frombytes("RGB", self._decode_size, frame[1]))
            except Exception:
                pass
        self.view_var.set(f"\u25B6  {format_time(to_ms(p.position()))}   /   end {format_time(self.clip.end_ms)}")
        if p.finished:
            self.stop_clip_preview(status="Preview finished.")
            return
        self._play_job = self.root.after(15, self._play_tick)

    def stop_clip_preview(self, status: Optional[str] = None):
        was = self.player.playing
        self.player.stop()
        if self._play_job is not None:
            try:
                self.root.after_cancel(self._play_job)
            except tk.TclError:
                pass
            self._play_job = None
        self._shown_frame_no = None
        try:
            self.preview_btn.set_text("Preview clip")
        except AttributeError:
            pass
        if was and self.media:
            self._scrub("start")                        # back to the first frame of the clip
        if status:
            self.set_status(status)

    # ------------------------------------------------------------------ viewer
    def _viewer_size(self):
        w = self._spec.video_w if self._spec else 0
        return (w, int(round(w * 9 / 16))) if w else None

    def _setup_viewer(self, info: MediaInfo):
        """Show the viewer for a new file: video -> its first frame; audio only -> the cover picture."""
        self._view_frame = None
        self._decode_size = fit_size(info.width, info.height, *DECODE_BOX) if info.has_video else None
        if info.has_video:
            self.view_box.grid()
            self.view_var.set("Loading the first frame\u2026")
            self._scrub("start")
        elif self.active_cover_path():
            self.view_box.grid()
            self._show_cover_in_viewer()
            self.view_var.set("Audio only \u2014 the cover is shown")
        else:
            self.view_box.grid_remove()
        self.root.after(30, lambda: self._relayout(force=True))

    def _show_cover_in_viewer(self):
        try:
            path = self.active_cover_path()
            if path and Image:
                self._show_frame(Image.open(path).convert("RGB"))
        except Exception:
            pass

    def _scrub(self, which: str):
        """Show the frame under the Start or End handle (debounced; only the newest position is decoded)."""
        if not self.media or not self.media.has_video or not self._decode_size:
            return
        if self.player.playing:
            self.stop_clip_preview()                    # moving a handle ends the preview
        # the End handle shows the LAST frame inside the clip (end is exclusive); 45 ms covers 24-60 fps sources
        t = self.clip.start_s if which == "start" else max(self.clip.start_s, self.clip.end_s - END_FRAME_BACK)
        self._scrub_which = which
        self._scrub_target = t
        self.view_var.set(("Start" if which == "start" else "End") + f"  {format_time(to_ms(t if which == 'start' else self.clip.end_s))}")
        if self._scrub_job is None:
            self._scrub_job = self.root.after(40, self._scrub_kick)

    def _scrub_kick(self):
        self._scrub_job = None
        if self._scrub_busy or self._scrub_target is None or not self.media:
            return
        t, self._scrub_target = self._scrub_target, None
        self._scrub_busy = True
        self._scrub_token += 1
        token, src, size = self._scrub_token, self.media.path, self._decode_size
        self.runner.run(lambda: grab_frame(src, t, *size),
                        lambda data: self._on_scrub_frame(data, token, size),
                        lambda exc: self._on_scrub_frame(None, token, size, exc))

    def _on_scrub_frame(self, data, token, size, exc=None):
        self._scrub_busy = False
        if token == self._scrub_token and data and not self.player.playing and size == self._decode_size:
            try:
                self._show_frame(Image.frombytes("RGB", size, data))
            except Exception:
                pass
        elif exc is not None and token == self._scrub_token:
            self.view_var.set("Could not show this frame: " + str(exc))
        if self._scrub_target is not None:              # the handle moved again while decoding
            self._scrub_kick()

    def _show_frame(self, im):
        """Fit ``im`` into the rounded 16:9 viewer (letterboxed on the card's inset colour) and display it."""
        self._view_frame = im
        box = self._viewer_size()
        if not box or not (Image and ImageTk):
            return
        bw, bh = box
        t = self.theme
        canvas = Image.new("RGB", box, t.bg)
        fw, fh = fit_size(im.width, im.height, bw, bh)
        canvas.paste(im.resize((fw, fh), Image.BILINEAR), ((bw - fw) // 2, (bh - fh) // 2))
        mask = self._view_mask.get(box)
        if mask is None:
            mask = round_corners(Image.new("RGB", box, "#FFFFFF"), max(10, bw // 22)).getchannel("A")
            self._view_mask = {box: mask}
        out = Image.new("RGBA", box, (0, 0, 0, 0))
        out.paste(canvas, (0, 0), mask)
        if self._view_photo is None or (self._view_photo.width(), self._view_photo.height()) != box:
            self._view_photo = ImageTk.PhotoImage(out)
            self.viewer.configure(image=self._view_photo)
        else:
            self._view_photo.paste(out)             # in place: no flicker during playback

    def export(self):
        if "export" in self._busy:
            return
        try:
            if not self.media:
                raise MediaError("Choose or download a media file first.")
            caption = self.current_caption()
            if not caption:
                raise MediaError("The caption is incomplete. Fetch a Spotify track; title, artist and year are required.")
            if not find_tool("ffmpeg"):
                raise MediaError(FFMPEG_HELP)
            self.clip.validate()
            plan = plan_export(self.export_mode_var.get(), self.media)
            if plan.mode == MODE_COVER and not (self.active_cover_path() or (self.track and self.track.cover_url)):
                raise MediaError("There is no cover image. Fetch the Spotify track (its album cover is used) or choose a custom cover.")
            outdir = Path(self.out_var.get()).expanduser()
            target = outdir / (safe_filename(f"{self.title_var.get()} - {self.artist_var.get()}") + ".mp4")
            if target.exists() and not messagebox.askyesno("Replace existing video?", f"{target.name} already exists.\n\nReplace it?"):
                return
        except (MediaError, ValueError) as exc:
            self.set_status(str(exc), error=True)
            messagebox.showerror("Cannot export", str(exc))
            return
        if plan.notice:
            self.set_status(plan.notice)
        info, start, end, track = self.media, self.clip.start_s, self.clip.end_s, self.track
        cover_cache = app_data_dir() / "cache" / f"cover_{track.track_id or 'track'}.jpg"
        self.cancel.clear()
        self._set_busy("export", True)
        self.set_status("Exporting\u2026")

        def work():
            cover = None
            if plan.mode == MODE_COVER:
                chosen = self.active_cover_path()
                cover = chosen if (chosen and Path(chosen).exists()) else fetch_cover(track.cover_url, cover_cache)
            return run_export(mode=plan.mode, info=info, cover=str(cover) if cover else None, start=start, end=end,
                              output=target, cancel=self.cancel,
                              progress=lambda f: self.runner.post(self._progress, f"Exporting\u2026 {int(f * 100)}%", f))

        self.runner.run(work, lambda p: self._on_exported(p, caption), self._on_export_error)

    def _on_export_error(self, exc):
        self._set_busy("export", False)
        msg = str(exc) if isinstance(exc, MediaError) else f"Unexpected error: {exc}"
        self.set_status("Export failed: " + msg.splitlines()[0], error=True)
        messagebox.showerror("Export failed", msg)

    def _on_exported(self, path: Path, caption: str):
        self._set_busy("export", False)
        note = ""
        try:
            res = append_caption(Path(path).parent, caption)
            note = ("Caption added to " if res.appended else "Caption already in ") + res.path.name
        except (OSError, ValueError) as exc:
            note = f"The video was saved, but captions.txt could not be updated: {exc}"
        self._last_export = Path(path)
        copied = ""
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(caption)
            copied = " Caption copied to the clipboard."
        except tk.TclError:
            pass
        self.set_status(f"Export complete: {Path(path).name}.{copied} {note}")      # status bar only - no pop-up
        self.play_export_chime()

    def play_export_chime(self):
        """Soft two-note chime when an export finishes (off with "export_sound": false in preferences.json)."""
        if self.prefs.get("export_sound") is False:
            return
        if not sound.play_chime():
            try:
                self.root.bell()                        # no sound player available: at least the system beep
            except tk.TclError:
                pass
    def open_output_folder(self):
        """Open the export folder; if this session exported a video there, show it selected."""
        folder = Path(self.out_var.get()).expanduser()
        last = self._last_export
        if last and last.exists() and last.parent == folder:
            if self.reveal_file(last):
                return
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            self.set_status(f"Could not create the export folder: {exc}", error=True)
            return
        self.open_folder(folder)

    def reveal_file(self, path: Path) -> bool:
        """Open the file's folder with the file highlighted (Explorer / Finder). False if not supported."""
        try:
            if sys.platform == "win32":
                subprocess.Popen(["explorer", "/select,", str(path)])
            elif sys.platform == "darwin":
                subprocess.Popen(["open", "-R", str(path)])
            else:
                return False
            return True
        except Exception:
            return False

    def open_folder(self, folder: Path):
        try:
            if sys.platform == "win32":
                os.startfile(str(folder))  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(folder)])
            else:
                subprocess.Popen(["xdg-open", str(folder)])
        except Exception as exc:
            self.set_status(f"Could not open the folder: {exc}", error=True)

    # -------------------------------------------------------------------- splash
    def _start_splash(self):
        """Logo on a blank window fades in, fades out, then the app fades in."""
        if not self._splash_on:
            return
        if not self.animations_on():
            self._finish_splash()
            return
        self._home = None
        t = self.theme
        try:
            h = max(160, min(300, int(self.root.winfo_height() * 0.34)))
            self.overlay = tk.Frame(self.root, bg=t.bg)
            self.overlay.place(x=0, y=0, relwidth=1, relheight=1)
            self.overlay.lift()
            self._photos["splash"] = self._logo_photo(t.dark, h) if (Image and ImageTk) else None
            lbl = tk.Label(self.overlay, bg=t.bg, bd=0)
            if self._photos["splash"] is not None:
                lbl.configure(image=self._photos["splash"])
            lbl.place(relx=0.5, rely=0.5, anchor="center")
        except Exception:
            self._finish_splash()
            return
        self._splash_steps = splash_plan.plan()
        self._splash_i = 0
        self.root.after(40, self._splash_step)

    def _splash_step(self):
        if self._splash_i >= len(self._splash_steps):
            self._finish_splash()
            return
        phase, alpha, delay, offset = self._splash_steps[self._splash_i]
        self._splash_i += 1
        try:
            if phase == splash_plan.PHASE_SWAP and self.overlay is not None:
                self.overlay.destroy()
                self.overlay = None
                self._home = (self.root.winfo_x(), self.root.winfo_y())
            self.root.attributes("-alpha", alpha)
            if self._home and phase in (splash_plan.PHASE_SWAP, splash_plan.PHASE_APP_IN):
                self.root.geometry(f"+{self._home[0]}+{self._home[1] + offset}")       # slide up into place
        except tk.TclError:
            self._finish_splash()
            return
        self.root.after(delay, self._splash_step)

    def _finish_splash(self):
        try:
            if self.overlay is not None:
                self.overlay.destroy()
                self.overlay = None
            self.root.attributes("-alpha", 1.0)
            if getattr(self, "_home", None):
                self.root.geometry(f"+{self._home[0]}+{self._home[1]}")
        except tk.TclError:
            pass

    def on_close(self):
        self._stop_preview()
        self.player.stop()
        self.cancel.set()
        self.prefs.save()
        self.root.destroy()
