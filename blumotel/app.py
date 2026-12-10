"""BLUMOTEL - the Tkinter interface (the "studio" design).

Layout (wide windows):  [ record | source list / the cut / playlist | caption + library ]
with the step counter and link field on top and the status line at the bottom. The colours come from the
album cover. All slow work (Spotify, yt-dlp, FFmpeg) runs on worker threads through ``TaskRunner``; callbacks
come back on the UI thread. Pure logic lives in the other modules and is unit tested.
"""
from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path
from typing import Dict, List, Optional

import tkinter as tk
from tkinter import filedialog, messagebox

from . import APP_NAME, fonts
from . import crop as cropper
from . import sound, updater
from . import splash as splash_plan
from .artwork import fetch_cover, fetch_thumb, prepare_custom_cover, youtube_thumb_url
from .caption_library import CaptionLibrary
from .config import (Preferences, app_data_dir, app_dir, default_output_dir, ensure_env_template, env_file_path,
                     load_env, resource_path)
from .media import (FFMPEG_HELP, MODE_COVER, MODE_VIDEO, MediaError, MediaInfo, find_tool, plan_export,
                    probe_media, read_audio_pcm, run_export, safe_filename)
from .metadata import MAX_SUFFIX_LEN, TrackMetadata, build_caption, filter_tracks, parse_spotify_link
from .player import DECODE_BOX, ClipPlayer, PREVIEW_FPS, fit_size, grab_frame
from .setup_help import credential_status, setup_message
from .spotify import PlaylistInfo, SpotifyClient, SpotifyError
from .spotify_auth import REDIRECT_URI, AuthError, SpotifyUserAuth
from .studio import (F, Box, EditMenu, CanvasList, CoverChoice, Dot, Field, FilmStrip, Kbd, Link, Monitor, Pill, RecordPanel,
                     Segmented, StepCounter, Tabs, Text, ThinProgress, TimeReadout, Toast, Toggle, Wordmark, dim, hair,
                     photo, smooth_pill, spaced)
from .tasks import TaskRunner
from .themes import (MODE_DARK, MODE_LIGHT, MODE_SYSTEM, Theme, best_text_on, detect_system_dark, detect_taskbar_dark,
                     mix, resolve_dark)
from .timeline import ClipRange, format_time, to_ms
from .youtube import DownloadCancelled, VideoResult, YouTubeError, download_media, search_api, search_ytdlp, stream_url

try:
    from PIL import Image, ImageTk
    from . import studio_art as art
except ImportError:  # pragma: no cover
    Image = ImageTk = art = None

STEP_CHOICES = {"1 second": 1000, "0.1 second": 100, "0.01 second": 10, "1 millisecond": 1}
STEP_SHORT = {1000: "1 s", 100: "0.1 s", 10: "0.01 s", 1: "1 ms"}
FIELD_LABELS = {"title": "Title", "artist": "Caption artist", "artists": "All artists (Spotify)",
                "album": "Album", "year": "Year"}
END_FRAME_BACK = 0.045        # seconds before the End point that the monitor shows
WEBSITE = "https://x.com/blumotel"
SUFFIX_CHIPS = ("★", "♥", "♪", "")       # star, heart, note, none
WAVE_BARS = 140
FILM_FRAMES = 14
WIDE = 1180                  # below this (in 96-dpi pixels) the caption column becomes a slide-over panel
LEGAL_NOTE = ("Only download media you are authorised to use. Availability depends on YouTube and its terms; "
              "some videos cannot be downloaded.")


def ago(seconds: float) -> str:
    """'just now', '5 min ago', '2 h ago', 'Yesterday', '3 days ago'."""
    s = max(0, int(seconds))
    if s < 60:
        return "just now"
    if s < 3600:
        return f"{s // 60} min ago"
    if s < 86400:
        return f"{s // 3600} h ago"
    if s < 2 * 86400:
        return "Yesterday"
    return f"{s // 86400} days ago"


def short_time(ms: int) -> str:
    """'01:04.40' (minutes:seconds.hundredths) - the timecode style used on the monitor."""
    ms = max(0, int(ms))
    m, rest = divmod(ms, 60000)
    return f"{m:02d}:{rest // 1000:02d}.{(rest % 1000) // 10:02d}"


class App:
    def __init__(self, root: tk.Tk, prefs: Optional[Preferences] = None, env: Optional[Dict[str, str]] = None,
                 spotify: Optional[SpotifyClient] = None, runner: Optional[TaskRunner] = None,
                 splash: bool = True, auth: Optional[SpotifyUserAuth] = None,
                 library: Optional[CaptionLibrary] = None):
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
        self.library = library if library is not None else CaptionLibrary(app_data_dir())
        self.playlist: Optional[PlaylistInfo] = None
        self.track: Optional[TrackMetadata] = None
        self.results: List[VideoResult] = []
        self.selected: Optional[VideoResult] = None
        self.media: Optional[MediaInfo] = None
        self.cover_path: Optional[Path] = None
        self.custom_cover: Optional[Path] = None
        self.custom_cover_name = ""
        self.clip = ClipRange()
        self.baseline: Dict[str, str] = {}
        self.cancel = threading.Event()
        self.preview_proc: Optional[subprocess.Popen] = None     # ffplay window for "Play preview" of a result
        self.player = ClipPlayer()
        self.player.offset_ms = int(self.prefs.get("av_offset_ms") or 0)
        self._play_job = None
        self._decode_size = None
        self._view_frame = None
        self.crop_rect = None                                   # (x, y, w, h) in source pixels, or None
        self._thumbs: Dict[str, object] = {}                    # video id -> rounded PIL thumbnail (None = failed)
        self._thumb_photos: Dict[str, object] = {}
        self._thumb_gen = 0
        self._thumb_redraw = None
        self.crop_aspect = self.prefs.get("crop_aspect") or "9:16"
        self.cropping = False                                   # the crop editor is open on the monitor
        self._crop_drag = None
        self._scrub_target: Optional[float] = None
        self._scrub_busy = False
        self._scrub_job = None
        self._scrub_token = 0
        self._last_export: Optional[Path] = None
        self._exported_this_track = False
        self._pending_search = False
        self._search_auto = False
        self._status_before_search = ""
        self._busy = set()
        self._photos: Dict[str, object] = {}
        self._peaks_token = 0
        self._film_token = 0
        self._dl_frac: Optional[float] = None
        self._mon_size = (0, 0)
        self._mon_job = None
        self._cap_job = None
        self._cfg_job = None
        self._wide: Optional[bool] = None
        self._drawer_open = False
        self._page = "welcome"
        self._lib_query_job = None
        self._last_dark: Optional[bool] = None
        self._status_error = False
        self._cover_img = None
        self.settings_menu = None
        self.pal = art.DEFAULT_PALETTE if art else None

        root.title(APP_NAME)
        fonts.register_fonts()
        fonts.resolve_families(root)
        self.k = self._screen_scale()
        root.minsize(int(900 * self.k), int(600 * self.k))
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        root.geometry(f"{min(int(1480 * self.k), sw - 60)}x{min(int(900 * self.k), sh - 90)}")
        self._set_icon()
        self._make_vars()
        self.theme: Theme = self._make_theme(self.current_dark())
        self._build_ui()
        self.apply_theme()
        root.bind("<Configure>", self._on_configure)
        root.bind_all("<space>", self._space, add="+")
        self.edit_menu = EditMenu.install(root, lambda: self.theme)     # right-click Cut/Copy/Paste in text boxes
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        if sys.platform == "darwin":
            try:
                root.createcommand("tk::mac::Quit", self.on_close)         # Cmd+Q / app menu Quit
            except tk.TclError:
                pass
        root.after(50, self._pump)
        root.after(3000, self._poll_system_theme)
        root.after(800, self._announce_update)
        root.after(100, lambda: self._relayout(force=True))
        self._import_old_captions()
        self._sync_clip()
        self.update_caption()
        self._show_page("welcome")
        self.set_status("Ready — paste a Spotify song or playlist link.")
        self._start_splash()

    # ------------------------------------------------------------------ variables
    def _make_vars(self):
        P = self.prefs
        self.mode_var = tk.StringVar(value=P.get("mode"))
        self.url_var = tk.StringVar()
        self.title_var, self.artist_var = tk.StringVar(), tk.StringVar()
        self.artists_var, self.album_var, self.year_var = tk.StringVar(), tk.StringVar(), tk.StringVar()
        self.suffix_var = tk.StringVar(value=P.get("suffix"))
        self.custom_suffix_var = tk.StringVar(value=P.get("suffix") if P.get("suffix") not in SUFFIX_CHIPS else "")
        self.query_var = tk.StringVar()
        self.export_mode_var = tk.StringVar(value=P.get("export_mode"))
        self.out_var = tk.StringVar(value=P.get("output_dir") or default_output_dir())
        step_label = next((k for k, v in STEP_CHOICES.items() if v == P.get("fine_step_ms")), "0.1 second")
        self.step_var = tk.StringVar(value=step_label)
        self.caption_var = tk.StringVar()
        self.status_var = tk.StringVar()
        self.pl_query = tk.StringVar()
        self.lib_query = tk.StringVar()
        self._field_vars = {"title": self.title_var, "artist": self.artist_var, "artists": self.artists_var,
                            "album": self.album_var, "year": self.year_var}
        for v in self._field_vars.values():
            v.trace_add("write", lambda *_: self._on_field_edit())
        self.suffix_var.trace_add("write", lambda *_: self._on_suffix())
        self.custom_suffix_var.trace_add("write", lambda *_: self._on_custom_suffix())
        self.out_var.trace_add("write", lambda *_: self._on_out_dir())
        self.export_mode_var.trace_add("write", lambda *_: self._on_export_mode())
        self.pl_query.trace_add("write", lambda *_: self._filter_playlist())
        self.lib_query.trace_add("write", lambda *_: self._schedule_library())

    def _screen_scale(self) -> float:
        """Screen scale factor vs. 96 dpi (the app is DPI-aware on Windows, so pixel sizes are scaled by hand)."""
        try:
            return max(1.0, float(self.root.winfo_fpixels("1i")) / 96.0)
        except Exception:
            return 1.0

    def animations_on(self) -> bool:
        return bool(self.prefs.get("animations"))

    def _photo(self, img, key: Optional[str] = None):
        ph = photo(img)
        if key and ph is not None:
            self._photos[key] = ph
        return ph

    # ----------------------------------------------------------------------- icon
    def icon_files(self, dark: bool):
        """Icon images (largest first) for a dark or light taskbar/Dock."""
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
                self._photos["icon"] = photos
                self.root.iconphoto(True, *photos)
                return
        except Exception:
            pass
        try:
            self.root.iconbitmap(default=str(resource_path("assets", "icon.ico")))
        except Exception:
            pass

    # =================================================================================== UI build
    def _pill(self, parent, text, command, kind="line", **kw):
        p = Pill(parent, self.theme, text, command, kind=kind, k=self.k, **kw)
        p.animate = self.animations_on()
        return p

    def _lab(self, parent, text, right: str = "", bg="bg"):
        """'03 — THE CUT ............ SOURCE 03:35' label row."""
        row = Box(parent, self.theme, bg)
        row.columnconfigure(1, weight=1)
        left = Text(row, self.theme, spaced(text), color="dim", font=("mono", 8), bg=bg)
        left.grid(row=0, column=0, sticky="w")
        rv = tk.StringVar(value=spaced(right) if right else "")
        r = Text(row, self.theme, textvariable=rv, color="muted", font=("mono", 8), bg=bg, anchor="e")
        r.grid(row=0, column=2, sticky="e")
        row.right_var = rv
        row.left = left
        return row

    def _build_ui(self):
        r, k, t = self.root, self.k, self.theme
        r.columnconfigure(0, weight=1)
        r.rowconfigure(2, weight=1)
        P = int(32 * k)

        # ---- top bar: wordmark, step counter, link field, light/dark, settings
        top = self.top = Box(r, t)
        top.grid(row=0, column=0, sticky="ew", padx=P, pady=(int(14 * k), int(12 * k)))
        top.columnconfigure(2, weight=1)
        self.wordmark = Wordmark(top, t, k, command=self.open_website)
        self.wordmark.grid(row=0, column=0, sticky="w", padx=(0, int(22 * k)))
        self.steps = StepCounter(top, t, self._step_clicked, k)
        self.steps.grid(row=0, column=1, sticky="w")
        self.link = Field(top, t, self.url_var, placeholder="paste a Spotify link…", font=("mono", 10), k=k)
        self.link.grid(row=0, column=2, sticky="ew", padx=(int(30 * k), int(20 * k)))
        self.url_entry = self.link.entry
        self.url_entry.bind("<Return>", lambda e: self.fetch_track())
        self.fetch_btn = self.link.add_right(self._pill(self.link, "Fetch", self.fetch_track, kind="acc", height=32,
                                                        padx=16, font=("soft", 10)))
        self.cap_btn = self._pill(top, "", self.toggle_drawer, kind="round", icon="spark", height=40)
        self.mode_btn = self._pill(top, "", self.toggle_mode, kind="round", icon="sun", height=40)
        self.mode_btn.grid(row=0, column=4, padx=(0, int(10 * k)))
        self.gear = self._pill(top, "", self.open_settings, kind="round", icon="gear", height=40)
        self.gear.grid(row=0, column=5)
        Box(r, t, "hair", height=1).grid(row=1, column=0, sticky="ew")

        # ---- stage
        st = self.stage = Box(r, t)
        st.grid(row=2, column=0, sticky="nsew")
        st.rowconfigure(0, weight=1)
        self._build_welcome()
        self.record = RecordPanel(st, t, k, links=(("Edit details", self.open_details), ("Re-fetch", self.fetch_track),
                                                   ("Reset to Spotify", self.reset_fields)))
        self.vline1 = Box(st, t, "hair", width=1)
        self.center = Box(st, t)
        self.center.columnconfigure(0, weight=1)
        self.center.rowconfigure(0, weight=1)
        self.vline2 = Box(st, t, "hair", width=1)
        self.right = Box(st, t)
        self._build_source_page()
        self._build_cut_page()
        self._build_playlist_page()
        self._build_right()

        # ---- footer
        Box(r, t, "hair", height=1).grid(row=3, column=0, sticky="ew")
        self.foot = Box(r, t)
        self.foot.grid(row=4, column=0, sticky="ew", padx=P, pady=int(10 * k))
        self.foot.columnconfigure(1, weight=1)
        self.status_dot = Dot(self.foot, t, k)
        self.status_dot.grid(row=0, column=0, padx=(0, int(10 * k)))
        self.status_label = Text(self.foot, t, textvariable=self.status_var, color="muted", font=("body", 10),
                                 width=20)                     # (small requested width: long messages never push the footer)
        self.status_label.grid(row=0, column=1, sticky="ew")
        self.progress = ThinProgress(self.foot, t, k)
        self.progress.grid(row=0, column=2, padx=(int(12 * k), 0))
        self.cancel_btn = Link(self.foot, t, "Cancel", self.cancel_task, font=("body", 10))
        self.cancel_btn.grid(row=0, column=3, padx=(int(10 * k), 0))
        self.progress.grid_remove()
        self.cancel_btn.grid_remove()
        self.recent_box = Box(self.foot, t)
        self.recent_box.grid(row=0, column=4, padx=(int(24 * k), 0))
        self.out_link = Link(self.foot, t, "", self.open_output_folder, font=("mono", 8), color="muted")
        self.out_link.grid(row=0, column=5, padx=(int(24 * k), 0))
        self._render_recent()
        self._on_out_dir()
        self.toast = Toast(r, t, k)

    # ----------------------------------------------------------------------------- welcome
    def _build_welcome(self):
        t, k = self.theme, self.k
        w = self.welcome = Box(self.stage, t)
        w.columnconfigure(0, weight=1)
        w.rowconfigure(0, weight=1)
        w.rowconfigure(4, weight=2)
        self.big = tk.Canvas(w, highlightthickness=0, bd=0, height=int(330 * k), width=int(300 * k))
        self.big.grid(row=1, column=0, sticky="ew", padx=int(110 * k))
        self.big.bind("<Configure>", lambda e: self._paint_big())
        row = Box(w, t)
        row.grid(row=2, column=0, sticky="w", padx=int(110 * k), pady=(int(26 * k), 0))
        self.welcome_field = Field(row, t, self.url_var, placeholder="paste a Spotify song or playlist link…",
                                   font=("body", 14), k=k, width=48)
        self.welcome_field.grid(row=0, column=0, sticky="ew")
        self.welcome_field.entry.bind("<Return>", lambda e: self.fetch_track())
        self._pill(row, "Fetch  →", self.fetch_track, kind="acc", height=48, padx=24).grid(
            row=0, column=1, padx=(int(18 * k), 0))
        steps = Box(w, t)
        steps.grid(row=3, column=0, sticky="w", padx=int(110 * k), pady=(int(44 * k), 0))
        for i, (head, body) in enumerate((("01 TRACK", "Title, artist, year and cover\ncome from Spotify."),
                                          ("02 SOURCE", "BLUMOTEL finds it on\nYouTube for you."),
                                          ("03 CUT", "Drag IN and OUT on\nthe filmstrip."),
                                          ("04 POST", "Export the MP4. The caption\ncopies itself."))):
            col = Box(steps, t)
            col.grid(row=0, column=i, sticky="nw", padx=(0, int(54 * k)))
            Text(col, t, head, font=("display", 15)).grid(row=0, column=0, sticky="w")
            Text(col, t, body, color="muted", font=("body", 10)).grid(row=1, column=0, sticky="w", pady=(int(4 * k), 0))
        links = Box(w, t)
        links.grid(row=4, column=0, sticky="nw", padx=int(110 * k), pady=(int(30 * k), 0))
        Link(links, t, "Spotify setup", self.open_spotify_setup).grid(row=0, column=0, padx=(0, int(20 * k)))
        Link(links, t, "Use a file from this computer", self.choose_local).grid(row=0, column=1)

    def _paint_big(self):
        """'DROP A / song IN.' - sized from the real font metrics so the lines never collide."""
        import tkinter.font as tkfont
        c, t, k = self.big, self.theme, self.k
        c.delete("all")
        c.configure(bg=t.bg)
        f1 = tkfont.Font(font=F("display", 100))
        fs = tkfont.Font(font=F("serif", 88))
        asc1 = f1.metrics("ascent")
        base1 = asc1                                            # baseline of line 1
        base2 = base1 + int(asc1 * 1.02)                         # line 2 sits a cap-height below
        c.create_text(0, base1, text="DROP A", anchor="sw", fill=t.text, font=f1)
        c.create_text(0, base2, text="song", anchor="sw", fill=t.accent, font=fs)
        c.create_text(fs.measure("song") + int(26 * k), base2, text="IN.", anchor="sw", fill=t.text, font=f1)
        want = base2 + max(fs.metrics("descent"), f1.metrics("descent")) + int(6 * k)
        if int(c.cget("height") or 0) != want:
            c.configure(height=want)

    # ------------------------------------------------------------------------------- source page
    def _build_source_page(self):
        t, k = self.theme, self.k
        p = self.source_page = Box(self.center, t)
        p.columnconfigure(0, weight=1)
        p.rowconfigure(4, weight=1)
        pad = int(32 * k)
        self.src_lab = self._lab(p, "02 — SOURCE", "YOUTUBE")
        self.src_lab.grid(row=0, column=0, sticky="ew", padx=pad, pady=(int(26 * k), int(10 * k)))
        self.back_to_playlist = Link(self.src_lab, t, "‹ back to the playlist", self.show_playlist, font=("body", 9))
        head = self.src_head = tk.Canvas(p, height=int(52 * k), width=int(200 * k), highlightthickness=0, bd=0)
        head.grid(row=1, column=0, sticky="ew", padx=pad)
        self.src_sub = Text(p, t, "", color="muted", font=("body", 11))
        self.src_sub.grid(row=2, column=0, sticky="w", padx=pad, pady=(0, int(14 * k)))
        srow = Box(p, t)
        srow.grid(row=3, column=0, sticky="ew", padx=pad, pady=(0, int(12 * k)))
        srow.columnconfigure(0, weight=1)
        self.search_field = Field(srow, t, self.query_var, placeholder="search YouTube…", font=("body", 11), k=k)
        self.search_field.grid(row=0, column=0, sticky="ew")
        self.search_field.entry.bind("<Return>", lambda e: self.search_youtube())
        self.search_btn = self._pill(srow, "Search", self.search_youtube, height=36, padx=16, font=("soft", 10))
        self.search_btn.grid(row=0, column=1, padx=(int(14 * k), 0))
        self.tree = self.src_list = CanvasList(p, t, self._render_source, row_h=66, k=k,
                                               on_select=lambda i: self.on_select_result(i),
                                               on_activate=lambda i: (self.on_select_result(i), self.download_selected()),
                                               empty_text="Results appear here after Fetch.")
        self.src_list.grid(row=4, column=0, sticky="nsew", padx=(pad, int(18 * k)))
        fmt = Box(p, t)                                          # what to download: the video, or just the sound
        fmt.grid(row=5, column=0, sticky="w", padx=pad, pady=(int(16 * k), 0))
        Text(fmt, t, spaced("download as"), color="dim", font=("mono", 8)).grid(row=0, column=0, sticky="w",
                                                                                  padx=(0, int(14 * k)))
        self.dl_kind = Segmented(fmt, t, (("video", "Video"), ("audio", "Audio (MP3)")), self._dl_kind_value(),
                                 self._set_dl_kind, k)
        self.dl_kind.grid(row=0, column=1, sticky="w")
        self.dl_hint = Text(fmt, t, "", color="muted", font=("body", 9))
        self.dl_hint.grid(row=0, column=2, sticky="w", padx=(int(14 * k), 0))
        acts = Box(p, t)
        acts.grid(row=6, column=0, sticky="ew", padx=pad, pady=(int(12 * k), int(8 * k)))
        self.download_btn = self._pill(acts, "Download video", self.download_selected, kind="acc", icon="download",
                                       height=46, padx=22)
        self.download_btn.grid(row=0, column=0)
        self.play_btn = self._pill(acts, "Play preview", self.play_stream_preview, height=46)
        self.play_btn.grid(row=0, column=1, padx=(int(10 * k), 0))
        self.open_btn = self._pill(acts, "Open in browser", self.open_in_browser, height=46)
        self.open_btn.grid(row=0, column=2, padx=(int(10 * k), 0))
        self.local_btn = self._pill(acts, "Use a local file", self.choose_local, kind="ghost", height=46)
        self.local_btn.grid(row=0, column=3, padx=(int(10 * k), 0))
        self._sync_dl_kind()
        Text(p, t, LEGAL_NOTE, color="dim", font=("body", 8), wrap=int(640 * k)).grid(
            row=7, column=0, sticky="w", padx=pad, pady=(0, int(16 * k)))
        self._paint_src_head()

    def _dl_kind_value(self) -> str:
        return "audio" if self.export_mode_var.get() == MODE_COVER else "video"

    def _set_dl_kind(self, kind: str):
        """Audio (MP3) goes with 'Cover + audio' (the Spotify cover as the picture); Video with 'Trim video'."""
        self.export_mode_var.set(MODE_COVER if kind == "audio" else MODE_VIDEO)

    def _sync_dl_kind(self):
        kind = self._dl_kind_value()
        try:
            self.dl_kind.set(kind)
            self.dl_hint.configure(text="sound only · the cover is the picture" if kind == "audio"
                                   else "picture + sound · trim or crop it")
            if "download" not in self._busy and not self.download_btn.text.startswith("Downloaded"):
                self.download_btn.set_text("Download MP3" if kind == "audio" else "Download video")
        except AttributeError:
            pass

    def _paint_src_head(self, count: Optional[int] = None, searching: bool = False):
        c, t, k = self.src_head, self.theme, self.k
        c.delete("all")
        c.configure(bg=t.bg)
        import tkinter.font as tkfont
        fn = tkfont.Font(font=F("display", 28))
        if searching:
            c.create_text(0, int(26 * k), text="Searching YouTube…", anchor="w", fill=t.text, font=F("serif", 28))
            return
        n = len(self.results) if count is None else count
        num = f"{n:02d}" if n < 100 else str(n)
        c.create_text(0, int(26 * k), text=num, anchor="w", fill=t.accent, font=fn)
        c.create_text(fn.measure(num) + int(14 * k), int(28 * k), text="takes found on YouTube" if n != 1 else
                      "take found on YouTube", anchor="w", fill=t.text, font=F("serif", 28))

    def _thumb_size(self):
        k = self.k
        return int(84 * k), int(84 * k * 9 / 16)

    def _render_source(self, cv, i, v: VideoResult, x, y, w, h, sel):
        t, k = self.theme, self.k
        cv.create_text(x + int(14 * k), y + h / 2, text=f"{i + 1:02d}", anchor="w",
                       fill=t.accent if sel else dim(t), font=F("display", 17))
        tw, th = self._thumb_size()
        ix = x + int(54 * k)
        ph = self._thumb_photo(v)
        if ph is not None:
            cv.create_image(ix, y + h / 2, image=ph, anchor="w")
        else:                                                  # placeholder while it loads (or if it can't)
            smooth_pill(cv, ix, y + (h - th) / 2, ix + tw, y + (h + th) / 2, mix(t.bg, t.text, 0.08),
                        radius=int(6 * k))
        right_w = int(170 * k)
        tx = ix + tw + int(16 * k)
        cv.create_text(tx, y + h / 2 - int(9 * k), text=v.title, anchor="w", fill=t.text, font=F("body", 11),
                       width=max(60, w - tx - right_w))
        cv.create_text(tx, y + h / 2 + int(11 * k), text=v.channel or "unknown channel", anchor="w", fill=t.muted,
                       font=F("serif", 12))
        cv.create_text(w - int(80 * k), y + h / 2, text=v.views_text, anchor="e", fill=dim(t), font=F("mono", 8))
        cv.create_text(w - int(14 * k), y + h / 2, text=v.duration_text, anchor="e", fill=t.muted, font=F("mono", 10))

    def _thumb_photo(self, v: VideoResult):
        im = self._thumbs.get(v.id)
        if im is None:
            return None
        ph = self._thumb_photos.get(v.id)
        if ph is None:
            try:
                ph = self._thumb_photos[v.id] = photo(im)
            except Exception:
                return None
        return ph

    def _load_thumbs(self, results):
        """Download the YouTube thumbnails one after another in the background; rows fill in as they arrive."""
        self._thumb_gen += 1
        gen, size, k = self._thumb_gen, self._thumb_size(), self.k
        todo = [(v.id, youtube_thumb_url(v.id, v.thumbnail)) for v in results if v.id not in self._thumbs]
        if not todo:
            return
        if len(self._thumbs) > 300:                            # keep the cache small
            self._thumbs.clear()
            self._thumb_photos.clear()

        def work():
            for vid, url in todo:
                if gen != self._thumb_gen:
                    return
                im = fetch_thumb(url, size, radius=int(6 * k))
                if im is not None:
                    self.runner.post(self._on_thumb, vid, im)

        self.runner.run(work)

    def _on_thumb(self, vid, im):
        self._thumbs[vid] = im
        self._thumb_photos.pop(vid, None)
        if self._thumb_redraw is None:
            try:
                self._thumb_redraw = self.root.after(60, self._redraw_thumbs)
            except tk.TclError:
                pass

    def _redraw_thumbs(self):
        self._thumb_redraw = None
        try:
            self.src_list.redraw()
        except tk.TclError:
            pass

    # ---------------------------------------------------------------------------------- cut page
    def _build_cut_page(self):
        t, k = self.theme, self.k
        p = self.cut_page = Box(self.center, t)
        p.columnconfigure(0, weight=1)
        p.rowconfigure(1, weight=1)
        pad = int(32 * k)
        self.cut_lab = self._lab(p, "03 — THE CUT", "")
        self.cut_lab.grid(row=0, column=0, sticky="ew", padx=pad, pady=(int(26 * k), int(14 * k)))
        Link(self.cut_lab, t, "change source", lambda: self._show_page("source"), font=("body", 9)).grid(
            row=0, column=1, sticky="e", padx=(0, int(16 * k)))
        self.mon_box = Box(p, t)
        self.mon_box.grid(row=1, column=0, sticky="nsew", padx=pad)
        self.mon_box.columnconfigure(0, weight=1)
        self.mon_box.rowconfigure(0, weight=1)
        self.viewer = Monitor(self.mon_box, t, on_click=self._viewer_click)
        self.viewer.grid(row=0, column=0, sticky="n")
        self.mon_box.bind("<Configure>", lambda e: self._schedule_monitor())
        for seq, fn in (("<ButtonPress-1>", self._crop_press), ("<B1-Motion>", self._crop_motion),
                        ("<ButtonRelease-1>", self._crop_release), ("<Motion>", self._crop_hover)):
            self.viewer.bind(seq, fn, add="+")
        cb = self.crop_bar = Box(self.mon_box, t)
        cb.columnconfigure(1, weight=1)
        self.crop_seg = Segmented(cb, t, [(key, "Full" if key == "orig" else lbl) for key, lbl in cropper.ASPECTS],
                                  self.crop_aspect, self._set_crop_aspect, k)
        self.crop_seg.grid(row=0, column=0, sticky="w")
        self.crop_reset = Link(cb, t, "reset", self._reset_crop, font=("body", 9))
        self.crop_reset.grid(row=0, column=2, sticky="e", padx=(int(10 * k), int(12 * k)))
        self.crop_done = self._pill(cb, "Done", self._finish_crop, kind="solid", icon="check", height=36, padx=14,
                                    font=("soft", 10))
        self.crop_done.grid(row=0, column=3, sticky="e")
        self.wave = self.film = FilmStrip(p, t, self._on_wave, self._key_nudge, k)
        self.film.grid(row=2, column=0, sticky="ew", padx=pad, pady=(int(16 * k), 0))
        self._build_trim_bar(p, pad)
        acts = self.cut_acts = Box(p, t)
        acts.grid(row=4, column=0, sticky="ew", padx=pad, pady=(int(18 * k), int(22 * k)))
        acts.columnconfigure(2, weight=1)
        self.preview_btn = self._pill(acts, "Preview cut", self.preview_clip, icon="play", height=46, padx=20)
        self.preview_btn.grid(row=0, column=0)
        self.mode_seg = Segmented(acts, t, ((MODE_VIDEO, "Trim video"), (MODE_COVER, "Cover + audio")),
                                  self.export_mode_var.get(), lambda v: self.export_mode_var.set(v), k)
        self.mode_seg.grid(row=0, column=1, padx=(int(12 * k), 0))
        self.crop_btn = self._pill(acts, "Crop", self.toggle_crop, kind="ghost", icon="crop", height=40, padx=12,
                                   font=("body", 10))
        self.crop_btn.grid(row=0, column=3, padx=(0, int(8 * k)))
        self.export_btn = self._pill(acts, "Export MP4  →", self.export, kind="acc", height=46, padx=26)
        self.export_btn.grid(row=0, column=4, sticky="e")
        self._acts_compact = None
        acts.bind("<Configure>", lambda e: self._fit_acts(e.width))

    def _build_trim_bar(self, p, pad):
        """START  ‹ ›  ·  CLIP LENGTH + step  ·  END  ‹ ›   (each end has its own nudge buttons)."""
        t, k = self.theme, self.k
        bar = self.trim_bar = Box(p, t)
        bar.grid(row=3, column=0, sticky="ew", padx=pad, pady=(int(14 * k), 0))
        for c, w in ((0, 1), (1, 0), (2, 1)):
            bar.columnconfigure(c, weight=w)
        self.trim = {}
        for which, col, side, title in (("start", 0, "w", "START"), ("end", 2, "e", "END")):
            blk = Box(bar, t)
            blk.grid(row=0, column=col, sticky=side)
            lab = Text(blk, t, spaced(title), color="dim", font=("mono", 8), anchor=side)
            lab.grid(row=0, column=0, sticky=side)
            val = Text(blk, t, "—", font=("display", 26), anchor=side, cursor="hand2")
            val.grid(row=1, column=0, sticky=side)
            val.bind("<Button-1>", lambda e, w=which: self._pick_handle(w))
            lab.bind("<Button-1>", lambda e, w=which: self._pick_handle(w))
            nud = Box(blk, t)
            nud.grid(row=2, column=0, sticky=side, pady=(int(6 * k), 0))
            left = self._pill(nud, "", lambda w=which: self._nudge_from(w, -1), kind="round", icon="chev_l", height=34)
            right = self._pill(nud, "", lambda w=which: self._nudge_from(w, 1), kind="round", icon="chev_r", height=34)
            left.grid(row=0, column=0, padx=(0, int(6 * k)))
            right.grid(row=0, column=1)
            self.trim[which] = {"label": lab, "value": val, "left": left, "right": right}
        mid = Box(bar, t)
        mid.grid(row=0, column=1, sticky="n", padx=int(12 * k))
        Text(mid, t, spaced("clip length"), color="dim", font=("mono", 8), anchor="center").grid(row=0, column=0)
        self.len_val = Text(mid, t, "—", color="accent", font=("display", 20), anchor="center")
        self.len_val.grid(row=1, column=0, pady=(int(2 * k), 0))
        self.step_btn = self._pill(mid, self._step_text(), self._step_menu, kind="line", height=32, padx=14,
                                   font=("mono_b", 9), icon="caret", icon_right=True)
        self.step_btn.grid(row=2, column=0, pady=(int(6 * k), 0))
        self.start_l, self.start_r = self.trim["start"]["left"], self.trim["start"]["right"]
        self.end_l, self.end_r = self.trim["end"]["left"], self.trim["end"]["right"]
        self.times = _TimesView(self)

    def _pick_handle(self, which: str):
        """Click START or END: that end becomes the one the arrow keys move, and the monitor shows it."""
        if not self.clip.has_media:
            return
        self.film.active = which
        self.film.schedule()
        self._sync_nudge_label()
        self._scrub(which)

    def _nudge_from(self, which: str, direction: int):
        self.film.active = which
        self._sync_nudge_label()
        self._nudge(which, direction)

    def _style_preview_btn(self, playing: Optional[bool] = None):
        if playing is None:
            playing = self.player.playing
        compact = bool(self._acts_compact)
        b = self.preview_btn
        b.set_icon("pause" if playing else "play")
        b.set_text("" if compact else ("Stop" if playing else "Preview cut"))
        b.set_kind("danger" if playing else ("round" if compact else "line"))

    def _fit_acts(self, width: int):
        """Narrow centre column: Preview and Crop become icon buttons so Export always fits."""
        compact = width < int(640 * self.k)
        if compact == self._acts_compact:
            return
        self._acts_compact = compact
        self._style_preview_btn()
        self._crop_ui()

    def _step_menu(self):
        t = self.theme
        m = tk.Menu(self.root, tearoff=0, bg=t.surface, fg=t.text, activebackground=t.accent,
                    activeforeground=best_text_on(t.accent), bd=0, relief="flat", font=F("body", 10))
        self._step_choice = tk.IntVar(value=self._step_ms())   # the menu ticks the current step itself
        for ms in (1000, 100, 10, 1):
            m.add_radiobutton(label="Step " + STEP_SHORT[ms], value=ms, variable=self._step_choice,
                              command=lambda v=ms: self._set_step(v))
        b = self.step_btn
        try:
            m.tk_popup(b.winfo_rootx(), b.winfo_rooty() + b.winfo_height() + int(4 * self.k))
        finally:
            try:
                m.grab_release()
            except tk.TclError:
                pass

    def _set_step(self, ms: int):
        self.step_var.set(next(k for k, v in STEP_CHOICES.items() if v == ms))
        self._on_step()
        self.step_btn.set_text(self._step_text())

    def _step_text(self) -> str:
        return "step " + STEP_SHORT.get(self._step_ms(), "0.1 s")

    def _cycle_step(self):
        order = [1000, 100, 10, 1]
        cur = self._step_ms()
        self._set_step(order[(order.index(cur) + 1) % len(order)] if cur in order else 100)

    def _swap_active(self):
        self.film.active = "end" if self.film.active == "start" else "start"
        self.film.schedule()
        self._sync_nudge_label()
        self._scrub(self.film.active)

    def _sync_nudge_label(self):
        """The end the arrow keys move is lit in the accent colour."""
        for which, w in self.trim.items():
            on = self.film.active == which and self.clip.has_media
            w["label"].set_color("accent" if on else "dim")

    # ------------------------------------------------------------------------------ playlist page
    def _build_playlist_page(self):
        t, k = self.theme, self.k
        p = self.playlist_page = Box(self.center, t)
        p.columnconfigure(0, weight=1)
        p.rowconfigure(4, weight=1)
        pad = int(32 * k)
        self.pl_lab = self._lab(p, "01 — PLAYLIST", "")
        self.pl_lab.grid(row=0, column=0, sticky="ew", padx=pad, pady=(int(26 * k), int(10 * k)))
        self.pl_title = Text(p, t, "", font=("display", 30))
        self.pl_title.grid(row=1, column=0, sticky="w", padx=pad)
        self.pl_by = Text(p, t, "", color="muted", font=("serif", 16))
        self.pl_by.grid(row=2, column=0, sticky="w", padx=pad, pady=(0, int(14 * k)))
        row = Box(p, t)
        row.grid(row=3, column=0, sticky="ew", padx=pad, pady=(0, int(12 * k)))
        row.columnconfigure(0, weight=1)
        self.pl_search = Field(row, t, self.pl_query, placeholder="search in playlist…", font=("body", 11), k=k)
        self.pl_search.grid(row=0, column=0, sticky="ew", padx=(0, int(18 * k)))
        self.pl_filter = "all"
        self.pl_filter_btns = {}
        for i, (key, text) in enumerate((("all", "All"), ("todo", "Not clipped"), ("done", "Clipped"))):
            b = self._pill(row, text, lambda kk=key: self._set_pl_filter(kk), height=34, padx=14, font=("body", 10))
            b.grid(row=0, column=1 + i, padx=(int(6 * k), 0))
            self.pl_filter_btns[key] = b
        self._set_pl_filter("all", refresh=False)
        self.pl_tree = CanvasList(p, t, self._render_playlist_row, row_h=58, k=k,
                                  on_select=lambda i: self.on_select_playlist_track(i), empty_text="No songs match.")
        self.pl_tree.grid(row=4, column=0, sticky="nsew", padx=(pad, int(18 * k)), pady=(0, int(18 * k)))
        self.pl_frame = self.playlist_page
        self._pl_indexes: List[int] = []

    def _render_playlist_row(self, cv, i, idx, x, y, w, h, sel):
        t, k = self.theme, self.k
        tr = self.playlist.tracks[idx]
        clipped = tr.track_id in set(self.prefs.get("clipped_ids") or [])
        cv.create_text(x + int(14 * k), y + h / 2, text=f"{idx + 1:02d}", anchor="w",
                       fill=t.accent if sel else dim(t), font=F("display", 16))
        tx = x + int(64 * k)
        col3 = max(tx + int(200 * k), w - int(330 * k))
        cv.create_text(tx, y + h / 2 - int(9 * k), text=tr.title, anchor="w", fill=t.text, font=F("body", 11),
                       width=max(60, col3 - tx - 20))
        cv.create_text(tx, y + h / 2 + int(11 * k), text=tr.caption_artist, anchor="w", fill=t.muted,
                       font=F("serif", 12))
        cv.create_text(col3, y + h / 2, text=tr.album, anchor="w", fill=t.muted, font=F("body", 10),
                       width=int(200 * k))
        cv.create_text(w - int(96 * k), y + h / 2, text=tr.year or "", anchor="e", fill=dim(t), font=F("mono", 9))
        if clipped:
            cv.create_text(w - int(14 * k), y + h / 2, text="✓ Clipped", anchor="e", fill=t.accent,
                           font=F("body", 9))

    # --------------------------------------------------------------------------- right column
    def _build_right(self):
        t, k = self.theme, self.k
        rp = self.right
        rp.columnconfigure(0, weight=1)
        rp.rowconfigure(1, weight=1)
        pad = int(28 * k)
        self.tabs = Tabs(rp, t, (("caption", "04 — Caption"), ("library", f"Library · {len(self.library)}")),
                         self._on_tab, k)
        self.tabs.grid(row=0, column=0, sticky="ew", padx=pad, pady=(int(22 * k), int(12 * k)))
        # --- caption tab
        c = self.caption_tab = Box(rp, t)
        c.grid(row=1, column=0, sticky="nsew", padx=pad)
        c.columnconfigure(0, weight=1)
        self.cap_view = tk.Label(c, bd=0, anchor="w")
        self.cap_view.grid(row=0, column=0, sticky="ew", pady=(int(4 * k), int(20 * k)))
        c.bind("<Configure>", lambda e: self._schedule_caption())
        Text(c, t, spaced("sign-off"), color="dim", font=("mono", 8)).grid(row=1, column=0, sticky="w")
        chips = Box(c, t)
        chips.grid(row=2, column=0, sticky="w", pady=(int(8 * k), 0))
        self.suffix_btns = {}
        for i, sym in enumerate(SUFFIX_CHIPS):
            b = self._pill(chips, "", lambda s=sym: self._choose_suffix(s), kind="chip", height=38,
                           symbol=sym or "∅")
            b.grid(row=0, column=i, padx=(0, int(6 * k)))
            self.suffix_btns[sym] = b
        self.custom_suffix = Field(chips, t, self.custom_suffix_var, placeholder="custom…", font=("body", 11),
                                   k=k, width=6)
        self.custom_suffix.grid(row=0, column=len(SUFFIX_CHIPS), padx=(int(6 * k), 0))
        crow = Box(c, t)
        crow.grid(row=3, column=0, sticky="ew", pady=(int(18 * k), 0))
        crow.columnconfigure(0, weight=1)
        self.cap_ready_var = tk.StringVar(value="")
        self.cap_ready = Text(crow, t, textvariable=self.cap_ready_var, color="muted", font=("body", 10))
        self.cap_ready.grid(row=0, column=0, sticky="w")
        self.copy_btn = self._pill(crow, "Copy caption", self.copy_caption, kind="solid", height=38, padx=16,
                                   font=("soft", 10))
        self.copy_btn.grid(row=0, column=1, sticky="e")
        lab = self._lab(c, "COVER", "FOR COVER + AUDIO")
        lab.grid(row=4, column=0, sticky="ew", pady=(int(30 * k), int(10 * k)))
        self.spotify_cover_btn = CoverChoice(c, t, "Spotify", "ALBUM COVER", self.use_spotify_cover, k)
        self.spotify_cover_btn.grid(row=5, column=0, sticky="ew")
        self.custom_cover_btn = CoverChoice(c, t, "Custom", "CHOOSE…", self.choose_custom_cover, k)
        self.custom_cover_btn.grid(row=6, column=0, sticky="ew", pady=(int(8 * k), 0))
        self.cover_src_var = tk.StringVar(value="Cover: Spotify album cover")
        self.stamp = tk.Label(c, bd=0)
        # --- library tab
        lib = self.library_tab = Box(rp, t)
        lib.columnconfigure(0, weight=1)
        lib.rowconfigure(1, weight=1)
        self.lib_search = Field(lib, t, self.lib_query, placeholder="search captions…", font=("body", 11), k=k)
        self.lib_search.grid(row=0, column=0, sticky="ew", pady=(0, int(10 * k)))
        self.lib_list = CanvasList(lib, t, self._render_caption_row, row_h=70, k=k,
                                   on_select=self._library_click,
                                   empty_text="Every caption you export is kept here.")
        self.lib_list.grid(row=1, column=0, sticky="nsew")
        self.lib_list.cv.bind("<Button-3>", self._library_menu)
        self.lib_list.cv.bind("<Button-2>", self._library_menu)
        lf = Box(lib, t)
        lf.grid(row=2, column=0, sticky="ew", pady=(int(10 * k), int(16 * k)))
        lf.columnconfigure(1, weight=1)
        Link(lf, t, "Import captions.txt…", self.import_captions, font=("body", 9)).grid(row=0, column=0, sticky="w")
        self.lib_hint = Text(lf, t, "click = copy · right-click = delete", color="dim", font=("body", 8))
        self.lib_hint.grid(row=0, column=2, sticky="e")
        lib.grid_remove()
        self._refresh_library()

    # ================================================================================ theming
    def current_dark(self) -> bool:
        mode = self.mode_var.get()
        return resolve_dark(mode, detect_system_dark() if mode == MODE_SYSTEM else None)

    def _make_theme(self, dark: bool) -> Theme:
        if art is None:
            from .themes import derive_theme
            return derive_theme("Studio", dark, "#FFB36B")
        return art.studio_theme(self.pal, dark)

    def apply_theme(self, animate: bool = False):
        """Repaint everything for the current cover colours and Night/Day."""
        dark = self.current_dark()
        self._last_dark = dark
        self.theme = self._make_theme(dark)
        t = self.theme
        self.root.configure(bg=t.bg)
        self._paint_tree(self.root)
        self.record.apply_theme(t, self.pal)
        self._paint_big()
        self._paint_src_head(searching="search" in self._busy)
        self.mode_btn.set_icon("moon" if dark else "sun")
        self._set_titlebar(dark)
        self._render_monitor()
        self._render_caption()
        self._render_recent()
        self._update_status_style()

    def _paint_tree(self, widget):
        for child in widget.winfo_children():
            if hasattr(child, "apply_theme"):
                child.apply_theme(self.theme)
            self._paint_tree(child)

    def toggle_mode(self):
        self.mode_var.set(MODE_LIGHT if self.theme.dark else MODE_DARK)
        self.on_mode()

    def on_mode(self):
        self.prefs.update(mode=self.mode_var.get())
        self.apply_theme()

    def _poll_system_theme(self):
        try:
            if self.mode_var.get() == MODE_SYSTEM and self.current_dark() != self._last_dark:
                self.apply_theme()
            self._set_icon()
        finally:
            self.root.after(3000, self._poll_system_theme)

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

    def _set_palette_from(self, img):
        """New cover -> new colours for the whole window."""
        if art is None:
            return
        pal = art.cover_palette(img)
        if pal != self.pal:
            self.pal = pal
            self.apply_theme()

    def open_website(self):
        webbrowser.open(WEBSITE)

    # ================================================================================ layout
    def _on_configure(self, event):
        if event.widget is not self.root:
            return
        if self._cfg_job is not None:
            try:
                self.root.after_cancel(self._cfg_job)
            except tk.TclError:
                pass
        self._cfg_job = self.root.after(60, self._relayout)

    def _relayout(self, force: bool = False):
        self._cfg_job = None
        try:
            w = self.root.winfo_width()
        except tk.TclError:
            return
        wide = w >= WIDE * self.k
        if not force and wide == self._wide:
            return
        self._wide = wide
        self._grid_stage()

    def _grid_stage(self):
        st, k = self.stage, self.k
        for wdg in (self.welcome, self.record, self.vline1, self.center, self.vline2, self.right):
            wdg.grid_forget()
        try:
            self.right.place_forget()
        except tk.TclError:
            pass
        for c in range(5):
            st.columnconfigure(c, weight=0, minsize=0)
        if self._page == "welcome":
            st.columnconfigure(0, weight=1)
            self.welcome.grid(row=0, column=0, columnspan=5, sticky="nsew")
            self.cap_btn.grid_remove()
            return
        rec_w = int((400 if self._wide else 330) * k)
        st.columnconfigure(0, minsize=rec_w)
        st.columnconfigure(2, weight=1)
        self.record.configure(width=rec_w)
        self.record.grid(row=0, column=0, sticky="nsew")
        self.vline1.grid(row=0, column=1, sticky="ns")
        self.center.grid(row=0, column=2, sticky="nsew")
        if self._wide:
            st.columnconfigure(4, minsize=int(340 * k))
            self.vline2.grid(row=0, column=3, sticky="ns")
            self.right.configure(width=int(340 * k))
            self.right.grid(row=0, column=4, sticky="nsew")
            self.cap_btn.grid_remove()
            self._drawer_open = False
        else:
            self.cap_btn.grid(row=0, column=3, padx=(0, int(10 * k)))
            self._place_drawer()

    def toggle_drawer(self, open_: Optional[bool] = None):
        """Narrow windows: the caption column slides over the right side."""
        if self._wide:
            return
        self._drawer_open = (not self._drawer_open) if open_ is None else bool(open_)
        self._place_drawer()

    def _place_drawer(self):
        if self._wide or self._page == "welcome":
            return
        if self._drawer_open:
            self.right.place(in_=self.stage, relx=1.0, rely=0, relheight=1.0, anchor="ne", width=int(350 * self.k))
            self.right.lift()
        else:
            self.right.place_forget()
        self.cap_btn.set_selected(self._drawer_open)
        self.cap_btn.set_kind("solid" if self._drawer_open else "round")

    def _show_page(self, name: str):
        """'welcome', 'playlist', 'source' or 'cut'."""
        if name == "source" and not (self.track or self.results):
            name = "playlist" if self.playlist else "welcome"
        if name == "cut" and not (self.media or "download" in self._busy):
            name = "source" if self.track else ("playlist" if self.playlist else "welcome")
        changed = (name == "welcome") != (self._page == "welcome")
        self._page = name
        for pg in (self.source_page, self.cut_page, self.playlist_page):
            pg.grid_forget()
        page = {"source": self.source_page, "cut": self.cut_page, "playlist": self.playlist_page}.get(name)
        if page is not None:
            page.grid(row=0, column=0, sticky="nsew")
        if changed or self._wide is None:
            self._grid_stage()
        if name == "source":
            if self.playlist:
                self.back_to_playlist.grid(row=0, column=1, sticky="e", padx=(0, int(16 * self.k)))
            else:
                self.back_to_playlist.grid_remove()
        if name == "cut":
            self._schedule_monitor()
        self._update_steps()

    def show_playlist(self):
        if self.playlist:
            self._show_page("playlist")

    def _step_clicked(self, i: int):
        if i == 0:
            if self.playlist:
                self._show_page("playlist")
            else:
                self.open_details() if self.track else self.url_entry.focus_set()
        elif i == 1:
            self._show_page("source")
        elif i == 2:
            self._show_page("cut")
        elif i == 3:
            if self._wide:
                self.tabs.select("caption")
            else:
                self.toggle_drawer(True)

    def _update_steps(self):
        done, avail = set(), {0}
        if self.track:
            done.add(0)
            avail.add(1)
        if self.media:
            done.add(1)
            avail.add(2)
        if self._exported_this_track:
            done.add(2)
        if self.track:
            avail.add(3)
        current = {"welcome": 0, "playlist": 0, "source": 1, "cut": 2}.get(self._page, 0)
        if self._exported_this_track and self._page == "cut":
            current = 3
            done.add(2)
        try:
            self.steps.set_state(done, current, avail)
        except (AttributeError, tk.TclError):
            pass

    def _space(self, event):
        """Space bar previews the clip (unless you are typing)."""
        w = event.widget
        if isinstance(w, (tk.Entry, Pill)) or self._page != "cut":
            return None
        self.preview_clip()
        return "break"

    # ================================================================================ status
    def _update_status_style(self):
        err = self._status_error
        self.status_label.set_color("error" if err else "muted")
        self.status_dot.set_kind("error" if err else ("preview" if self.player.playing else
                                                      ("busy" if self._busy else ("ok" if self.track else "idle"))))

    def set_status(self, msg: str, error: bool = False):
        self._status_error = error
        self.status_var.set(msg)
        self._update_status_style()

    def _progress(self, msg: str, frac: Optional[float]):
        self.set_status(msg)
        self.progress.configure_value(frac or 0.0)
        if "download" in self._busy:
            self._dl_frac = frac or 0.0
            self._render_monitor()

    def _set_busy(self, name: str, on: bool):
        (self._busy.add if on else self._busy.discard)(name)
        buttons = {"fetch": self.fetch_btn, "search": self.search_btn, "download": self.download_btn,
                   "export": self.export_btn}
        if name in buttons:
            buttons[name].set_enabled(not on)
        if name == "download":
            self._dl_frac = 0.0 if on else None
            if on:
                self._show_page("cut")
            self._render_monitor()
        if {"download", "export"} & self._busy:
            self.progress.grid()
            self.cancel_btn.grid()
        else:
            self.progress.grid_remove()
            self.cancel_btn.grid_remove()
            self.progress.configure_value(0)
        self._update_status_style()

    def cancel_task(self):
        self.cancel.set()
        self.set_status("Cancelling…")

    def _pump(self):
        try:
            self.runner.pump()
        finally:
            self.root.after(50, self._pump)

    def _toast(self, title: str, sub: str, action=None, ms: int = 5000):
        try:
            self.toast.show(title, sub, action=action, ms=ms, animate=self.animations_on())
        except (AttributeError, tk.TclError):
            pass

    # ================================================================================ updates
    UPDATE_CHECK_MS = 3 * 60 * 60 * 1000

    def _announce_update(self):
        note = updater.take_update_note(resource_path())
        if note:
            self.set_status(f"BLUMOTEL was updated to the latest version ({note}).")
        self.root.after(15000, self._check_for_newer)

    def version_label(self) -> str:
        v = updater.installed_version(resource_path())
        return f"Version {v[:7]}" if v else "Version: development copy"

    def check_for_updates(self):
        if "update" in self._busy:
            return
        self._busy.add("update")
        self.set_status("Checking for updates…")
        self.runner.run(lambda: updater.check_now(resource_path()), self._on_update_check,
                        lambda e: self._on_update_check(("error", str(e))))

    def _on_update_check(self, result):
        self._busy.discard("update")
        state, detail = result
        if state == "current":
            self.set_status("BLUMOTEL is up to date.")
            self._toast("UP TO DATE", self.version_label())
        elif state == "disabled":
            self.set_status(detail)
            self._toast("UPDATES ARE OFF", "This copy isn't installed from GitHub")
        elif state == "error":
            self.set_status("Could not check for updates: " + detail, error=True)
            self._toast("COULDN'T CHECK", "Check your internet connection and try again")
        else:
            self.set_status(f"A new version of BLUMOTEL is available ({detail[:7]}).")
            if messagebox.askyesno("Update available", "A new version of BLUMOTEL is available.\n\n"
                                   "Update now? BLUMOTEL will close, install it and open again."):
                self.restart_to_update()
            else:
                self.set_status("A new version is available — it installs automatically next time you open BLUMOTEL.")

    def restart_to_update(self) -> bool:
        if getattr(sys, "frozen", False) or self._busy & {"download", "export"}:
            messagebox.showinfo("Update", "Finish the current download or export first, then try again."
                                if not getattr(sys, "frozen", False) else "Re-install BLUMOTEL to update this copy.")
            return False
        launcher = resource_path("launch.py")
        exe = sys.executable
        if sys.platform == "win32" and exe.lower().endswith("python.exe"):
            alt = Path(exe).with_name("pythonw.exe")
            exe = str(alt) if alt.exists() else exe
        try:
            subprocess.Popen([exe, str(launcher)], cwd=str(resource_path()),
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0)
        except OSError as exc:
            self.set_status(f"Could not restart BLUMOTEL: {exc}", error=True)
            return False
        self.on_close()
        return True

    def _check_for_newer(self):
        def done(latest):
            if latest:
                self.set_status("A new version of BLUMOTEL is available - it installs automatically next time you open the app.")
        if not getattr(sys, "frozen", False):
            self.runner.run(lambda: updater.newer_version_available(resource_path()), done, lambda e: None)
        try:
            self.root.after(self.UPDATE_CHECK_MS, self._check_for_newer)
        except Exception:
            pass

    # ================================================================================ settings
    def open_settings(self):
        if self.settings_menu is not None:
            self.settings_menu.close()
            return
        from .studio_dialogs import SettingsMenu
        g, r = self.gear, self.root
        try:                                     # right-aligned with the gear, just below it, inside the window
            right = (r.winfo_rootx() + r.winfo_width()) - (g.winfo_rootx() + g.winfo_width())
            y = g.winfo_rooty() - r.winfo_rooty() + g.winfo_height() + int(8 * self.k)
        except (tk.TclError, TypeError):
            right, y = int(24 * self.k), int(72 * self.k)
        self.settings_menu = SettingsMenu(self, right, y)

    def set_option(self, key: str, value):
        self.prefs.update(**{key: value})
        if key == "animations":
            self._set_animations(bool(value))
        elif key == "av_offset_ms":
            self.player.offset_ms = int(self.prefs.get("av_offset_ms") or 0)

    def _set_animations(self, on: bool):
        def walk(w):
            for c in w.winfo_children():
                if isinstance(c, Pill):
                    c.animate = on
                walk(c)
        walk(self.root)

    def open_details(self):
        if not self.track:
            messagebox.showinfo("Edit details", "Fetch a Spotify track first.")
            return
        from .studio_dialogs import DetailsDialog
        DetailsDialog(self)

    # ================================================================================ Spotify & fields
    def _reload_credentials(self) -> bool:
        self.env = load_env()
        cid, sec = self.env.get("SPOTIFY_CLIENT_ID", ""), self.env.get("SPOTIFY_CLIENT_SECRET", "")
        self.spotify.client_id, self.spotify.client_secret = cid, sec
        self.auth.client_id = cid
        return bool(cid and sec)

    def open_spotify_setup(self):
        self._reload_credentials()
        folder = app_dir()
        path = env_file_path()
        if not path.exists():
            try:
                path = ensure_env_template(folder)
            except OSError:
                pass
        try:
            from .studio_dialogs import SetupDialog
            SetupDialog(self, credential_status(self.env), REDIRECT_URI, self.auth.has_saved_login(), str(path))
        except Exception:
            messagebox.showinfo("Spotify setup", setup_message(self.env, path, self.auth.has_saved_login()))
            self.open_folder(folder)

    def fetch_track(self):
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
            self._reload_credentials()
        self._set_busy("fetch", True)
        if kind == "track":
            self.set_status("Contacting Spotify…")
            self.runner.run(lambda: self.spotify.fetch_track(url), self._on_track_from_link, self._on_track_error)
        else:
            self.set_status("Spotify will ask you to approve access in your browser (first time only)…")

            def work():
                token = self.auth.get_token(interactive=True)
                return self.spotify.fetch_playlist(url, token)

            self.runner.run(work, self._on_playlist, self._on_track_error)

    def _on_track_from_link(self, track: TrackMetadata):
        self.playlist = None
        self._on_track(track)

    def _set_pl_filter(self, key: str, refresh: bool = True):
        self.pl_filter = key
        for kk, b in self.pl_filter_btns.items():
            b.set_kind("solid" if kk == key else "line")
        if refresh:
            self._filter_playlist()

    def _filter_playlist(self):
        if not self.playlist:
            return
        tracks = self.playlist.tracks
        clipped = set(self.prefs.get("clipped_ids") or [])
        idx = filter_tracks(tracks, self.pl_query.get())
        if self.pl_filter == "todo":
            idx = [i for i in idx if tracks[i].track_id not in clipped]
        elif self.pl_filter == "done":
            idx = [i for i in idx if tracks[i].track_id in clipped]
        self._pl_indexes = idx
        self.pl_tree.set_items(idx)
        n_clipped = sum(1 for tr in tracks if tr.track_id in clipped)
        extra = f" · {self.playlist.skipped} skipped" if self.playlist.skipped else ""
        filtered = self.pl_query.get().strip() or self.pl_filter != "all"
        shown = f"{len(idx)} of {len(tracks)} songs" if filtered else f"{len(tracks)} songs"
        self.pl_lab.right_var.set(spaced(f"{shown} · {n_clipped} clipped{extra}"))

    def _on_playlist(self, info: PlaylistInfo):
        self._set_busy("fetch", False)
        self.playlist = info
        self.pl_title.configure(text=(info.name or "Playlist").upper())
        self.pl_by.configure(text=f"by {info.owner}" if info.owner else "")
        self.pl_query.set("")
        self._filter_playlist()
        if not self.track:
            self.record.set_content(title=info.name or "Playlist", artist=info.owner,
                                    facts=[("SONGS", str(len(info.tracks))),
                                           ("CLIPPED", str(sum(1 for tr in info.tracks if tr.track_id in
                                                               set(self.prefs.get("clipped_ids") or []))))],
                                    label_l="PLAYLIST", label_r="")
        self._show_page("playlist")
        self.set_status(f"Playlist loaded: {len(info.tracks)} songs. Click one to start.")
        if not info.tracks:
            messagebox.showinfo("Empty playlist", "No songs were found in that playlist.")

    def on_select_playlist_track(self, i: Optional[int] = None):
        if not self.playlist or i is None or i >= len(self._pl_indexes):
            return
        meta = self.playlist.tracks[self._pl_indexes[i]]
        if meta.year and meta.cover_url:
            self._on_track(meta)
            return
        self.set_status("Loading song details from Spotify…")
        self._set_busy("fetch", True)
        self.runner.run(lambda: self.spotify.fetch_track(meta.track_id), self._on_track, self._on_track_error)

    def _on_track_error(self, exc):
        self._set_busy("fetch", False)
        msg = str(exc) if isinstance(exc, (SpotifyError, AuthError)) else f"Unexpected error: {exc}"
        self.set_status("Spotify: " + msg, error=True)
        messagebox.showerror("Spotify lookup failed", msg)

    def _on_track(self, track: TrackMetadata):
        self._set_busy("fetch", False)
        self.stop_clip_preview()
        self.track = track
        self._exported_this_track = False
        self.baseline = {"title": track.title, "artist": track.caption_artist, "artists": track.artists_display,
                         "album": track.album, "year": track.year}
        for key, v in self.baseline.items():
            self._field_vars[key].set(v)
        self.query_var.set(f"{track.title} {track.artists[0] if track.artists else track.caption_artist}".strip())
        had_custom = self.custom_cover is not None
        self.cover_path = None
        self._cover_img = None
        if had_custom:
            self._clear_custom_cover()
        self.results, self.selected = [], None
        self.src_list.set_items([])
        self._hide_stamp()
        self._render_cover()
        self._on_field_edit()
        self._show_page("source")
        self.set_status(f"Spotify loaded: {track.title} — {track.caption_artist} ({track.year or 'no year'})."
                        + (" Custom cover cleared - using this song's album cover." if had_custom else ""))
        if not track.year:
            messagebox.showwarning("No release year", "Spotify did not return a release date for this album, "
                                   "so the caption is incomplete. You can type the year in Edit details.")
        cache = app_data_dir() / "cache" / f"cover_{track.track_id or 'track'}.jpg"
        self.runner.run(lambda: fetch_cover(track.cover_url, cache), self._on_cover,
                        lambda e: self.set_status(f"Album cover unavailable: {e}", error=True))
        if self.prefs.get("auto_search") is not False:
            self.search_youtube(auto=True)
        else:
            self._paint_src_head(0)
            self.src_sub.configure(text="Auto-search is off — click Search.")

    def active_cover_path(self) -> Optional[Path]:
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
        self.set_status("Preparing your cover image…")
        name = Path(src).name

        def ok(path):
            self.custom_cover, self.custom_cover_name = Path(path), name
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
        self._render_cover()

    def _on_cover(self, path: Path):
        self.cover_path = path
        self._cover_changed()

    def _open_image(self, path):
        try:
            if path and Image and Path(path).exists():
                im = Image.open(path)
                im.load()
                return im.convert("RGB")
        except Exception:
            pass
        return None

    def _render_cover(self):
        """Cover cards, the record sleeve, and the window colours."""
        custom = self.custom_cover is not None
        sp = self._open_image(self.cover_path)
        cu = self._open_image(self.custom_cover) if custom else None
        size = f"{sp.width} × {sp.height}" if sp is not None else ("ALBUM COVER" if self.track else "AFTER FETCH")
        self.spotify_cover_btn.set(sub=size, thumb=sp if sp is not None else False, selected=not custom)
        name = self.custom_cover_name
        self.custom_cover_btn.set(sub=((name if len(name) <= 22 else name[:21] + "…") if custom else "CHOOSE…"),
                                  thumb=cu if cu is not None else False, selected=custom)
        self.spotify_cover_btn.set_enabled(bool(self.track))
        art_img = cu if cu is not None else sp
        key = (str(self.custom_cover), str(self.cover_path))
        if getattr(self, "_cover_key", None) != key:
            self._cover_key = key
            self._cover_img = art_img
            self.record.set_cover(art_img, slide=self.animations_on())
            if art_img is not None:
                self._set_palette_from(art_img)
        if self.media and not self.media.has_video:
            self._render_monitor()

    def _record_content(self):
        if not self.track:
            if not self.playlist:
                self.record.set_content(title="No song yet", empty=True, facts=[], label_l="NOW CLIPPING")
            return
        edited = {k: bool(self.baseline) and v.get().strip() != self.baseline.get(k, "").strip()
                  for k, v in self._field_vars.items()}
        dur = to_ms(self.media.duration) if self.media else None
        facts = [("ALBUM", (self.album_var.get(), "edited" if edited["album"] else "")),
                 ("YEAR", (self.year_var.get(), "edited" if edited["year"] else "")),
                 ("CAPTION", (self.artist_var.get(), "edited" if edited["artist"] else ""))]
        if dur:
            facts.insert(2, ("SOURCE", short_time(dur)[:5]))
        self.record.set_content(title=self.title_var.get() or self.track.title, artist=self.artists_var.get()
                                or self.artist_var.get(), facts=facts, empty=False)

    def _on_field_edit(self):
        edited_any = any(bool(self.baseline) and v.get().strip() != self.baseline.get(k, "").strip()
                         for k, v in self._field_vars.items())
        self.record.set_link_enabled("Reset to Spotify", edited_any)
        self.record.set_link_enabled("Re-fetch", bool(self.url_var.get().strip()))
        self.reset_btn = _LinkState(edited_any)
        self.update_caption()
        self._record_content()

    def reset_fields(self):
        for key, v in self.baseline.items():
            self._field_vars[key].set(v)

    # ---------------------------------------------------------------------------- caption
    def _choose_suffix(self, sym: str):
        self.suffix_var.set(sym)
        if self.custom_suffix_var.get():
            self._guard_custom = True
            self.custom_suffix_var.set("")
            self._guard_custom = False

    def _on_custom_suffix(self):
        if getattr(self, "_guard_custom", False):
            return
        v = self.custom_suffix_var.get()
        if len(v) > MAX_SUFFIX_LEN:
            self.custom_suffix_var.set(v[:MAX_SUFFIX_LEN])
            return
        self.suffix_var.set(v)

    def _on_suffix(self):
        if len(self.suffix_var.get()) > MAX_SUFFIX_LEN:
            self.suffix_var.set(self.suffix_var.get()[:MAX_SUFFIX_LEN])
            return
        self.prefs.update(suffix=self.suffix_var.get())
        self.update_caption()

    def update_caption(self):
        self._sync_suffix_chips()
        if not self.track:
            self.caption_var.set("Fetch a Spotify track to see the caption")
            self._set_ready("")
        else:
            cap = build_caption(self.title_var.get(), self.artist_var.get(), self.year_var.get(), self.suffix_var.get())
            self.caption_var.set(cap or "Caption incomplete — title, artist and year are required")
            self._set_ready(("Copied ✓" if self._exported_this_track and self.prefs.get("auto_copy") is not False
                             else "Copies itself after export" if self.prefs.get("auto_copy") is not False
                             else "Ready") if cap else "")
        self._schedule_caption()

    def _set_ready(self, text: str):
        try:
            self.cap_ready_var.set(text)
        except AttributeError:
            pass

    def _sync_suffix_chips(self):
        cur = self.suffix_var.get()
        for sym, b in getattr(self, "suffix_btns", {}).items():
            b.set_selected(sym == cur)
            b.set_kind("chip")

    def current_caption(self) -> str:
        if not self.track:
            return ""
        return build_caption(self.title_var.get(), self.artist_var.get(), self.year_var.get(), self.suffix_var.get())

    def copy_caption(self):
        cap = self.current_caption()
        if not cap:
            messagebox.showinfo("Nothing to copy", "Fetch a Spotify track first (title, artist and year are needed).")
            return
        self._copy_text(cap)
        self.set_status("Caption copied to the clipboard.")
        self._set_ready("Copied ✓")
        try:
            self.root.after(2500, self.update_caption)
        except tk.TclError:
            pass

    def _copy_text(self, text: str):
        self.root.clipboard_clear()
        self.root.clipboard_append(text)

    def _schedule_caption(self):
        if self._cap_job is None:
            try:
                self._cap_job = self.root.after(40, self._render_caption)
            except (tk.TclError, AttributeError):
                self._cap_job = None

    def _render_caption(self):
        self._cap_job = None
        if art is None or not hasattr(self, "cap_view"):
            return
        t = self.theme
        try:
            w = max(160, self.caption_tab.winfo_width() - 2)          # the column's width (not the picture's own)
        except tk.TclError:
            w = 280
        if not self.track:
            runs = [("Fetch a Spotify track to see the caption", "serif", "dim")]
            size = 24
        else:
            title, artist, year, suf = (self.title_var.get(), self.artist_var.get(), self.year_var.get(),
                                        self.suffix_var.get())
            runs = [(title or "Title", "display", "ink" if title else "dim"), ("—", "body", "dim"),
                    (artist or "Artist", "serif", "acc" if artist else "dim"),
                    (f"({year})" if year else "(year)", "display", "mut")]
            if suf:
                runs.append((suf, "body", "acc"))
            size = 42 if len(title + artist) < 28 else 34 if len(title + artist) < 48 else 28
        img = art.caption_image(runs, w, fonts_by_style={"display": fonts.path("display"), "serif": fonts.path("serif"),
                                                         "body": fonts.path("body")},
                                colours={"ink": t.text, "dim": dim(t), "acc": t.accent, "mut": t.muted},
                                bg=t.bg, size=size, k=self.k)
        ph = self._photo(img, "caption")
        if ph is not None:
            self.cap_view.configure(image=ph, bg=t.bg)
        else:
            self.cap_view.configure(bg=t.bg)

    def _show_stamp(self):
        if art is None:
            return
        ph = self._photo(art.stamp("READY TO POST", "CAPTION COPIED" if self.prefs.get("auto_copy") is not False
                                   else "EXPORTED", self.theme.accent, display=fonts.path("display"),
                                   mono=fonts.path("mono"), k=self.k), "stamp")
        if ph is not None:
            self.stamp.configure(image=ph, bg=self.theme.bg)
            self.stamp.place(in_=self.caption_tab, relx=1.0, rely=1.0, anchor="se", x=-int(4 * self.k),
                             y=-int(24 * self.k))
            self.stamp.lift()
            try:
                self.root.after(7000, self._hide_stamp)
            except tk.TclError:
                pass

    def _hide_stamp(self):
        try:
            self.stamp.place_forget()
        except (tk.TclError, AttributeError):
            pass

    # ---------------------------------------------------------------------------- library
    def _on_tab(self, key: str):
        if key == "caption":
            self.library_tab.grid_remove()
            self.caption_tab.grid()
        else:
            self.caption_tab.grid_remove()
            self.library_tab.grid(row=1, column=0, sticky="nsew", padx=int(28 * self.k))
            self._refresh_library()

    def _schedule_library(self):
        if self._lib_query_job is not None:
            try:
                self.root.after_cancel(self._lib_query_job)
            except tk.TclError:
                pass
        self._lib_query_job = self.root.after(120, self._refresh_library)

    def _refresh_library(self):
        self._lib_query_job = None
        self._lib_rows = self.library.search(self.lib_query.get())
        self.lib_list.set_items(self._lib_rows)
        try:
            self.tabs.set_label("library", f"Library · {len(self.library)}")
        except AttributeError:
            pass

    def _render_caption_row(self, cv, i, e, x, y, w, h, sel):
        t, k = self.theme, self.k
        cv.create_text(x + int(4 * k), y + int(12 * k), text=e.caption, anchor="nw", fill=t.text, font=F("body", 11),
                       width=max(60, w - int(70 * k)))
        meta = ago(time.time() - e.time).upper() + (f"  ·  {Path(e.file).name}" if e.file else "")
        cv.create_text(x + int(4 * k), y + h - int(12 * k), text=meta, anchor="sw", fill=dim(t), font=F("mono", 8),
                       width=max(60, w - int(70 * k)))
        label = "COPIED" if getattr(self, "_lib_copied", None) == e.id else ("COPY" if sel or self.lib_list.hover == i else "")
        if label:
            cv.create_text(w - int(6 * k), y + h / 2, text=label, anchor="e", fill=t.accent, font=F("mono_b", 8))

    def _library_click(self, i: int):
        if 0 <= i < len(self._lib_rows):
            e = self._lib_rows[i]
            self._copy_text(e.caption)
            self._lib_copied = e.id
            self.lib_list.redraw()
            self.set_status("Copied: " + e.caption)

    def _library_menu(self, event):
        i = self.lib_list._index_at(event.y)
        if i is None or i >= len(self._lib_rows):
            return
        e = self._lib_rows[i]
        m = tk.Menu(self.root, tearoff=0)
        m.add_command(label="Copy caption", command=lambda: self._library_click(i))
        if e.file:
            m.add_command(label="Show the video", command=lambda: self._reveal_path(e.file))
        m.add_separator()
        m.add_command(label="Delete from library", command=lambda: self._library_delete(e))
        try:
            m.tk_popup(event.x_root, event.y_root)
        finally:
            try:
                m.grab_release()
            except tk.TclError:
                pass

    def _library_delete(self, e):
        if messagebox.askyesno("Delete caption", f"Remove this caption from the library?\n\n{e.caption}"):
            self.library.remove(e.id)
            self._refresh_library()

    def import_captions(self):
        p = filedialog.askopenfilename(title="Import an old captions.txt", filetypes=[("Text", "*.txt"), ("All files", "*.*")],
                                       initialdir=self.out_var.get() or None)
        if p:
            n = self.library.import_txt(Path(p))
            self._refresh_library()
            self.set_status(f"Imported {n} caption{'s' if n != 1 else ''} into the library.")

    def _import_old_captions(self):
        """First start of this version: bring in the captions.txt from the export folder, once."""
        if self.prefs.get("captions_imported"):
            return
        try:
            txt = Path(self.out_var.get()).expanduser() / "captions.txt"
            if txt.is_file():
                n = self.library.import_txt(txt)
                if n:
                    self.set_status(f"Moved {n} captions from captions.txt into the caption library.")
            self.prefs.update(captions_imported=True)
            self._refresh_library()
        except Exception:
            pass

    # ================================================================================ YouTube
    def search_youtube(self, auto: bool = False):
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
        self._paint_src_head(searching=True)
        self.src_sub.configure(text=f"“{q}”")
        before = self._status_before_search
        self.set_status((before + "  " if before else "") + "Searching YouTube…")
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
        self._paint_src_head(0)
        self.src_sub.configure(text="The search didn't work — edit the words and try again.")
        if self._search_auto:
            before = self._status_before_search
            self.set_status((before + "  " if before else "") + "YouTube search failed: " + str(exc), error=True)
        else:
            self.set_status("YouTube search failed: " + str(exc), error=True)
            messagebox.showerror("YouTube search failed", str(exc))

    def _on_results(self, payload):
        self._set_busy("search", False)
        if self._run_pending_search():
            return
        results, via = payload
        self.results = results
        self.selected = None
        self.src_list.set_items(results)
        self._load_thumbs(results)
        self._paint_src_head(len(results))
        self.src_lab.right_var.set(spaced("youtube · searched for you" if self._search_auto else "youtube"))
        if results:
            self.src_sub.configure(text="The first one is usually the official upload. Double-click to download.")
            self.src_list.select(0, notify=True)
            self.set_status(f"{len(results)} YouTube results via {via}. Pick the right one, then Download.")
        else:
            self.src_sub.configure(text="Nothing found — try different words.")
            self.set_status("No YouTube results. Try editing the search words.", error=True)

    def on_select_result(self, i: Optional[int] = None):
        if i is None:
            i = self.src_list.selected
        if i is None or not (0 <= i < len(self.results)):
            return
        self.selected = self.results[i]
        if self.src_list.selected != i:
            self.src_list.select(i)
        self.download_btn.set_text("Download MP3" if self._dl_kind_value() == "audio" else "Download video")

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
        url, title = self.selected.url, self.selected.title
        self.set_status("Preparing preview stream…")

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

        self.runner.run(lambda: stream_url(url), ok, fail)

    def download_selected(self):
        if "download" in self._busy:
            return
        if not self.selected:
            messagebox.showinfo("Select a result", "Click a YouTube result first.")
            return
        if not find_tool("ffmpeg"):
            messagebox.showerror("FFmpeg needed", FFMPEG_HELP)
            return
        dest = Path(self.out_var.get()).expanduser() / "Source Downloads"
        v = self.selected
        audio = self._dl_kind_value() == "audio"
        ffmpeg = find_tool("ffmpeg")
        self.cancel.clear()
        self.stop_clip_preview()
        self._set_busy("download", True)
        self.set_status("Starting download…")

        def work():
            return download_media(v.url, dest, audio_only=audio, video_id=v.id, cancel=self.cancel, ffmpeg=ffmpeg,
                                  progress=lambda m, f: self.runner.post(self._progress, m, f))

        self.runner.run(work, self._on_downloaded, self._on_download_error)

    def _on_downloaded(self, path: Path):
        self._set_busy("download", False)
        self.download_btn.set_text("Downloaded ✓")
        self.set_status("Download complete: " + Path(path).name)
        self.load_media(str(path))

    def _on_download_error(self, exc):
        self._set_busy("download", False)
        if isinstance(exc, DownloadCancelled):
            self.set_status("Download cancelled.")
        else:
            msg = str(exc) if isinstance(exc, YouTubeError) else f"Unexpected error: {exc}"
            self.set_status(msg, error=True)
            messagebox.showerror("Download failed", msg + "\n\n" + LEGAL_NOTE)
        if not self.media:
            self._show_page("source")

    # ================================================================================ media / clip
    def choose_local(self):
        p = filedialog.askopenfilename(title="Choose an audio or video file", filetypes=[
            ("Audio / video", "*.mp3 *.m4a *.aac *.wav *.flac *.ogg *.opus *.mp4 *.mov *.mkv *.webm *.m4v"),
            ("All files", "*.*")])
        if p:
            self.load_media(p)

    def load_media(self, path: str):
        self.set_status("Reading media…")
        self.runner.run(lambda: probe_media(path), self._on_probed, self._on_probe_error)

    def _on_probe_error(self, exc):
        msg = str(exc) if isinstance(exc, MediaError) else f"Unexpected error: {exc}"
        self.set_status(msg, error=True)
        messagebox.showerror("Cannot use this file", msg)

    def _on_probed(self, info: MediaInfo):
        self.stop_clip_preview()
        self.media = info
        self.clip.set_duration(info.duration)
        self.cut_lab.right_var.set(spaced(f"source {format_time(to_ms(info.duration))[3:]}"
                                          + (f" · {info.width}×{info.height}" if info.has_video and info.width else
                                             " · audio only")))
        self._view_frame = None
        self.crop_rect = None
        self.cropping = False
        self._crop_ui()
        self._decode_size = self._decode_for(info)
        self._show_page("cut")
        self._record_content()
        self._sync_clip()
        if info.has_video:
            self._scrub("start")
        self._load_peaks(info)
        self._load_filmstrip(info)
        self._update_steps()
        kind = "video" if info.has_video else "audio"
        self.set_status(f"Loaded {kind}: {format_time(to_ms(info.duration))}. Drag IN and OUT on the filmstrip.")

    def page_is_welcome(self) -> bool:
        return self._page == "welcome"

    def _step_ms(self) -> int:
        return STEP_CHOICES.get(self.step_var.get(), 100)

    def _on_step(self):
        self.prefs.update(fine_step_ms=self._step_ms())

    def _on_export_mode(self):
        self.prefs.update(export_mode=self.export_mode_var.get())
        self._sync_dl_kind()
        if hasattr(self, "crop_btn"):
            if self.cropping and self.export_mode_var.get() != MODE_VIDEO:
                self._finish_crop()
            self.crop_btn.set_enabled(self._can_crop())
            self._crop_ui()
            self._render_monitor()
        try:
            self.mode_seg.set(self.export_mode_var.get())
        except AttributeError:
            pass

    def _on_out_dir(self):
        self.prefs.update(output_dir=self.out_var.get())
        p = Path(self.out_var.get() or default_output_dir()).expanduser()
        parts = p.parts[-2:]
        text = ("\\" if sys.platform == "win32" else "/").join(parts)
        try:
            self.out_link.configure(text="OUT → " + text.upper())
        except AttributeError:
            pass

    def _load_peaks(self, info: MediaInfo):
        self._peaks_token += 1
        token = self._peaks_token
        self.film.set_bars([0.18] * WAVE_BARS)
        if not info.has_audio:
            return

        def done(pcm):
            if token == self._peaks_token and pcm:
                from .studio_peaks import peaks
                self.film.set_bars(peaks(pcm, WAVE_BARS))

        self.runner.run(lambda: read_audio_pcm(info.path), done, lambda e: None)

    def _load_filmstrip(self, info: MediaInfo):
        """Frames along the whole video, fetched one by one in the background (nearest keyframes: quick)."""
        self._film_token += 1
        token = self._film_token
        if not info.has_video or Image is None:
            cover = self._cover_img
            self.film.set_thumbs([cover] * FILM_FRAMES if cover is not None else [])
            return
        thumbs = [None] * FILM_FRAMES
        self.film.set_thumbs(thumbs)
        size = fit_size(info.width, info.height, 160, 90)
        src, dur = info.path, info.duration

        def work():
            for i in range(FILM_FRAMES):
                if token != self._film_token:
                    return
                t = dur * (i + 0.5) / FILM_FRAMES
                im = None
                for fast in (True, False):                  # nearest keyframe first (quick); exact frame if that fails
                    try:
                        data = grab_frame(src, t, *size, fast=fast, timeout=10)
                        im = Image.frombytes("RGB", size, data)
                        break
                    except Exception:
                        continue
                self.runner.post(self._on_film_frame, token, i, im)

        threading.Thread(target=work, daemon=True).start()

    def _on_film_frame(self, token, i, im):
        if token != self._film_token:
            return
        thumbs = list(self.film.thumbs)
        if i < len(thumbs):
            thumbs[i] = im
            self.film.set_thumbs(thumbs)

    def _on_wave(self, which: str, sec: float):
        if not self.clip.has_media:
            return
        if which == "start":
            self.clip.set_start(to_ms(sec))
        else:
            self.clip.set_end(to_ms(sec))
        self.film.active = which
        self._sync_nudge_label()
        self._sync_clip()
        self._scrub(which)

    def _sync_clip(self):
        has = self.clip.has_media
        for b in (self.start_l, self.start_r, self.preview_btn, self.export_btn):
            b.set_enabled(has and ("export" not in self._busy or b is not self.export_btn))
        self.crop_btn.set_enabled(self._can_crop())
        if has:
            self.times.set(short_time(self.clip.start_ms), short_time(self.clip.clip_ms), short_time(self.clip.end_ms))
        else:
            self.times.set("—", "—", "—")
        self.film.set_range(self.clip.start_s, self.clip.end_s, (self.clip.duration_ms or 0) / 1000.0)
        self._render_monitor()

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

    def choose_output(self):
        d = filedialog.askdirectory(title="Choose the export folder", initialdir=self.out_var.get() or None)
        if d:
            self.out_var.set(d)

    # ================================================================================ preview
    def _stop_preview(self):
        if self.preview_proc and self.preview_proc.poll() is None:
            try:
                self.preview_proc.terminate()
            except OSError:
                pass
        self.preview_proc = None

    def preview_clip(self):
        """Play IN..OUT on the monitor with sound. Pressing again stops it."""
        if self.player.playing:
            self.stop_clip_preview(status="Preview stopped.")
            return
        if self.cropping:
            self._finish_crop()
        try:
            if not self.media:
                raise MediaError("Choose or download a media file first.")
            self.clip.validate()
            self._stop_preview()
            size = self._decode_size if self.media.has_video else None
            self.player.play(self.media.path, self.clip.start_s, self.clip.end_s, size, has_audio=self.media.has_audio)
        except (MediaError, ValueError) as exc:
            self.set_status(str(exc), error=True)
            messagebox.showerror("Cannot preview", str(exc))
            return
        self._scrub_token += 1
        self._style_preview_btn(playing=True)
        self.record.set_spinning(self.animations_on())
        self.set_status(f"Previewing {short_time(self.clip.start_ms)} → {short_time(self.clip.end_ms)}…")
        self._shown_frame_no = None
        self._play_tick()

    def _play_tick(self):
        self._play_job = None
        p = self.player
        if not p.playing:
            if p.error is not None:
                self.stop_clip_preview()
                self.set_status(f"Preview failed: {p.error}", error=True)
            return
        if p.state == "playing" and not getattr(self, "_announced_sound", False):
            self._announced_sound = True
            if self.media and self.media.has_audio and not p.has_audio_output:
                self.set_status("Previewing without sound (no way to play audio was found on this computer).",
                                error=True)
        frame = p.latest()
        if frame is not None and frame[0] != getattr(self, "_shown_frame_no", None) and self._decode_size:
            self._shown_frame_no = frame[0]
            try:
                self._view_frame = Image.frombytes("RGB", self._decode_size, frame[1])
            except Exception:
                pass
            self._render_monitor()
        elif not (self.media and self.media.has_video):
            self._render_monitor()
        self._tick_n = getattr(self, "_tick_n", 0) + 1
        if self._tick_n % 3 == 0:                                  # the filmstrip playhead: ~30 updates a second
            self.film.set_playhead(p.position() if p.state == "playing" else None)
        if p.finished:
            self.stop_clip_preview(status="Preview finished.")
            return
        self._play_job = self.root.after(10, self._play_tick)

    def stop_clip_preview(self, status: Optional[str] = None):
        was = self.player.playing
        self.player.stop()
        self._announced_sound = False
        if self._play_job is not None:
            try:
                self.root.after_cancel(self._play_job)
            except tk.TclError:
                pass
            self._play_job = None
        self._shown_frame_no = None
        try:
            self._style_preview_btn(playing=False)
            self.film.set_playhead(None)
            self.record.set_spinning(False)
        except AttributeError:
            pass
        self._update_status_style()
        if was and self.media:
            self._scrub("start")
        else:
            self._render_monitor()
        if status:
            self.set_status(status)

    # ================================================================================ monitor
    def _schedule_monitor(self):
        if self._mon_job is None:
            try:
                self._mon_job = self.root.after(30, self._fit_monitor)
            except (tk.TclError, AttributeError):
                self._mon_job = None

    def _fit_monitor(self):
        self._mon_job = None
        try:
            w, h = self.mon_box.winfo_width(), self.mon_box.winfo_height()
        except tk.TclError:
            return
        if self.cropping:
            try:
                h -= self.crop_bar.winfo_reqheight() + int(12 * self.k)
            except tk.TclError:
                pass
        if w < 50 or h < 50:
            return
        mw = int(min(w, h * 16 / 9))
        mw -= mw % 2
        size = (mw, int(mw * 9 / 16))
        if size != self._mon_size:
            self._mon_size = size
            self._render_monitor()

    def _viewer_size(self):
        return self._mon_size if self._mon_size[0] > 40 else None

    def _viewer_click(self):
        if self.cropping:
            return
        if self.media:
            self.preview_clip()
        elif "download" not in self._busy:
            self.choose_local()

    def _render_monitor(self):
        box = self._viewer_size()
        if not box or art is None or not hasattr(self, "viewer"):
            return
        t, k = self.theme, self.k
        try:
            if self._dl_frac is not None:
                v = self.selected
                img = art.monitor_message(box, page=t.bg, fill=t.surface, line=hair(t), ink=t.text, muted=t.muted,
                                          body=fonts.path("body"), display=fonts.path("display"), title="DOWNLOADING",
                                          sub=(v.title[:60] if v else ""), k=k, progress=self._dl_frac)
            elif not self.media:
                img = art.monitor_message(box, page=t.bg, fill=t.surface, line=dim(t), ink=t.text, muted=t.muted,
                                          body=fonts.path("body"), display=fonts.path("display"), title="NO SOURCE YET",
                                          sub="Download a YouTube take, or click here to use a file", k=k)
            elif self.cropping and self.crop_rect is not None and self.media.has_video:
                src = (self.media.width, self.media.height)
                img = art.crop_view(self._view_frame, box, src, self.crop_rect, page=t.bg, mono=fonts.path("mono"),
                                    mono_bold=fonts.path("mono_bold"), k=k,
                                    caption=self._crop_caption() or "FULL FRAME",
                                    hint="drag to move  ·  drag a corner to resize")
            else:
                frame = self._cropped(self._view_frame)
                if frame is None and not self.media.has_video:
                    frame = self._cover_img or self._open_image(self.active_cover_path())
                p = self.player
                playing = p.playing
                if playing and p.state == "playing":
                    tc = short_time(to_ms(p.position()))
                elif playing:
                    tc = "LOADING…"
                else:
                    which = getattr(self, "_scrub_which", "start")
                    tc = short_time(self.clip.start_ms if which == "start" else self.clip.end_ms)
                left = (self.selected.channel if self.selected and self.selected.channel else Path(self.media.path).stem)[:40]
                res = f"{self.media.height}p" if self.media.has_video and self.media.height else "AUDIO"
                img = art.monitor(frame, box, page=t.bg, mono=fonts.path("mono"), mono_bold=fonts.path("mono_bold"),
                                  k=k, top_left=f"{left} · {res}", top_right=(self._crop_caption() or "16:9") if self.media.has_video else "",
                                  timecode=tc, in_out=f"IN {short_time(self.clip.start_ms)} — OUT {short_time(self.clip.end_ms)}",
                                  playing=playing, show_play=not playing)
        except Exception:
            return
        self.viewer.show(img)

    # ------------------------------------------------------------------------------------- crop
    def _can_crop(self) -> bool:
        return bool(self.media and self.media.has_video and self.media.width and self.media.height)

    def _decode_for(self, info) -> Optional[tuple]:
        """Preview decode size; a cropped preview decodes larger so the cropped part stays sharp."""
        if not info or not info.has_video:
            return None
        box = DECODE_BOX if self.crop_rect is None else (DECODE_BOX[0] * 3 // 2, DECODE_BOX[1] * 3 // 2)
        return fit_size(info.width, info.height, *box)

    def _crop_caption(self) -> str:
        if not self.media or self.export_mode_var.get() != MODE_VIDEO:
            return ""
        return cropper.label(self.crop_rect, self.crop_aspect, self.media.width, self.media.height)

    def _cropped(self, frame):
        """The preview frame cut to the crop (what the export will show)."""
        if frame is None or self.crop_rect is None or not self.media or not self.media.width \
                or self.export_mode_var.get() != MODE_VIDEO:
            return frame
        s = frame.width / self.media.width
        x, y, w, h = self.crop_rect
        try:
            return frame.crop((int(x * s), int(y * s), int(round((x + w) * s)), int(round((y + h) * s))))
        except Exception:
            return frame

    def toggle_crop(self):
        if self.cropping:
            self._finish_crop()
            return
        if not self._can_crop():
            return
        if self.export_mode_var.get() != MODE_VIDEO:            # cropping only makes sense for the video
            self.export_mode_var.set(MODE_VIDEO)
        if self.player.playing:
            self.stop_clip_preview()
        W, H = self.media.width, self.media.height
        if self.crop_rect is None:
            r = cropper.ratio(self.crop_aspect, W, H)
            self.crop_rect = cropper.fit_aspect(None, r, W, H) if self.crop_aspect != "free" else cropper.full(W, H)
            self._crop_changed()
        self.cropping = True
        self._crop_ui()
        self.set_status("Crop: drag the box to move it, drag a corner to resize, or pick a shape. Click Done when finished.")
        self._schedule_monitor()
        self._render_monitor()

    def _finish_crop(self):
        self.cropping = False
        self._crop_drag = None
        if self.media and cropper.is_full(self.crop_rect, self.media.width, self.media.height):
            self.crop_rect = None
            self._crop_changed()
        self._crop_ui()
        cap = self._crop_caption()
        self.set_status(f"Cropped to {cap}. The export uses this crop." if cap else "No crop: the whole picture is used.")
        self._schedule_monitor()
        self._render_monitor()

    def _reset_crop(self):
        if not self.media:
            return
        self.crop_aspect = "orig"
        self.prefs.update(crop_aspect="orig")
        self.crop_seg.set("orig")
        self.crop_rect = cropper.full(self.media.width, self.media.height)
        self._crop_changed()
        self._render_monitor()

    def _set_crop_aspect(self, key: str):
        self.crop_aspect = key
        self.prefs.update(crop_aspect=key)
        if not self.media or not self.media.width:
            return
        W, H = self.media.width, self.media.height
        if key == "orig":
            self.crop_rect = cropper.full(W, H)
        elif key != "free":
            self.crop_rect = cropper.fit_aspect(self.crop_rect, cropper.ratio(key, W, H), W, H)
        self._crop_changed()
        self._crop_ui()
        self._render_monitor()

    def _crop_changed(self):
        """New crop: decode the preview at the size that suits it and refresh the still frame."""
        if not self.media:
            return
        size = self._decode_for(self.media)
        if size != self._decode_size:
            if self.player.playing:
                self.stop_clip_preview()
            self._decode_size = size
            self._scrub(getattr(self, "_scrub_which", "start"))

    def _crop_ui(self):
        try:
            if self.cropping:
                self.crop_seg.set(self.crop_aspect)
                self.crop_bar.grid(row=1, column=0, sticky="ew", pady=(int(12 * self.k), 0))
            else:
                self.crop_bar.grid_remove()
            cap = self._crop_caption()
            text = "Done" if self.cropping else (f"Crop · {cap.split(' · ')[0]}" if cap else "Crop")
            if getattr(self, "_acts_compact", False) and not self.cropping:
                text = cap.split(" · ")[0] if cap else ""
            self.crop_btn.set_text(text)
            self.crop_btn.set_kind("solid" if self.cropping else ("line" if cap else "ghost"))
        except (AttributeError, tk.TclError):
            pass

    def _crop_point(self, e):
        """Pointer position in source-video pixels."""
        box = self._viewer_size()
        if not box or not self.media or not self.media.width:
            return None
        ox, oy, s = cropper.contain(self.media.width, self.media.height, box)
        return (e.x - ox) / s, (e.y - oy) / s, s

    def _crop_press(self, e):
        if not self.cropping or self.crop_rect is None:
            return
        pt = self._crop_point(e)
        if pt is None:
            return
        px, py, s = pt
        corner = cropper.corner_at(self.crop_rect, px, py, 18 * self.k / s)
        if corner:
            self._crop_drag = ("resize", corner)
        elif cropper.inside(self.crop_rect, px, py):
            self._crop_drag = ("move", (px, py))
        else:
            self._crop_drag = None

    def _crop_motion(self, e):
        if not self.cropping or not self._crop_drag or self.crop_rect is None:
            return
        pt = self._crop_point(e)
        if pt is None:
            return
        px, py, _ = pt
        W, H = self.media.width, self.media.height
        kind, data = self._crop_drag
        if kind == "move":
            lx, ly = data
            self.crop_rect = cropper.move(self.crop_rect, px - lx, py - ly, W, H)
            self._crop_drag = ("move", (px, py))
        else:
            if self.crop_aspect == "orig":                 # resizing a full frame keeps its shape
                r = cropper.ratio("orig", W, H)
            else:
                r = cropper.ratio(self.crop_aspect, W, H)
            self.crop_rect = cropper.resize(self.crop_rect, data, px, py, r, W, H)
        if self._mon_job is None:                          # redraw at most every ~16 ms while dragging
            self._render_monitor()

    def _crop_release(self, e):
        if self._crop_drag:
            self._crop_drag = None
            self._crop_ui()
            self._render_monitor()

    def _crop_hover(self, e):
        cursor = "hand2" if self.media else ""
        if self.cropping and self.crop_rect is not None:
            pt = self._crop_point(e)
            cursor = ""
            if pt is not None:
                px, py, s = pt
                corner = cropper.corner_at(self.crop_rect, px, py, 18 * self.k / s)
                if corner:
                    cursor = "size_nw_se" if corner in ("nw", "se") else "size_ne_sw"
                    if sys.platform not in ("win32",):
                        cursor = "sizing"
                elif cropper.inside(self.crop_rect, px, py):
                    cursor = "fleur"
        try:
            if self.viewer.cget("cursor") != cursor:
                self.viewer.configure(cursor=cursor)
        except tk.TclError:
            pass

    def _scrub(self, which: str):
        """Show the frame under IN or OUT (debounced; only the newest position is decoded)."""
        self._scrub_which = which
        if not self.media or not self.media.has_video or not self._decode_size:
            self._render_monitor()
            return
        if self.player.playing:
            self.stop_clip_preview()
        t = self.clip.start_s if which == "start" else max(self.clip.start_s, self.clip.end_s - END_FRAME_BACK)
        self._scrub_target = t
        self._render_monitor()
        if self._scrub_job is None:
            self._scrub_job = self.root.after(30, self._scrub_kick)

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
                self._view_frame = Image.frombytes("RGB", size, data)
                self._render_monitor()
            except Exception:
                pass
        if self._scrub_target is not None:
            self._scrub_kick()

    def _show_frame(self, im):
        self._view_frame = im
        self._render_monitor()

    # ================================================================================ export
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
        self.stop_clip_preview()
        if plan.notice:
            self.set_status(plan.notice)
        info, start, end, track = self.media, self.clip.start_s, self.clip.end_s, self.track
        crop_vf = (cropper.ffmpeg_filter(self.crop_rect, info.width, info.height)
                   if plan.mode == MODE_VIDEO and info.has_video else "")
        if self.cropping:
            self._finish_crop()
        cover_cache = app_data_dir() / "cache" / f"cover_{track.track_id or 'track'}.jpg"
        self.cancel.clear()
        self._set_busy("export", True)
        self.export_btn.set_text("Exporting…")
        self.set_status("Exporting…")

        def work():
            cover = None
            if plan.mode == MODE_COVER:
                chosen = self.active_cover_path()
                cover = chosen if (chosen and Path(chosen).exists()) else fetch_cover(track.cover_url, cover_cache)
            return run_export(mode=plan.mode, info=info, cover=str(cover) if cover else None, start=start, end=end,
                              output=target, cancel=self.cancel, crop=crop_vf,
                              progress=lambda f: self.runner.post(self._progress, f"Exporting… {int(f * 100)}%", f))

        self.runner.run(work, lambda p: self._on_exported(p, caption), self._on_export_error)

    def _on_export_error(self, exc):
        self._set_busy("export", False)
        self.export_btn.set_text("Export MP4  →")
        msg = str(exc) if isinstance(exc, MediaError) else f"Unexpected error: {exc}"
        self.set_status("Export failed: " + msg.splitlines()[0], error=True)
        messagebox.showerror("Export failed", msg)

    def _on_exported(self, path: Path, caption: str):
        self._set_busy("export", False)
        path = Path(path)
        self._last_export = path
        self._exported_this_track = True
        note = ""
        try:
            self.library.add(caption, self.title_var.get(), self.artist_var.get(), self.year_var.get(), str(path))
            self._refresh_library()
            note = "Caption saved in the library."
        except (OSError, ValueError) as exc:
            note = f"The video was saved, but the caption library could not be updated: {exc}"
        copied = False
        if self.prefs.get("auto_copy") is not False:
            try:
                self._copy_text(caption)
                copied = True
            except tk.TclError:
                pass
        self.set_status(f"Export complete: {path.name}." + (" Caption copied." if copied else "") + f" {note}")
        self._remember_export(path)
        self._update_steps()
        self.update_caption()
        self._toast("EXPORTED", path.name + (" · caption on your clipboard" if copied else ""),
                    action=("Show in folder", lambda: self.reveal_file(path) or self.open_folder(path.parent)), ms=7000)
        self.export_btn.set_text("✓  Exported")
        try:
            self.root.after(3000, lambda: self.export_btn.set_text("Export MP4  →"))
        except tk.TclError:
            pass
        if self._wide:
            self.tabs.select("caption")
        self._show_stamp()
        self.play_export_chime()

    def _remember_export(self, path: Path):
        cover = self.active_cover_path()
        rec = [r for r in (self.prefs.get("recent_exports") or []) if r.get("path") != str(path)]
        rec.insert(0, {"name": path.name, "path": str(path), "time": time.time(),
                       "cover": str(cover) if cover else ""})
        ids = list(self.prefs.get("clipped_ids") or [])
        if self.track and self.track.track_id and self.track.track_id not in ids:
            ids.append(self.track.track_id)
        self.prefs.update(recent_exports=rec[:5], clipped_ids=ids)
        self._render_recent()
        if self.playlist:
            self._filter_playlist()

    def _render_recent(self):
        box = getattr(self, "recent_box", None)
        if box is None:
            return
        for c in box.winfo_children():
            try:
                c.destroy()
            except tk.TclError:
                pass
        rec = [r for r in (self.prefs.get("recent_exports") or [])][:4]
        if not rec:
            return
        t, k = self.theme, self.k
        Text(box, t, spaced("recent cuts"), color="dim", font=("mono", 7)).grid(row=0, column=0, padx=(0, int(10 * k)))
        for i, r in enumerate(rec):
            img = self._open_image(r.get("cover")) if r.get("cover") else None
            lbl = tk.Label(box, bd=0, bg=t.bg, cursor="hand2")
            ph = None
            if img is not None and art is not None:
                ph = self._photo(art.thumb_square(img, int(26 * k), int(3 * k)), f"recent{i}")
            if ph is not None:
                lbl.configure(image=ph)
            else:
                lbl.configure(text="■", fg=t.accent, font=F("body", 12))
            lbl.grid(row=0, column=1 + i, padx=(0, int(6 * k)))
            lbl.bind("<Button-1>", lambda e, p=r.get("path"): self._reveal_path(p))
            lbl.bind("<Enter>", lambda e, n=r.get("name"): self.status_var.set(n))

    def _reveal_path(self, p):
        if not p:
            return
        path = Path(p)
        if path.exists() and self.reveal_file(path):
            return
        self.open_folder(path.parent if path.parent.exists() else Path(self.out_var.get()).expanduser())

    def play_export_chime(self):
        if self.prefs.get("export_sound") is False:
            return
        if not sound.play_chime():
            try:
                self.root.bell()
            except tk.TclError:
                pass

    def open_output_folder(self):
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

    # ================================================================================ splash
    def _splash_art(self, t: Theme, height: int):
        """The record (square, ``height`` px) and the letter-spaced BLUMOTEL wordmark under it, as PIL images."""
        from PIL import ImageDraw, ImageFont
        rec = Image.open(resource_path("assets", "logo_record.png")).convert("RGBA")
        rec = rec.resize((height, height), Image.LANCZOS)
        f = ImageFont.truetype(fonts.path("display"), max(12, int(height * 0.16)))
        word = " ".join("BLUMOTEL")
        l, top, r, bot = f.getbbox(word)
        pad = int(height * 0.02)
        wm = Image.new("RGBA", (r - l + 2 * pad, bot - top + 2 * pad), (0, 0, 0, 0))
        ImageDraw.Draw(wm).text((pad - l, pad - top), word, font=f, fill=t.text)
        return rec, wm

    def _splash_spin(self):
        """Turn the splash record slowly (like the record column) until the splash ends."""
        if getattr(self, "overlay", None) is None or self._splash_rec is None:
            return
        self._splash_angle = (self._splash_angle + 4) % 360
        try:
            self._photos["splash"].paste(self._splash_rec.rotate(-self._splash_angle, resample=Image.BICUBIC))
            self.root.after(33, self._splash_spin)
        except (tk.TclError, AttributeError, ValueError):
            pass

    def _start_splash(self):
        if not self._splash_on:
            return
        if not self.animations_on():
            self._finish_splash()
            return
        self._home = None
        t = self.theme
        try:
            h = max(140, min(260, int(self.root.winfo_height() * 0.30)))
            self.overlay = tk.Frame(self.root, bg=t.bg)
            self.overlay.place(x=0, y=0, relwidth=1, relheight=1)
            self.overlay.lift()
            self._splash_rec, self._splash_angle = None, 0
            box = tk.Frame(self.overlay, bg=t.bg)
            rec_lbl = tk.Label(box, bg=t.bg, bd=0)
            word_lbl = tk.Label(box, bg=t.bg, bd=0)
            if Image and ImageTk:
                rec, wm = self._splash_art(t, h)
                self._splash_rec = rec
                self._photos["splash"] = ImageTk.PhotoImage(rec)
                self._photos["splash_word"] = ImageTk.PhotoImage(wm)
                rec_lbl.configure(image=self._photos["splash"])
                word_lbl.configure(image=self._photos["splash_word"])
            rec_lbl.pack()
            word_lbl.pack(pady=(int(h * 0.14), 0))
            box.place(relx=0.5, rely=0.5, anchor="center")
            if self._splash_rec is not None:
                self.root.after(33, self._splash_spin)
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
            if phase == splash_plan.PHASE_SWAP and getattr(self, "overlay", None) is not None:
                self.overlay.destroy()
                self.overlay = None
                self._home = (self.root.winfo_x(), self.root.winfo_y())
            self.root.attributes("-alpha", alpha)
            if self._home and phase in (splash_plan.PHASE_SWAP, splash_plan.PHASE_APP_IN):
                self.root.geometry(f"+{self._home[0]}+{self._home[1] + offset}")
        except tk.TclError:
            self._finish_splash()
            return
        self.root.after(delay, self._splash_step)

    def _finish_splash(self):
        try:
            if getattr(self, "overlay", None) is not None:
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


class _TimesView:
    """``app.times.set(start, length, end)`` fills the trim bar's three readouts."""

    def __init__(self, app):
        self.app = app
        self.values = ("—", "—", "—")

    def set(self, a: str, length: str, b: str) -> None:
        if (a, length, b) == self.values:
            return
        self.values = (a, length, b)
        app = self.app
        app.trim["start"]["value"].configure(text=a)
        app.len_val.configure(text=length)
        app.trim["end"]["value"].configure(text=b)


class _LinkState:
    """Tiny stand-in so older code/tests can read ``app.reset_btn.enabled``."""

    def __init__(self, enabled: bool):
        self.enabled = enabled
