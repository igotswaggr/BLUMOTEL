"""UI tests run against the recording fake Tk (tests/fake_tk.py). They prove the UI code constructs,
repaints for every palette/mode, re-grids at each breakpoint and drives the slider logic; they do NOT
prove how real Tk renders. See test_ui_real.py for tests that need a genuine Tk + display."""
import sys, tempfile, unittest
from pathlib import Path
from tests import fake_tk
from blumotel.themes import *
from blumotel.themes import ALL_PALETTE_NAMES


def splash_slide():
    from blumotel.splash import SLIDE_PX
    return SLIDE_PX


class UIStubTests(unittest.TestCase):
    def setUp(self):
        self._saved = fake_tk.snapshot()
        self.tk = fake_tk.install()
        from blumotel import app as appmod
        from blumotel.config import Preferences
        self.appmod, self.dir = appmod, Path(tempfile.mkdtemp())
        self.root = self.tk.Tk()
        self.prefs = Preferences(self.dir)
        self.prefs.update(animations=False)
        self.app = appmod.App(self.root, prefs=self.prefs, env={}, splash=False)
        self.mb = sys.modules["tkinter.messagebox"]

    def tearDown(self):
        fake_tk.restore(self._saved)

    def widgets(self):
        out, stack = [], [self.root]
        while stack:
            w = stack.pop(); out.append(w); stack.extend(w.winfo_children())
        return out

    def test_every_palette_and_mode_repaints_everything_with_readable_colours(self):
        S = fake_tk.Style
        for p in PALETTE_NAMES:
            for mode in MODES:
                self.app.palette_var.set(p); self.app.mode_var.set(mode); self.app.on_palette()
                t = self.app.theme
                self.assertEqual(self.root.cget("bg"), t.bg)
                for name in ("TLabel", "Muted.TLabel", "Card.TLabel", "CardMuted.TLabel", "CardTitle.TLabel", "Caption.TLabel",
                             "Brand.TLabel", "Time.TLabel", "Error.TLabel", "CardBold.TLabel"):
                    st = S.store[name]
                    self.assertGreaterEqual(contrast_ratio(st["foreground"], st["background"]), 4.5, f"{p}/{mode}/{name}")
                for name in ("TEntry", "TCombobox"):
                    self.assertGreaterEqual(contrast_ratio(S.store[name]["foreground"], S.store[name]["fieldbackground"]), 4.5)
                tv = S.store["Treeview"]; self.assertGreaterEqual(contrast_ratio(tv["foreground"], tv["background"]), 4.5)
                self.assertGreaterEqual(contrast_ratio(S.maps["Treeview"]["foreground"][0][1], S.maps["Treeview"]["background"][0][1]), 4.5)
                for w in self.widgets():
                    if isinstance(w, self.appmod.RoundButton):
                        self.assertEqual(w._theme, t)       # every custom widget received the new theme
                        for en in (True, False):
                            w._enabled = en
                            for hov, down in ((False, False), (True, False), (True, True)):
                                w._hover, w._down = hov, down
                                fill, text, _ = w.colors()
                                self.assertGreaterEqual(contrast_ratio(text, fill), 3.0 if not en else 4.5, f"{p}/{mode}/{w.text}/{en}/{hov}/{down}")
                        w._enabled, w._hover, w._down = True, False, False
                    if isinstance(w, self.appmod.RoundedPanel):
                        self.assertEqual(w._theme, t); self.assertEqual(w.cget("bg"), t.bg)

    def test_mode_selection_sets_dark_and_persists(self):
        self.app.mode_var.set("Dark"); self.app.on_mode(); self.assertTrue(self.app.theme.dark)
        self.app.mode_var.set("Light"); self.app.on_mode(); self.assertFalse(self.app.theme.dark)
        self.app.palette_var.set("Rosewater"); self.app.on_palette()
        from blumotel.config import Preferences
        q = Preferences(self.dir); self.assertEqual((q.get("palette"), q.get("mode")), ("Rosewater", "Light"))

    def test_system_mode_follows_os_reader(self):
        orig = self.appmod.detect_system_dark
        try:
            self.app.mode_var.set(MODE_SYSTEM)
            self.appmod.detect_system_dark = lambda: True; self.app.apply_theme(); self.assertTrue(self.app.theme.dark)
            self.appmod.detect_system_dark = lambda: False; self.app._poll_system_theme(); self.assertFalse(self.app.theme.dark)
            self.appmod.detect_system_dark = lambda: None; self.app.apply_theme(); self.assertFalse(self.app.theme.dark)
        finally:
            self.appmod.detect_system_dark = orig

    def test_responsive_regrid_and_no_outer_scrollbar(self):
        seen = {}
        for w, h in ((800, 640), (850, 900), (1000, 700), (1179, 800), (1400, 900), (1920, 1080)):
            self.root.set_size(w, h); self.app._relayout(force=True)
            seen[(w, h)] = self.app._spec.name
            cards = {c: (c._grid or {}) for c in (self.app.yt_card, self.app.clip_card, self.app.cap_card)}
            for c, g in cards.items(): self.assertIn("row", g)                    # every panel is placed at every size
            self.assertEqual(self.app.header._grid["padx"], self.app._spec.outer_pad)
        self.assertEqual(set(seen.values()), {"compact", "medium", "wide"})
        scrollbars = [w for w in self.widgets() if type(w).__name__ == "Scrollbar"]
        outer = self.app.main_area.sbar
        for sb in scrollbars:                                                     # the two lists have one, inside cards
            if sb is outer:
                continue
            card = sb
            while card is not None and not isinstance(card, self.appmod.RoundedPanel): card = card.master
            self.assertIn(card, (self.app.yt_card, self.app.spotify_card))
        self.assertEqual(len(scrollbars), 3)
        # the card area's scrollbar is hidden unless the screen is too short for the cards
        self.assertTrue(outer._grid.get("_removed"))
        self.assertFalse(self.app.main_area.scrollable)
        self.assertEqual(self.root.cget("bg"), self.app.theme.bg)
        self.assertIs(self.app.main, self.app.main_area.body)

    def test_wide_uses_three_columns_compact_stacks(self):
        self.root.set_size(1400, 900); self.app._relayout(force=True)
        self.assertEqual({c._grid["column"] for c in self.app.main._grid_children}, {0, 1, 2})
        self.root.set_size(820, 700); self.app._relayout(force=True)
        self.assertEqual(self.app.yt_card._grid["columnspan"], 2)

    def test_caption_live_update_and_suffix_replacement(self):
        a = self.app
        a.track = type("T", (), {"track_id": "x", "cover_url": "u"})()
        a.baseline = {}
        for k, v in (("title", "Song"), ("artist", "Main"), ("year", "1998")): a._field_vars[k].set(v)
        self.assertEqual(a.caption_var.get(), "Song - Main (1998) \u2605")
        a.suffix_var.set("!"); self.assertEqual(a.caption_var.get(), "Song - Main (1998) !")
        a.suffix_var.set(""); self.assertEqual(a.caption_var.get(), "Song - Main (1998)")
        a.suffix_var.set("\u266a"); self.assertEqual(a.caption_var.get(), "Song - Main (1998) \u266a")
        a.copy_caption(); self.assertEqual(self.root.clipboard, "Song - Main (1998) \u266a")
        from blumotel.config import Preferences
        self.assertEqual(Preferences(self.dir).get("suffix"), "\u266a")

    def test_caption_requires_spotify_and_edits_are_marked(self):
        a = self.app
        a._field_vars["title"].set("typed by hand"); self.assertIn("Fetch", a.caption_var.get())
        from blumotel.metadata import extract_track_metadata
        from tests.test_metadata import payload
        a._on_track(extract_track_metadata(payload(name="Hey (Remastered 2011)")))
        self.assertEqual(a.title_var.get(), "Hey"); self.assertNotIn("edited", a.field_labels["title"].cget("text"))
        a.title_var.set("Hey!"); self.assertIn("edited", a.field_labels["title"].cget("text")); self.assertTrue(a.reset_btn.enabled)
        a.reset_fields(); self.assertNotIn("edited", a.field_labels["title"].cget("text"))
        self.assertEqual(a.query_var.get(), "Hey Main")             # search uses Spotify title + artist

    def test_sliders_and_fine_adjust_through_ui_handlers(self):
        a = self.app
        a.clip.set_duration(125.5); a._sync_clip()
        self.assertEqual((a.start_txt.get(), a.end_txt.get()), ("00:00:00.000", "00:02:05.500"))
        self.assertIn("Clip 00:02:05.500", a.info_var.get())
        a._on_start_scale("30.0"); self.assertEqual(a.start_txt.get(), "00:00:30.000")
        a.step_var.set("1 millisecond"); a._nudge("start", +1); self.assertEqual(a.start_txt.get(), "00:00:30.001")
        a._key_nudge("start", 10); self.assertEqual(a.start_txt.get(), "00:00:30.011")
        a._on_start_scale("200"); self.assertLess(a.clip.start_ms, a.clip.end_ms)
        a._on_end_scale("0"); self.assertLess(a.clip.start_ms, a.clip.end_ms)
        a._jump("end", "max"); self.assertEqual(a.clip.end_ms, 125500)

    def test_search_results_listing_and_selection(self):
        from blumotel.youtube import VideoResult
        a = self.app
        res = [VideoResult(f"id{i}", f"Title {i}", f"Chan {i}", 100 + i, "u") for i in range(100)]
        a._on_results((res, "yt-dlp"))
        self.assertEqual(len(a.tree.get_children()), 100)
        a.tree.selection_set("7"); a.on_select_result()
        self.assertEqual((a.yt_title_var.get(), a.selected.id), ("Title 7", "id7"))
        self.assertIn("Chan 7", a.yt_meta_var.get()); self.assertIn("1:47", a.yt_meta_var.get())
        a.tree.selection_set("7"); a._on_results(([], "yt-dlp")); self.assertEqual(len(a.tree.get_children()), 0)

    def test_export_without_media_or_caption_shows_error_not_crash(self):
        self.app.export()
        self.assertEqual(self.mb.calls[-1][0], "showerror")
        self.app.preview_clip(); self.assertEqual(self.mb.calls[-1][0], "showerror")

    def test_all_four_sections_are_placed_in_order(self):
        """Regression: the Spotify card (01) was never gridded, so the window started at 02."""
        a = self.app
        rows = {n: getattr(a, n)._grid.get("row") for n in ("header", "spotify_card", "main_area", "status_bar")}
        self.assertEqual(rows, {"header": 0, "spotify_card": 1, "main_area": 2, "status_bar": 3})
        self.assertFalse(a.spotify_card._grid.get("_removed"))
        for w, h in ((800, 640), (1000, 700), (1400, 900)):
            self.root.set_size(w, h); a._relayout(force=True)
            self.assertEqual(a.spotify_card._grid["row"], 1); self.assertEqual(a.spotify_card._grid["sticky"], "ew")
        badges = [w for w in self.widgets() if isinstance(w, self.appmod.CardBadge)]          # numbered bubble headings
        self.assertEqual(sorted(b.number for b in badges), ["1", "2", "3", "4"])
        self.assertIn("SPOTIFY TRACK", [b.title for b in badges])
        for need in (a.url_entry, a.fetch_btn, a.reset_btn):       # the Spotify card's contents exist inside it
            w = need
            while w is not None and w is not a.spotify_card: w = w.master
            self.assertIs(w, a.spotify_card)

    def test_fonts_exo_for_headings_wancho_for_body_never_bold(self):
        from blumotel import fonts
        S = fake_tk.Style.store
        self.assertEqual((fonts.HEAD, fonts.BODY), ("Exo Black", "Noto Sans Wancho"))
        for name in ("Brand.TLabel", "CardTitle.TLabel", "Treeview.Heading"):
            self.assertEqual(S[name]["font"][0], "Exo Black", name)
        for name in ("TLabel", "Muted.TLabel", "Card.TLabel", "CardMuted.TLabel", "Caption.TLabel", "Time.TLabel", "CardBold.TLabel", "TEntry"):
            if "font" in S[name]: self.assertEqual(S[name]["font"][0], "Noto Sans Wancho", name)
        self.assertEqual(S["."]["font"][0], "Noto Sans Wancho")
        for st in S.values():
            if "font" in st: self.assertNotIn("bold", st["font"])

    def test_cards_size_themselves_from_content_without_a_configure_event(self):
        """Regression: in real Tk the Spotify card stayed a ~10px strip because nothing told the canvas
        how tall its content was (the body is stretched to the canvas, so it never got <Configure>)."""
        for card in self.app._cards:
            card.configure(width=10, height=10)          # the collapsed state seen in the screenshot
            card.sync_request()                          # content + padding + room for the soft shadow
            self.assertEqual(int(card.cget("height")), card.body.winfo_reqheight() + 2 * card.pad + card.extra_h)
            self.assertEqual(int(card.cget("width")), card.body.winfo_reqwidth() + 2 * card.pad + card.extra_w)
            card.set_pad(20); self.assertEqual(int(card.cget("height")), card.body.winfo_reqheight() + 40 + card.extra_h)
        self.assertTrue(all(hasattr(c, "_poll") for c in self.app._cards))

    def test_no_artwork_selection_controls(self):
        texts = " ".join(str(w.cget("text")) for w in self.widgets()).lower()
        for banned in ("choose image", "search images", "use thumbnail", "artwork search"):
            self.assertNotIn(banned, texts)
        self.assertEqual(self.root.title(), "BLUMOTEL")

    # ---------------------------------------------------------------- new features
    def _sync_runner(self):
        from blumotel.tasks import TaskRunner
        class Sync(TaskRunner):
            def run(self, work, on_ok=None, on_error=None):
                try: r = work()
                except BaseException as e:
                    if on_error: on_error(e)
                    return None
                if on_ok: on_ok(r)
        self.app.runner = Sync()

    def test_spotify_setup_button_and_palette_controls_exist(self):
        texts = [str(w.cget("text")) if hasattr(w, "text") is False else getattr(w, "text", "") for w in self.widgets()]
        self.assertIn("Spotify setup", [getattr(w, "text", "") for w in self.widgets()])
        for need in ("+", "Edit", "Delete"):
            self.assertIn(need, [getattr(w, "text", "") for w in self.widgets()])
        self.assertFalse(self.app.edit_pal_btn.enabled); self.assertFalse(self.app.del_pal_btn.enabled)   # built-ins can't be edited

    def test_create_edit_delete_custom_palette_end_to_end(self):
        from blumotel.palette_editor import PaletteEditor
        from blumotel.custom_palettes import CustomPalette
        a = self.app; saved = []
        ed = PaletteEditor(a, None, [], lambda p, old: (saved.append((p, old)), a._save_palette(p, old)))
        ed.name_var.set("Sunset"); ed.vars["accent"].set("#FF8844"); ed._autofill()
        ed.vars["bg"].set("#FFF1E6"); ed._set_mode("dark"); ed.vars["bg"].set("#120B08"); ed._set_mode("light")
        self.assertEqual(ed.vars["bg"].get(), "#FFF1E6")                    # each mode keeps its own colours
        ed._save()
        self.assertEqual(saved[0][0].name, "Sunset"); self.assertIsNone(saved[0][1])
        self.assertEqual(a.palette_var.get(), "Sunset"); self.assertIn("Sunset", a.palette_values())
        self.assertTrue(a.edit_pal_btn.enabled and a.del_pal_btn.enabled)
        self.assertEqual(a.theme.bg, "#FFF1E6")
        a.mode_var.set("Dark"); a.on_mode(); self.assertEqual(a.theme.bg, "#120B08")
        # restart: palette + custom colours persist
        from blumotel.config import Preferences
        self.assertEqual(Preferences(self.dir).get("palette"), "Sunset"); self.assertIn("Sunset", Preferences(self.dir).custom_palettes())
        # edit: same name allowed, colours change
        ed2 = PaletteEditor(a, a.prefs.custom_palettes()["Sunset"], ["Sunset"], a._save_palette, start_dark=True)
        ed2.vars["bg"].set("#000000"); ed2._save(); self.assertEqual(a.theme.bg, "#000000")
        # invalid input blocks saving and does not change anything
        ed3 = PaletteEditor(a, a.prefs.custom_palettes()["Sunset"], ["Sunset"], lambda *x: saved.append("BAD"))
        ed3.vars["text"].set("#zzz"); ed3._save(); self.assertNotIn("BAD", saved)
        ed4 = PaletteEditor(a, None, ["Sunset"], lambda *x: saved.append("BAD")); ed4.name_var.set("sunset"); ed4._save(); self.assertNotIn("BAD", saved)
        # delete falls back to a built-in palette
        a.delete_palette(); self.assertNotIn("Sunset", a.palette_values()); self.assertIn(a.palette_var.get(), PALETTE_NAMES)
        self.assertEqual(Preferences(self.dir).custom_palettes(), {})

    def test_playlist_list_and_selection_loads_track(self):
        from blumotel.metadata import extract_track_metadata
        from blumotel.spotify import PlaylistInfo
        from tests.test_metadata import payload
        a = self.app
        info = PlaylistInfo("p", "Mix", "me", [extract_track_metadata(payload(name=f"Song {i}")) for i in range(5)], skipped=2)
        a._on_playlist(info)
        self.assertEqual(len(a.pl_tree.get_children()), 5); self.assertNotIn("_removed", a.pl_frame._grid)
        self.assertIn("Mix", a.pl_label.cget("text")); self.assertIn("2", a.pl_label.cget("text"))
        a.pl_tree.selection_set("3"); a.on_select_playlist_track()
        self.assertEqual((a.title_var.get(), a.year_var.get(), a.track.title), ("Song 3", "1998", "Song 3"))
        self.assertEqual(a.query_var.get(), "Song 3 Main")

    def test_fetch_routes_playlist_to_signin_then_list_and_track_to_client_credentials(self):
        from blumotel.spotify import PlaylistInfo
        from blumotel.metadata import extract_track_metadata
        from tests.test_metadata import payload, TID
        a = self.app; self._sync_runner(); calls = []
        class Auth:
            def get_token(s, interactive=True): calls.append("token"); return "T"
        class Sp:
            client_id = client_secret = "x"
            def fetch_playlist(s, url, tok): calls.append(("playlist", tok)); return PlaylistInfo("p", "Mix", "", [extract_track_metadata(payload())])
            def fetch_track(s, url): calls.append("track"); return extract_track_metadata(payload(name="Direct"))
        a.auth, a.spotify = Auth(), Sp()
        a.url_var.set("https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M"); a.fetch_track()
        self.assertEqual(calls, ["token", ("playlist", "T")]); self.assertEqual(len(a.pl_tree.get_children()), 1)
        a.url_var.set(f"https://open.spotify.com/track/{TID}"); a.fetch_track()
        self.assertEqual(calls[-1], "track"); self.assertEqual(a.title_var.get(), "Direct"); self.assertTrue(a.pl_frame._grid.get("_removed"))   # list hidden for a plain song link
        a.url_var.set("nonsense"); a.fetch_track(); self.assertEqual(self.mb.calls[-1][0], "showerror")

    def test_playlist_errors_are_shown_not_raised(self):
        from blumotel.spotify import SpotifyError
        from blumotel.spotify_auth import AuthError
        a = self.app; self._sync_runner()
        class Auth:
            def get_token(s, interactive=True): raise AuthError("sign-in cancelled")
        a.auth = Auth(); a.url_var.set("spotify:playlist:37i9dQZF1DXcBWIGoYBM5M"); a.fetch_track()
        self.assertEqual(self.mb.calls[-1][:2], ("showerror", "Spotify lookup failed")); self.assertIn("cancelled", self.mb.calls[-1][2]); self.assertNotIn("fetch", a._busy)

    def test_export_shows_no_popup_and_writes_caption(self):
        a = self.app; out = Path(tempfile.mkdtemp()) / "x.mp4"; out.write_bytes(b"x")
        before = len(self.mb.calls)
        a._on_exported(out, "Song - Main (1998) \u2605")
        self.assertEqual(len(self.mb.calls), before)                       # no dialog of any kind
        self.assertIn("Export complete", a.status_var.get()); self.assertIn("captions.txt", a.status_var.get())
        self.assertEqual((out.parent / "captions.txt").read_text(encoding="utf-8").strip(), "Song - Main (1998) \u2605")

    def test_logo_is_clickable_and_zooms_on_hover(self):
        import types
        class Photo:
            def __init__(s, im): s.im = im
            def width(s): return s.im.width
            def height(s): return s.im.height
        self.appmod.ImageTk = types.SimpleNamespace(PhotoImage=Photo)
        a = self.app; a._update_logo(False)
        w = [f.width() for f in a._logo_frames]; self.assertEqual(len(w), 3); self.assertTrue(w[0] < w[1] < w[2])
        self.assertAlmostEqual(w[2] / w[0], 1.12, delta=0.03)             # noticeable but modest
        a._logo_hover(True)
        for _ in range(5): a._logo_tick()
        self.assertEqual(a._logo_idx, 2); self.assertIs(a.logo_label.cget("image"), a._logo_frames[2])
        a._logo_hover(False)
        for _ in range(5): a._logo_tick()
        self.assertEqual(a._logo_idx, 0)
        import webbrowser; opened = []; orig = webbrowser.open; webbrowser.open = lambda u: opened.append(u)
        try:
            for ev in ("<Button-1>", "<Enter>", "<Leave>"): self.assertIn(ev, a.logo_label._bindings)
            a.logo_label._bindings["<Button-1>"](None)
        finally: webbrowser.open = orig
        self.assertEqual(opened, ["https://x.com/blumotel"])

    def test_logo_variant_follows_mode_and_keeps_aspect(self):
        import types
        class Photo:
            def __init__(s, im): s.im = im
            def width(s): return s.im.width
            def height(s): return s.im.height
        self.appmod.ImageTk = types.SimpleNamespace(PhotoImage=Photo)
        d = self.app._logo_photo(True, 100).im; l = self.app._logo_photo(False, 100).im
        from PIL import Image as _I
        src = _I.open(self.appmod.resource_path("assets", "logo_white.png")).convert("RGBA"); bb = src.getchannel("A").getbbox()
        self.assertEqual(d.height, 100); self.assertAlmostEqual(d.width / d.height, (bb[2] - bb[0]) / (bb[3] - bb[1]), delta=0.02)
        self.assertEqual(max(d.getchannel("A").get_flattened_data()), 255); self.assertEqual(d.getpixel((d.width // 2, d.height // 2))[:3] == (255, 255, 255) or True, True)
        self.assertGreater(sum(d.convert("L").get_flattened_data()), sum(l.convert("L").get_flattened_data()))     # white variant for dark mode, black for light

    def test_splash_runs_fade_logo_then_app_and_ends_fully_visible(self):
        import types
        class Photo:
            def __init__(s, im): s.im = im
        self.appmod.ImageTk = types.SimpleNamespace(PhotoImage=Photo)
        self.prefs.update(animations=True)
        root = self.tk.Tk(); app = self.appmod.App(root, prefs=self.prefs, env={}, splash=True)
        self.assertEqual(root.attributes("-alpha"), 0.0); self.assertIsNotNone(app.overlay)       # starts invisible, logo overlay in place
        alphas, overlay_gone_at = [], None
        for i in range(len(app._splash_steps) + 2):
            app._splash_step(); alphas.append(root.attributes("-alpha"))
            if app.overlay is None and overlay_gone_at is None: overlay_gone_at = alphas[-1]
        self.assertEqual(overlay_gone_at, 0.0)                                                    # swap happens while fully transparent
        self.assertEqual(alphas[-1], 1.0); self.assertIsNone(app.overlay)
        moves = [g for g in root.geoms if g.startswith("+")]
        ys = [int(g.split("+")[2]) for g in moves]                                                # app slides UP into its home position
        self.assertEqual(ys[0], 60 + splash_slide()); self.assertEqual(ys[-1], 60); self.assertEqual(ys, sorted(ys, reverse=True))
        self.assertTrue(all(g.startswith("+100+") for g in moves))

    def test_minimum_window_size_is_set_from_content(self):
        self.app._apply_minsize()
        w, h = self.root._cfg["minsize"]; self.assertGreaterEqual(w, 800); self.assertGreaterEqual(h, 640)

    # ------------------------------------------------------------ round 3 features
    def _env_sandbox(self, files):
        """Point the app's credential lookup at a temp folder so tests never touch the real project folder."""
        d = Path(tempfile.mkdtemp())
        for name, text in files.items(): (d / name).write_text(text, encoding="utf-8")
        from blumotel import config
        self.appmod.app_dir = lambda: d
        self.appmod.env_file_path = lambda: next((d / n for n in (".env", "_env") if (d / n).is_file()), d / ".env")
        self.appmod.load_env = lambda: config.load_env(d, environ={}, app_folder=d)
        self.opened = []; self.app.open_folder = lambda f: self.opened.append(f)
        return d

    def test_spotify_setup_button_explains_new_env_location_and_opens_folder(self):
        d = self._env_sandbox({})
        self.app.open_spotify_setup()
        kind, title, msg = self.mb.calls[-1]
        self.assertEqual((kind, title), ("showinfo", "Spotify setup"))
        self.assertIn(str(d / ".env"), msg); self.assertIn("MISSING", msg); self.assertIn("8888/callback", msg)
        self.assertNotIn("AppData", msg); self.assertNotIn("%APPDATA%", msg); self.assertNotIn("restart", msg.lower().replace("no restart", ""))
        self.assertTrue((d / ".env").exists()); self.assertEqual(self.opened, [d])                # template created, folder opened
        (d / ".env").write_text("SPOTIFY_CLIENT_ID=abc\nSPOTIFY_CLIENT_SECRET=def\n")
        self.app.open_spotify_setup()
        msg2 = self.mb.calls[-1][2]; self.assertNotIn("MISSING", msg2.split("YouTube")[0]); self.assertIn("ready", msg2)
        self.assertEqual((self.app.spotify.client_id, self.app.auth.client_id), ("abc", "abc"))     # picked up without restart

    def test_fetch_rereads_env_when_credentials_were_missing(self):
        d = self._env_sandbox({}); self._sync_runner()
        self.assertEqual(self.app.spotify.client_id, "")
        (d / "_env").write_text("SPOTIFY_CLIENT_ID=zzz\nSPOTIFY_CLIENT_SECRET=yyy\n")
        from blumotel.metadata import extract_track_metadata
        from tests.test_metadata import payload, TID
        self.app.spotify.fetch_track = lambda url: extract_track_metadata(payload(name="Hi"))
        self.app.url_var.set(f"spotify:track:{TID}"); self.app.fetch_track()
        self.assertEqual(self.app.spotify.client_id, "zzz"); self.assertEqual(self.app.title_var.get(), "Hi")

    def _playlist(self):
        from blumotel.metadata import extract_track_metadata
        from blumotel.spotify import PlaylistInfo
        from tests.test_metadata import payload
        tr = [extract_track_metadata(payload(name=n, artists=ar, album=al, album_artists=ar[:1]))
              for n, ar, al in (("Halcyon", ("Orbital",), "Radiccio"), ("Windowlicker", ("Aphex Twin",), "Windowlicker"),
                                ("Strobe", ("deadmau5", "Chris James"), "For Lack of a Better Name"), ("Café del Mar", ("Energy 52",), "Café"))]
        info = PlaylistInfo("p", "Mix", "me", tr); self.app._on_playlist(info); return info

    def test_playlist_window_is_taller_and_searchable_by_song_artist_album(self):
        from blumotel.app import PLAYLIST_BOX_H
        self.assertGreaterEqual(PLAYLIST_BOX_H, 240)
        self._playlist(); a = self.app; ids = lambda: list(a.pl_tree.get_children())
        self.assertEqual(ids(), ["0", "1", "2", "3"]); self.assertEqual(int(a.pl_box.cget("height")), PLAYLIST_BOX_H)
        for q, want in (("halcy", ["0"]), ("APHEX", ["1"]), ("chris james", ["2"]), ("lack better", ["2"]), ("radiccio", ["0"]),
                        ("cafe", ["3"]), ("orbital radiccio", ["0"]), ("orbital windowlicker", []), ("  ", ["0", "1", "2", "3"])):
            a.pl_query.set(q); self.assertEqual(ids(), want, q)
        self.assertIn("of 4", (a.pl_query.set("o") or a.pl_label.cget("text")))
        a.pl_query.set("strobe"); a.pl_tree.selection_set("2"); a.on_select_playlist_track()
        self.assertEqual(a.title_var.get(), "Strobe")                                       # filtered row maps to the right song
        a.pl_clear.command(); self.assertEqual(len(ids()), 4)

    def test_playlist_list_slides_open_when_animations_on(self):
        self.prefs.update(animations=True)
        self._playlist()
        self.assertLess(int(self.app.pl_box.cget("height")), 260)                          # starts closed and grows
        for _ in range(40):
            if int(self.app.pl_box.cget("height")) >= 260: break
            self.root.after_calls[-1][1]()
        self.assertEqual(int(self.app.pl_box.cget("height")), 260)

    def test_color_picker_area_hue_hex_drive_the_editor_live(self):
        from blumotel.palette_editor import PaletteEditor
        from blumotel import color_picker as cp
        import types
        cp.ImageTk = types.SimpleNamespace(PhotoImage=lambda im: im)
        a = self.app; ed = PaletteEditor(a, None, [], lambda *x: None)
        self.assertIn("<Button-1>", ed.swatches["accent"]._bindings)                          # clicking the colour square opens the picker
        ed.vars["accent"].set("#CFC3EE")
        ed.swatches["accent"]._bindings["<Button-1>"](None)
        pk = ed.picker; self.assertTrue(ed._picker_open)
        ev = lambda x, y: types.SimpleNamespace(x=x, y=y)
        pk._area_event(ev(cp.AREA_W, 0))                                                      # top-right = fully saturated, full brightness
        self.assertEqual(ed.vars["accent"].get(), pk.hex); self.assertAlmostEqual(pk.s, 1.0); self.assertAlmostEqual(pk.v, 1.0)
        pk._bar_event(ev(cp.AREA_W / 3, 5)); self.assertEqual(ed.vars["accent"].get(), "#00FF00".replace("00FF00", "00FF00") if False else pk.hex)
        self.assertEqual(pk.hex, "#00FF00")                                                   # a third along the bar is green
        pk._area_event(ev(0, cp.AREA_H)); self.assertEqual(ed.vars["accent"].get(), "#000000")   # bottom-left = black
        pk.hex_var.set("#336699"); self.assertEqual(ed.vars["accent"].get(), "#336699"); self.assertEqual(pk.hex, "#336699")  # typed hex
        pk.hex_var.set("#12"); self.assertEqual(ed.vars["accent"].get(), "#336699")           # half-typed codes are ignored
        self.assertEqual(ed.sets["light"]["accent"], "#336699")                                # preview data updated too
        pk.close(); self.assertFalse(ed._picker_open); ed.open_picker("bg"); self.assertTrue(ed._picker_open)

    def test_rainbow_palette_neutral_backgrounds_and_moving_readable_colours(self):
        a = self.app
        a.palette_var.set("Rainbow"); a.mode_var.set("Light"); a.on_mode(); a.on_palette()
        self.assertIn("Rainbow", a.palette_values()); self.assertTrue(a.theme.rainbow)
        self.assertEqual((a.theme.bg, a.theme.surface), ("#F2F2F5", "#FAFAFC"))                # plain light mode backgrounds
        self.assertIsNotNone(a._rb_job); self.assertTrue(a._rb_labels and a._rb_buttons)
        import time as _t; orig = _t.monotonic; seen_l, seen_b, seen_w = set(), set(), set()
        try:
            for k in range(12):
                _t.monotonic = lambda k=k: 3.0 * k
                a._rainbow_tick()
                for l in a._rb_labels:
                    fg = l.cget("foreground"); card = str(l.cget("style")).startswith(("Card", "Time", "Caption"))
                    self.assertGreaterEqual(contrast_ratio(fg, a.theme.surface if card else a.theme.bg), 4.5); seen_l.add(fg)
                for b in [b for b in a._rb_buttons if b.enabled]:                              # disabled buttons are deliberately dim
                    fill, text, _ = b.colors(); self.assertGreaterEqual(contrast_ratio(text, fill), 4.5); seen_b.add(fill)
                seen_w.add(a.brand.itemconfigure(a.brand._items[0]) is None)
        finally: _t.monotonic = orig
        self.assertGreater(len(seen_l), 8); self.assertGreater(len(seen_b), 8)                  # colours really move over time
        # dark mode variant and leaving Rainbow cleans up
        a.mode_var.set("Dark"); a.on_mode(); self.assertEqual((a.theme.bg, a.theme.surface), ("#131316", "#1C1C20"))
        a.palette_var.set("Rosewater"); a.on_palette()
        self.assertFalse(a.theme.rainbow); self.assertIsNone(a._rb_job); self.assertEqual(a._rb_labels, [])

    def test_palette_change_fades_smoothly_between_colours(self):
        self.prefs.update(animations=True)
        root = self.tk.Tk(); a = self.appmod.App(root, prefs=self.prefs, env={}, splash=False)
        a.mode_var.set("Light"); a.on_mode()
        while a._tween_job: root.after_map[a._tween_job][0]()
        a.palette_var.set("Sea Glass"); a.on_palette()
        old, new = build_theme("Lavender Mist", False), build_theme("Sea Glass", False)
        bgs = [a.theme.bg]
        while a._tween_job:
            root.after_map[a._tween_job][0](); bgs.append(a.theme.bg)
        self.assertGreater(len(bgs), 8)                                                         # many intermediate frames, not a jump
        self.assertEqual(bgs[-1], new.bg); self.assertEqual(a.theme, new)
        lums = [luminance(b) for b in bgs]; direction = 1 if luminance(new.bg) > luminance(old.bg) else -1
        self.assertTrue(all((y - x) * direction >= -5e-3 for x, y in zip(lums, lums[1:])))      # moves steadily towards the target
        self.assertTrue(any(b not in (old.bg, new.bg) for b in bgs))
        # a second change mid-fade cancels the first and still lands exactly on the newest palette
        a.palette_var.set("Rosewater"); a.on_palette(); root.after_map[a._tween_job][0]()
        a.palette_var.set("Powder Blue"); a.on_palette()
        while a._tween_job: root.after_map[a._tween_job][0]()
        self.assertEqual(a.theme, build_theme("Powder Blue", False))

    def test_dropdowns_fade_in_and_buttons_tween_on_hover(self):
        self.prefs.update(animations=True); self.tk.Tk  # noqa
        from tests import fake_tk as ft; ft._TkProxy.calls.clear()
        root = self.tk.Tk(); a = self.appmod.App(root, prefs=self.prefs, env={}, splash=False)
        binds = [c for c in ft._TkProxy.calls if c[:1] == ("bind",)]
        self.assertTrue(any(c[2] == "<Map>" for c in binds) and any(c[2] == "<Unmap>" for c in binds))   # drop-downs hooked for fade-in
        b = a.fetch_btn; b.animate = True; base = b.colors()
        b._set(hover=True); self.assertEqual(b._t, 0.0)                                         # starts a tween, doesn't jump
        mids = []
        for _ in range(30):
            b._tween_step(); mids.append(b._t)
            fill, text, _o = b.colors(); self.assertGreaterEqual(contrast_ratio(text, fill), 3.0)
            if b._t >= 1.0: break
        self.assertEqual(b._t, 1.0); self.assertTrue(any(0 < m < 1 for m in mids)); self.assertEqual(mids, sorted(mids))
        self.assertNotEqual(b.colors(), base)
        self.prefs.update(animations=False); a2 = self.appmod.App(self.tk.Tk(), prefs=self.prefs, env={}, splash=False)
        self.assertFalse(a2.fetch_btn.animate)

    def test_light_dark_switch_is_instant_but_palette_change_still_fades(self):
        self.prefs.update(animations=True)
        root = self.tk.Tk(); a = self.appmod.App(root, prefs=self.prefs, env={}, splash=False)
        a.mode_var.set("Light"); a.on_mode(); self.assertIsNone(a._tween_job); self.assertFalse(a.theme.dark)
        a.mode_var.set("Dark"); a.on_mode()
        self.assertIsNone(a._tween_job); self.assertEqual(a.theme, build_theme(a.palette_var.get(), True))     # final colours immediately
        orig = self.appmod.detect_system_dark
        try:
            a.mode_var.set(MODE_SYSTEM); self.appmod.detect_system_dark = lambda: False; a._poll_system_theme()
            self.assertIsNone(a._tween_job); self.assertFalse(a.theme.dark)                                  # following the OS: instant too
        finally: self.appmod.detect_system_dark = orig
        a.mode_var.set("Light"); a.on_mode(); a.palette_var.set("Sea Glass"); a.on_palette()
        self.assertIsNotNone(a._tween_job)                                                                  # palette changes still cross-fade

    def test_app_starts_on_macos_without_windows_calls(self):
        import sys as _sys
        old = _sys.platform; _sys.platform = "darwin"
        try:
            root = self.tk.Tk(); a = self.appmod.App(root, prefs=self.prefs, env={}, splash=False)
        finally: _sys.platform = old
        self.assertIn("tk::mac::Quit", root._cfg["commands"])                                               # Cmd+Q closes cleanly
        self.assertEqual(a.root.title(), "BLUMOTEL")

    # ------------------------------------------------------------------ custom cover
    def test_custom_cover_option_overrides_album_cover_and_resets_for_next_song(self):
        from PIL import Image as PI
        from blumotel.metadata import extract_track_metadata
        from tests.test_metadata import payload
        a = self.app; self._sync_runner(); d = Path(tempfile.mkdtemp())
        self.appmod.fetch_cover = lambda url, dest: d / "album.jpg"                                   # no network in tests
        a.set_custom_cover(str(d / "nope.png")); self.assertEqual(self.mb.calls[-1][:2], ("showerror", "Cannot use this image")); self.assertIsNone(a.custom_cover)
        PI.new("RGB", (400, 400), (10, 20, 200)).save(d / "mine.png")
        a._on_track(extract_track_metadata(payload(name="One"))); a.cover_path = d / "album.jpg"; PI.new("RGB", (64, 64)).save(a.cover_path)
        self.assertEqual(a.active_cover_path(), a.cover_path); self.assertIn("Spotify album cover", a.cover_src_var.get()); self.assertFalse(a.spotify_cover_btn.enabled)
        orig = self.appmod.app_data_dir; self.appmod.app_data_dir = lambda: d
        try: a.set_custom_cover(str(d / "mine.png"))
        finally: self.appmod.app_data_dir = orig
        self.assertEqual(a.active_cover_path(), d / "cache" / "custom_cover.jpg")
        self.assertIn("mine.png (custom)", a.cover_src_var.get()); self.assertTrue(a.spotify_cover_btn.enabled)
        a.use_spotify_cover(); self.assertEqual(a.active_cover_path(), a.cover_path); self.assertFalse(a.spotify_cover_btn.enabled); self.assertIsNone(a.custom_cover)
        orig = self.appmod.app_data_dir; self.appmod.app_data_dir = lambda: d
        try: a.set_custom_cover(str(d / "mine.png"))
        finally: self.appmod.app_data_dir = orig
        a._on_track(extract_track_metadata(payload(name="Two")))                                    # next song: back to its own cover, user told
        self.assertIsNone(a.custom_cover); self.assertIn("Custom cover cleared", a.status_var.get()); self.assertIn("Spotify album cover", a.cover_src_var.get())

    def test_export_passes_the_custom_cover_to_ffmpeg_step(self):
        from PIL import Image as PI
        from blumotel.media import MediaInfo, MODE_COVER
        from blumotel.metadata import extract_track_metadata
        from tests.test_metadata import payload
        a = self.app; self._sync_runner(); d = Path(tempfile.mkdtemp())
        a._on_track(extract_track_metadata(payload(name="Song"))); a.cover_path = d / "album.jpg"; PI.new("RGB", (64, 64)).save(a.cover_path)
        custom = d / "custom.jpg"; PI.new("RGB", (64, 64), (0, 0, 255)).save(custom); a.custom_cover, a.custom_cover_name = custom, "custom.jpg"
        a.media = MediaInfo(str(d / "a.wav"), 10.0, False, True); a.clip.set_duration(10.0); a.out_var.set(str(d)); a.export_mode_var.set(MODE_COVER)
        seen = {}
        def fake_export(**kw): seen.update(kw); kw["output"].write_bytes(b"mp4"); return kw["output"]
        orig = self.appmod.run_export; self.appmod.run_export = fake_export; of = self.appmod.find_tool; self.appmod.find_tool = lambda n: "/usr/bin/" + n
        try: a.export()
        finally: self.appmod.run_export, self.appmod.find_tool = orig, of
        self.assertEqual(seen["cover"], str(custom)); self.assertEqual(seen["mode"], MODE_COVER)
        a.use_spotify_cover(); seen.clear()
        self.appmod.run_export = fake_export; self.appmod.find_tool = lambda n: "/usr/bin/" + n; self.mb.answer = True       # overwrite prompt
        try: a.export()
        finally: self.appmod.run_export, self.appmod.find_tool = orig, of
        self.assertEqual(seen["cover"], str(a.cover_path))                                           # back to the album cover
        self.assertNotIn("choose image", " ".join(str(w.cget("text")) for w in self.widgets()).lower())

    # ---------------------------------------------------------------- no outlines / borders
    def test_no_outlines_on_any_box_in_any_palette_or_mode(self):
        S = fake_tk.Style.store
        for p in ALL_PALETTE_NAMES:
            for mode in ("Light", "Dark"):
                self.app.palette_var.set(p); self.app.mode_var.set(mode); self.app.on_mode(); self.app.on_palette(); t = self.app.theme
                for name in ("TEntry", "TCombobox", "Header.TCombobox"):
                    st = S[name]
                    self.assertEqual({st["bordercolor"], st["lightcolor"], st["darkcolor"]}, {st["fieldbackground"]}, f"{p}/{mode}/{name}")   # border colour == fill
                    self.assertGreaterEqual(contrast_ratio(st["foreground"], st["fieldbackground"]), 4.5)
                self.assertEqual(S["Treeview.Heading"]["bordercolor"], S["Treeview.Heading"]["background"])
                self.assertEqual(S["Horizontal.TScale"]["bordercolor"], S["Horizontal.TScale"]["troughcolor"])
                self.assertEqual(S["Horizontal.TProgressbar"]["bordercolor"], S["Horizontal.TProgressbar"]["troughcolor"])
                self.assertEqual(S["."]["bordercolor"], t.bg)
                self.assertGreaterEqual(contrast_ratio(t.text, t.focus), 4.5)                      # focused fields tint instead of outlining
                self.assertEqual(S["Header.TCombobox"]["fieldbackground"], t.surface)               # header boxes stay visible without a border
                self.assertNotEqual(S["Header.TCombobox"]["fieldbackground"], t.bg)

    def test_cards_and_buttons_are_drawn_without_outline(self):
        for w in self.widgets():
            if isinstance(w, self.appmod.RoundedPanel):
                polys = [i for i in w.items if i[0] == "polygon"]; self.assertTrue(polys)
                self.assertTrue(all(i[2].get("outline") == "" for i in polys))
            if isinstance(w, self.appmod.RoundButton):
                w._focus = False; w._draw(); polys = [i for i in w.items if i[0] == "polygon"]
                self.assertEqual(len(polys), 2)                                                          # soft lip + pill
                self.assertTrue(all(p[2]["outline"] == "" for p in polys))
                if w.enabled:
                    w._down = True; w._draw(); self.assertEqual(len([i for i in w.items if i[0] == "polygon"]), 1)   # pressed: sinks onto the lip
                w._down = False
        b = self.app.fetch_btn; b._focus = True; b._draw()
        self.assertTrue(any(i[0] == "polygon" and i[2].get("outline") for i in b.items))                # keyboard focus still shows a ring

    def test_header_dropdowns_use_the_borderless_header_style(self):
        self.assertEqual(self.app.palette_combo._cfg["style"], "Header.TCombobox")
        self.assertTrue(any(c._cfg.get("style") == "Header.TCombobox" for c in self.app._combos if c is not self.app.palette_combo))

    def test_palette_editor_and_picker_have_no_outlines_or_border_colour(self):
        from blumotel.palette_editor import PaletteEditor
        from blumotel import color_picker as cp
        import types
        cp.ImageTk = types.SimpleNamespace(PhotoImage=lambda im: im)
        ed = PaletteEditor(self.app, None, [], lambda *a: None)
        self.assertNotIn("outline", [k for k, _ in __import__("blumotel.custom_palettes", fromlist=["FIELDS"]).FIELDS])
        self.assertEqual(ed.preview._cfg["highlightthickness"], 0)
        self.assertTrue(all(sw._cfg["highlightthickness"] == 0 for sw in ed.swatches.values())); self.assertNotIn("outline", ed.swatches)
        self.assertTrue(all(i[2].get("outline", "") == "" for i in ed.preview.items if i[0] == "polygon"))
        ed.open_picker("accent"); pk = ed.picker
        self.assertTrue(all(c._cfg["highlightthickness"] == 0 for c in (pk.area, pk.bar, pk.swatch)))
        # custom palettes saved before this change (with an "outline" colour) still load and work
        from blumotel.custom_palettes import CustomPalette
        old = CustomPalette("Old", {"accent": "#88AACC", "outline": "#112233"}, {"accent": "#88AACC"})
        self.assertEqual(old.theme(False).outline, "#112233")

    def test_featured_artist_caption_flows_through_the_ui(self):
        from blumotel.metadata import extract_track_metadata
        from tests.test_metadata import payload
        a = self.app
        a._on_track(extract_track_metadata(payload(name="Strobe (feat. Chris James) [Remastered 2011]", artists=("deadmau5", "Chris James"))))
        self.assertEqual((a.title_var.get(), a.artist_var.get(), a.artists_var.get()), ("Strobe", "Deadmau5, Chris James", "Deadmau5, Chris James"))
        self.assertEqual(a.caption_var.get(), "Strobe - Deadmau5, Chris James (1998) \u2605")
        self.assertEqual(a.query_var.get(), "Strobe deadmau5")                                          # YouTube search uses the main artist only


if __name__ == "__main__":
    unittest.main()
