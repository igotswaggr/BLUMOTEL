"""Tests for: playlists + sign-in, custom palettes, env lookup, branding, installer, icon/logos, splash, layout."""
import json, re, socket, tempfile, threading, unittest, urllib.request
from pathlib import Path
from PIL import Image
from blumotel import custom_palettes as cpal, layout, splash, spotify_auth
from blumotel.config import Preferences, load_env
from blumotel.metadata import parse_spotify_link
from blumotel.spotify import SpotifyClient, SpotifyError, playlist_entry_track
from blumotel.themes import *
from blumotel.themes import MODE_SYSTEM, detect_system_dark, resolve_dark, ALL_PALETTE_NAMES, INK, blend_themes, rainbow_fill, rainbow_text_color
from tests.test_metadata import payload, TID
from tests.test_services import FakeHttp, Resp

ROOT = Path(__file__).resolve().parent.parent
PID = "37i9dQZF1DXcBWIGoYBM5M"


class LinkTests(unittest.TestCase):
    def test_track_and_playlist_links(self):
        self.assertEqual(parse_spotify_link(f"https://open.spotify.com/track/{TID}?si=x"), ("track", TID))
        self.assertEqual(parse_spotify_link(f"https://open.spotify.com/playlist/{PID}?si=abc"), ("playlist", PID))
        self.assertEqual(parse_spotify_link(f"spotify:playlist:{PID}"), ("playlist", PID))
        for bad in ("", "https://example.com", f"https://open.spotify.com/album/{TID}"):
            with self.assertRaises(ValueError): parse_spotify_link(bad)


def entry(name, **kw):
    p = payload(name=name); p["type"] = "track"; p.update(kw)
    return p


class PlaylistTests(unittest.TestCase):
    def client(self, pages):
        calls = []
        class H:
            def request(s, method, url, **kw):
                calls.append((url, kw.get("params")))
                if url.endswith(f"/playlists/{PID}"): return Resp(200, {"id": PID, "name": "My Mix", "owner": {"display_name": "me"}})
                return pages.pop(0)
        c = SpotifyClient("id", "secret", http=H()); c.calls = calls
        return c

    def test_pages_new_items_endpoint_and_skips(self):
        p1 = Resp(200, {"items": [{"item": entry("One")}, {"item": entry("Local", is_local=True)}, {"item": None}],
                        "next": f"https://api.spotify.com/v1/playlists/{PID}/items?offset=100"})
        p2 = Resp(200, {"items": [{"track": entry("Two (Remastered 2011)")}, {"item": {"type": "episode", "id": "e"}}], "next": None})
        c = self.client([p1, p2]); info = c.fetch_playlist(f"https://open.spotify.com/playlist/{PID}", "USERTOKEN")
        self.assertEqual([t.title for t in info.tracks], ["One", "Two"])           # cleaner applies, both field names work
        self.assertEqual((info.name, info.skipped), ("My Mix", 3))
        self.assertTrue(any("/playlists/" + PID + "/items" in u for u, _ in c.calls))
        self.assertFalse(any(u.endswith("/tracks") for u, _ in c.calls))

    def test_errors(self):
        for code in (401, 403, 404, 429, 500):
            class H:
                def request(s, m, url, **kw): return Resp(code, headers={"Retry-After": "2"})
            with self.assertRaises(SpotifyError, msg=str(code)):
                SpotifyClient("i", "s", http=H()).fetch_playlist(f"spotify:playlist:{PID}", "T")
        with self.assertRaises(SpotifyError):
            self.client([]).fetch_playlist(f"spotify:track:{TID}", "T")

    def test_403_explains_ownership_rule(self):
        class H:
            def request(s, m, url, **kw): return Resp(403)
        with self.assertRaises(SpotifyError) as cm: SpotifyClient("i", "s", http=H()).fetch_playlist(f"spotify:playlist:{PID}", "T")
        self.assertIn("own or collaborate", str(cm.exception))

    def test_entry_helper(self):
        self.assertIsNone(playlist_entry_track({"item": None}))
        self.assertIsNone(playlist_entry_track({"track": {"id": None}}))
        self.assertEqual(playlist_entry_track({"item": {"id": "x", "type": "track"}})["id"], "x")


class AuthTests(unittest.TestCase):
    def test_pkce_rfc7636_vector(self):
        self.assertEqual(spotify_auth.challenge_for("dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"), "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM")
        v = spotify_auth.make_verifier(); self.assertTrue(43 <= len(v) <= 128)

    def test_authorize_url(self):
        u = spotify_auth.build_authorize_url("CID", "CH", "ST")
        for part in ("client_id=CID", "code_challenge_method=S256", "code_challenge=CH", "state=ST", "playlist-read-private", "127.0.0.1%3A8888%2Fcallback"):
            self.assertIn(part, u)

    def test_refresh_flow_and_storage(self):
        d = Path(tempfile.mkdtemp()); f = d / "login.json"; f.write_text(json.dumps({"refresh_token": "RT"}))
        posts = []
        class H:
            def post(s, url, data=None, timeout=0):
                posts.append(data); return Resp(200, {"access_token": "AT", "expires_in": 3600, "refresh_token": "RT2"})
        a = spotify_auth.SpotifyUserAuth("CID", f, http=H())
        self.assertTrue(a.has_saved_login()); self.assertEqual(a.get_token(), "AT"); self.assertEqual(a.get_token(), "AT")
        self.assertEqual(len(posts), 1); self.assertEqual(posts[0]["grant_type"], "refresh_token")
        self.assertEqual(json.loads(f.read_text())["refresh_token"], "RT2")
        a.sign_out(); self.assertFalse(f.exists())

    def test_missing_client_id_and_non_interactive(self):
        with self.assertRaises(spotify_auth.AuthError): spotify_auth.SpotifyUserAuth("", Path(tempfile.mkdtemp()) / "x.json").get_token()
        with self.assertRaises(spotify_auth.AuthError):
            spotify_auth.SpotifyUserAuth("CID", Path(tempfile.mkdtemp()) / "x.json").get_token(interactive=False)

    def test_redirect_error_is_explained(self):
        class H:
            def post(s, url, data=None, timeout=0): return Resp(400, {"error": "invalid_grant", "error_description": "Invalid redirect URI"})
        a = spotify_auth.SpotifyUserAuth("CID", Path(tempfile.mkdtemp()) / "x.json", http=H())
        with self.assertRaises(spotify_auth.AuthError) as cm: a._store(a._post({}))
        self.assertIn("8888/callback", str(cm.exception))

    def test_full_interactive_login_with_real_loopback_server(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]
        # use a free port for the test, point the module at it
        old = spotify_auth.REDIRECT_URI; spotify_auth.REDIRECT_URI = f"http://127.0.0.1:{port}/callback"
        captured = {}
        class H:
            def post(s, url, data=None, timeout=0):
                captured.update(data); return Resp(200, {"access_token": "AT", "expires_in": 3600, "refresh_token": "R"})
        def fake_browser(url):
            q = dict(re.findall(r"[?&]([a-z_]+)=([^&]*)", url))
            def hit():
                urllib.request.urlopen(f"http://127.0.0.1:{port}/callback?code=THECODE&state={q['state']}", timeout=5).read()
            threading.Thread(target=hit, daemon=True).start()
        try:
            a = spotify_auth.SpotifyUserAuth("CID", Path(tempfile.mkdtemp()) / "x.json", http=H(), open_browser=fake_browser, callback_port=port)
            self.assertEqual(a.get_token(), "AT")
        finally:
            spotify_auth.REDIRECT_URI = old
        self.assertEqual((captured["code"], captured["grant_type"]), ("THECODE", "authorization_code")); self.assertIn("code_verifier", captured)


class PaletteTests(unittest.TestCase):
    def test_hex_normalising(self):
        self.assertEqual(cpal.normalize_hex("abc"), "#AABBCC"); self.assertEqual(cpal.normalize_hex(" #a1b2c3 "), "#A1B2C3")
        for bad in ("", "#12", "#GGGGGG", "12345", None): self.assertIsNone(cpal.normalize_hex(bad))

    def test_create_theme_roundtrip_and_both_modes(self):
        cp = cpal.CustomPalette.from_accent("Mine", "#88AACC"); cp.light["bg"] = "#FFEEDD"; cp.dark["text"] = "#EEEEEE"
        self.assertEqual(cp.theme(False).bg, "#FFEEDD"); self.assertEqual(cp.theme(True).text, "#EEEEEE")
        self.assertEqual(build_theme("Mine", False, {"Mine": cp}).bg, "#FFEEDD")
        self.assertEqual(build_theme("Nope", False, {"Mine": cp}).name, DEFAULT_PALETTE)       # unknown -> default
        j = cpal.sanitize_custom([cp.to_json()]); self.assertEqual(j[0].light["bg"], "#FFEEDD")

    def test_name_rules(self):
        self.assertEqual(cpal.validate_name("Fresh", ["Other"]), "")
        for bad in ("", "  ", "rosewater", "Other", "x" * 40): self.assertNotEqual(cpal.validate_name(bad, ["Other"]), "", bad)
        self.assertEqual(cpal.validate_name("Other", ["Other"], editing="Other"), "")         # editing keeps its own name

    def test_contrast_warning(self):
        cp = cpal.CustomPalette.from_accent("Bad", "#88AACC"); cp.light["text"] = "#FFFFFF"; cp.light["bg"] = "#FFFFFF"
        self.assertTrue(cpal.contrast_warnings(cp.theme(False)))
        self.assertEqual(cpal.contrast_warnings(build_theme("Rosewater", False)), [])

    def test_persistence_edit_delete(self):
        d = Path(tempfile.mkdtemp()); p = Preferences(d)
        cp = cpal.CustomPalette.from_accent("Mine", "#88AACC")
        p.update(custom_palettes=[cp.to_json()], palette="Mine")
        q = Preferences(d); self.assertEqual(q.get("palette"), "Mine"); self.assertIn("Mine", q.custom_palettes())
        cp2 = cpal.CustomPalette.from_accent("Mine", "#CC8844"); q.update(custom_palettes=[cp2.to_json()])
        self.assertEqual(Preferences(d).custom_palettes()["Mine"].light["accent"], cp2.light["accent"])
        q.update(custom_palettes=[], palette="Rosewater"); self.assertEqual(Preferences(d).custom_palettes(), {})
        (d / "preferences.json").write_text(json.dumps({"palette": "Ghost", "custom_palettes": [{"name": "Rosewater"}, 5, {"name": "X"}]}))
        r = Preferences(d); self.assertEqual(r.get("palette"), DEFAULT_PALETTE); self.assertEqual(r.custom_palettes(), {})


class EnvTests(unittest.TestCase):
    def test_env_in_app_folder_wins_and_underscore_name_accepted(self):
        app, data = Path(tempfile.mkdtemp()), Path(tempfile.mkdtemp())
        (app / "_env").write_text("SPOTIFY_CLIENT_ID=fromapp\nYOUTUBE_API_KEY=yt\n"); (data / ".env").write_text("SPOTIFY_CLIENT_ID=fromdata\nSPOTIFY_CLIENT_SECRET=sec\n")
        env = load_env(data, environ={}, app_folder=app)
        self.assertEqual(env, {"SPOTIFY_CLIENT_ID": "fromapp", "YOUTUBE_API_KEY": "yt", "SPOTIFY_CLIENT_SECRET": "sec"})
        (app / ".env").write_text("SPOTIFY_CLIENT_ID=dot\n"); self.assertEqual(load_env(data, environ={}, app_folder=app)["SPOTIFY_CLIENT_ID"], "dot")


class SplashAndLayoutTests(unittest.TestCase):
    def test_splash_sequence(self):
        steps = splash.plan()
        phases = [s.phase for s in steps]
        self.assertEqual([k for i, k in enumerate(phases) if i == 0 or k != phases[i - 1]],
                         ["logo_in", "hold", "logo_out", "swap", "app_in"])
        self.assertTrue(all(0.0 <= s.alpha <= 1.0 for s in steps))
        ins = [s.alpha for s in steps if s.phase == "logo_in"]; outs = [s.alpha for s in steps if s.phase == "logo_out"]; app = [s.alpha for s in steps if s.phase == "app_in"]
        self.assertEqual((ins[-1], outs[-1], app[-1]), (1.0, 0.0, 1.0)); self.assertEqual(ins, sorted(ins)); self.assertEqual(outs, sorted(outs, reverse=True)); self.assertEqual(app, sorted(app))
        self.assertTrue([s.alpha for s in steps if s.phase == "swap"] == [0.0])          # app is revealed only while fully transparent
        self.assertLess(sum(s.delay for s in steps), 3500)
        slide = [s.offset for s in steps if s.phase in ("swap", "app_in")]
        self.assertEqual(slide[0], splash.SLIDE_PX); self.assertEqual(slide[-1], 0); self.assertEqual(slide, sorted(slide, reverse=True))   # slides up into place
        self.assertTrue(all(s.offset == 0 for s in steps if s.phase in ("logo_in", "hold", "logo_out")))

    def test_layout_never_chooses_a_layout_that_clips(self):
        yt, clip, cap = (520, 400), (430, 380), (330, 420)
        for w in range(800, 2200, 37):
            spec = layout.choose_spec(w, 900, yt, clip, cap, 700, 260, 40)
            need_w, _ = layout.required_size(spec, yt, clip, cap, 700, 260, 40)
            self.assertTrue(w >= need_w or spec.name == "compact", (w, spec.name, need_w))
        self.assertEqual(layout.choose_spec(2000, 900, yt, clip, cap, 700, 260, 40).name, "wide")
        self.assertNotEqual(layout.choose_spec(1200, 900, yt, clip, cap, 700, 260, 40).name, "wide")   # layout_for says wide, content says no

    def test_required_size_grows_with_content(self):
        s = layout.spec_for_name("compact", 800)
        a = layout.required_size(s, (300, 200), (300, 200), (300, 200), 400, 200, 40)
        b = layout.required_size(s, (300, 200), (300, 300), (300, 200), 400, 200, 40)
        self.assertGreater(b[1], a[1])


class BrandingAndAssetTests(unittest.TestCase):
    def test_no_studio_in_branding(self):
        files = [p for p in ROOT.rglob("*") if p.is_file() and p.suffix in (".py", ".bat", ".md", ".spec", ".iss", ".txt", ".example", ".command") and "tests" not in p.parts]
        for p in files:
            for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
                if re.search(r"blumotel[ _-]?studio", line, re.I) and "LEGACY" not in line and "old Blumotel" not in line:
                    self.fail(f"{p.name}:{n}: {line.strip()}")
        self.assertEqual(__import__("blumotel").APP_NAME, "BLUMOTEL")

    def test_icon_is_the_white_logo_unmodified_and_square(self):
        icon = Image.open(ROOT / "assets" / "icon.png").convert("RGBA"); self.assertEqual(icon.size[0], icon.size[1])
        solid = [px[:3] for px in icon.get_flattened_data() if px[3] == 255]
        self.assertTrue(solid and all(c == (255, 255, 255) for c in solid))                     # nothing but white logo pixels
        self.assertEqual(icon.getpixel((0, 0))[3], 0)                                           # transparent padding, no tile/background
        src = Image.open(ROOT / "assets" / "logo_white.png").convert("RGBA"); sb = src.getchannel("A").getbbox()
        ib = icon.getchannel("A").getbbox(); self.assertAlmostEqual((sb[2]-sb[0]) / (sb[3]-sb[1]), (ib[2]-ib[0]) / (ib[3]-ib[1]), delta=0.02)   # aspect kept
        self.assertGreater(max(ib[2] - ib[0], ib[3] - ib[1]) / icon.size[0], 0.5)               # fills the slot
        self.assertLess(ib[0], icon.size[0] - ib[2] + 2)                                         # centred
        self.assertEqual(abs((ib[0] + ib[2]) - icon.size[0]) <= 2 and abs((ib[1] + ib[3]) - icon.size[1]) <= 2, True)

    def test_logos_are_light_and_dark_variants_of_the_same_artwork(self):
        b = Image.open(ROOT / "assets" / "logo_black.png").convert("RGBA"); w = Image.open(ROOT / "assets" / "logo_white.png").convert("RGBA")
        self.assertEqual(b.size, w.size)
        self.assertLess(max(px[:3] for px in b.get_flattened_data() if px[3] > 250)[0], 40); self.assertEqual(min(px[:3] for px in w.get_flattened_data() if px[3] > 250)[0], 255)


class InstallerTests(unittest.TestCase):
    def test_installer_installs_python_ffmpeg_env_and_shortcuts(self):
        bat = (ROOT / "BLUMOTEL.bat").read_text(encoding="utf-8")
        for need in ("Python.Python.3.12", "Gyan.FFmpeg", "%DEST%\\.env", '"%HERE%_env"', "CreateShortcut", "pip install", "requirements.txt",
                     "codeload.github.com", "launch.py", ".venv"):
            self.assertIn(need, bat)
        self.assertIn(b"\r\n", (ROOT / "BLUMOTEL.bat").read_bytes())                        # cmd.exe needs CRLF
        iss = (ROOT / "installer" / "BLUMOTEL.iss").read_text(encoding="utf-8")
        for need in ("Gyan.FFmpeg", "Python.Python.3.12", ".env", "BLUMOTEL.exe"):
            self.assertIn(need, iss)

    def test_spotify_setup_button_is_back(self):
        src = (ROOT / "blumotel" / "app.py").read_text(encoding="utf-8")
        self.assertIn('"Spotify setup"', src); self.assertIn("def open_spotify_setup", src)


class ColorMathTests(unittest.TestCase):
    def test_roundtrip_and_picker_geometry(self):
        from blumotel import colorutil as cu
        for h in ("#0B86A7", "#FF0000", "#000000", "#FFFFFF", "#CFC3EE", "#123456"):
            self.assertEqual(cu.hsv_to_hex(*cu.hex_to_hsv(h)), h)
        self.assertEqual(cu.sv_from_point(0, 0, 200, 100), (0.0, 1.0)); self.assertEqual(cu.sv_from_point(200, 100, 200, 100), (1.0, 0.0))
        self.assertEqual(cu.sv_from_point(-50, 999, 200, 100), (0.0, 0.0))                        # clamped
        for s_, v_ in ((0.3, 0.8), (1, 1), (0, 0)): self.assertEqual(cu.sv_from_point(*cu.point_from_sv(s_, v_, 200, 100), 200, 100), (s_, v_))
        self.assertEqual(cu.hue_from_x(100, 100), 1.0)

    def test_images(self):
        from blumotel import colorutil as cu
        im = cu.sv_image(0.0, 120, 80)
        near = lambda px, want: all(abs(a - b) <= 6 for a, b in zip(px, want))
        self.assertTrue(near(im.getpixel((0, 0)), (255, 255, 255))); self.assertTrue(near(im.getpixel((119, 0)), (255, 0, 0)))
        self.assertTrue(near(im.getpixel((0, 79)), (0, 0, 0))); self.assertEqual(im.size, (120, 80))
        bar = cu.hue_bar_image(200, 10); self.assertEqual(bar.getpixel((0, 5)), (255, 0, 0)); self.assertEqual(bar.size, (200, 10))
        self.assertGreater(bar.getpixel((66, 5))[1], 200)                                         # a third along: green


class RainbowAndFadeTests(unittest.TestCase):
    def test_rainbow_special_palette(self):
        self.assertIn("Rainbow", ALL_PALETTE_NAMES); self.assertNotIn("Rainbow", PALETTE_NAMES)   # the 10 pastel palettes are unchanged
        for dark, bg, surface in ((False, "#F2F2F5", "#FAFAFC"), (True, "#131316", "#1C1C20")):
            t = build_theme("Rainbow", dark); self.assertTrue(t.rainbow); self.assertEqual((t.bg, t.surface), (bg, surface))
            for label, fg, b, need in t.text_pairs(): self.assertGreaterEqual(contrast_ratio(fg, b), need, label)
            for i in range(0, 360):
                ph = i / 360
                self.assertGreaterEqual(contrast_ratio(rainbow_text_color(ph, dark, t.bg), t.bg), 4.5)
                self.assertGreaterEqual(contrast_ratio(rainbow_text_color(ph, dark, t.surface), t.surface), 4.5)
                self.assertGreaterEqual(contrast_ratio(INK, rainbow_fill(ph)), 4.5)                # dark text readable on every button colour
        hues = {rainbow_fill(i / 24) for i in range(24)}; self.assertEqual(len(hues), 24)          # genuinely a full rainbow
        self.assertFalse(build_theme("Rosewater", False).rainbow)

    def test_rainbow_name_is_reserved_and_persists(self):
        self.assertNotEqual(cpal.validate_name("rainbow", []), "")
        d = Path(tempfile.mkdtemp()); Preferences(d).update(palette="Rainbow"); self.assertEqual(Preferences(d).get("palette"), "Rainbow")

    def test_blend_endpoints_and_midpoint(self):
        a, b = build_theme("Rosewater", False), build_theme("Sea Glass", True)
        self.assertEqual(blend_themes(a, b, 0.0).bg, a.bg); self.assertEqual(blend_themes(a, b, 1.0), b)
        m = blend_themes(a, b, 0.5); self.assertEqual(m.dark, b.dark); self.assertNotIn(m.bg, (a.bg, b.bg))
        self.assertEqual(blend_themes(a, b, 2.0), b); self.assertEqual(blend_themes(a, b, -1).bg, a.bg)

    def test_animations_pref_defaults_on_and_persists(self):
        d = Path(tempfile.mkdtemp()); p = Preferences(d); self.assertTrue(p.get("animations"))
        p.update(animations=False); self.assertFalse(Preferences(d).get("animations"))


class PlaylistFilterTests(unittest.TestCase):
    def test_filter(self):
        from blumotel.metadata import extract_track_metadata, filter_tracks
        tr = [extract_track_metadata(payload(name=n, artists=ar, album=al, album_artists=ar[:1]))
              for n, ar, al in (("Caf\u00e9 Song (Remastered 2011)", ("A\u00e9",), "Abbey Road (Remastered)"), ("Other", ("Feat Guy", "Lead"), "Z"))]
        self.assertEqual(filter_tracks(tr, "cafe"), [0]); self.assertEqual(filter_tracks(tr, "remastered"), [0])   # raw titles searchable too
        self.assertEqual(filter_tracks(tr, "lead"), [1]); self.assertEqual(filter_tracks(tr, "abbey cafe"), [0])
        self.assertEqual(filter_tracks(tr, ""), [0, 1]); self.assertEqual(filter_tracks(tr, "nomatch"), [])


class SetupHelpTests(unittest.TestCase):
    def test_message_reflects_what_is_configured(self):
        from blumotel.setup_help import setup_message
        p = Path("C:/Users/x/AppData/Local/Programs/BLUMOTEL/.env")
        miss = setup_message({}, p); self.assertIn(str(p), miss); self.assertEqual(miss.count("MISSING"), 3)
        ok = setup_message({"SPOTIFY_CLIENT_ID": "a", "SPOTIFY_CLIENT_SECRET": "b"}, p, signed_in=True)
        self.assertIn("ready", ok); self.assertIn("already signed in", ok); self.assertEqual(ok.count("MISSING"), 1)
        for m in (miss, ok):
            self.assertIn("http://127.0.0.1:8888/callback", m); self.assertIn("own or collaborate", m); self.assertNotIn("%APPDATA%", m)


class MacSupportTests(unittest.TestCase):
    def test_settings_and_output_locations(self):
        from blumotel import config
        home = Path.home()
        self.assertEqual(config.app_data_dir(platform="darwin"), home / "Library" / "Application Support" / "BLUMOTEL")
        self.assertEqual(config.default_output_dir("darwin"), str(home / "Movies" / "BLUMOTEL"))
        self.assertEqual(config.default_output_dir("win32"), str(home / "Videos" / "BLUMOTEL"))

    def test_credentials_folder_is_next_to_the_app_bundle_on_mac(self):
        from blumotel.config import frozen_app_folder
        exe = Path("/Applications/Stuff/BLUMOTEL.app/Contents/MacOS/BLUMOTEL")
        self.assertEqual(frozen_app_folder(exe, "darwin"), Path("/Applications/Stuff"))
        self.assertEqual(frozen_app_folder(Path("C:/BLUMOTEL/BLUMOTEL.exe"), "win32"), Path("C:/BLUMOTEL"))

    def test_mac_dark_mode_detection(self):
        class R:
            def __init__(s, code, out=""): s.returncode, s.stdout = code, out
        self.assertTrue(detect_system_dark(platform="darwin", runner=lambda *a, **k: R(0, "Dark\n")))
        self.assertFalse(detect_system_dark(platform="darwin", runner=lambda *a, **k: R(1, "")))      # light mode: the key does not exist
        def boom(*a, **k): raise OSError("no defaults")
        self.assertIsNone(detect_system_dark(platform="darwin", runner=boom))
        self.assertIsNone(detect_system_dark(platform="linux"))
        self.assertTrue(detect_system_dark(lambda: 0)); self.assertFalse(detect_system_dark(lambda: 1))      # Windows path unchanged
        self.assertFalse(resolve_dark(MODE_SYSTEM, detect_system_dark(platform="darwin", runner=lambda *a, **k: R(1))))

    def test_homebrew_folders_searched_for_ffmpeg_on_mac_only(self):
        from blumotel.media import extra_tool_dirs, ffmpeg_help
        base = Path("/x/BLUMOTEL")
        mac = extra_tool_dirs(base, "darwin", None, Path("/d")); self.assertIn(Path("/opt/homebrew/bin"), mac); self.assertIn(Path("/usr/local/bin"), mac); self.assertIn(base / "ffmpeg", mac)
        win = extra_tool_dirs(base, "win32", "C:/Users/u/AppData/Local", Path("/d")); self.assertNotIn(Path("/opt/homebrew/bin"), win)
        self.assertTrue(any("WinGet" in str(p) for p in win))
        self.assertIn("brew", ffmpeg_help("darwin")); self.assertIn(".command", ffmpeg_help("darwin")); self.assertNotIn("winget", ffmpeg_help("darwin"))
        self.assertIn("winget", ffmpeg_help("win32")); self.assertNotIn("brew", ffmpeg_help("win32"))

    def test_fallback_fonts_per_platform_and_registration_is_safe_off_mac(self):
        from blumotel import fonts
        self.assertIn(fonts.FALLBACK, ("Segoe UI", "Helvetica Neue", "DejaVu Sans"))
        self.assertEqual(fonts.register_fonts() if __import__("sys").platform not in ("win32", "darwin") else 0, 0)

    def test_mac_packaging_files(self):
        spec = (ROOT / "BLUMOTEL_mac.spec").read_text(encoding="utf-8")
        for need in ("BUNDLE(", 'icon="assets/icon.icns"', "console=False", "NSHighResolutionCapable", "com.blumotel.app", '("assets", "assets")', "yt_dlp"):
            self.assertIn(need, spec)
        with Image.open(ROOT / "assets" / "icon.icns") as icns:
            self.assertEqual(icns.format, "ICNS"); self.assertGreaterEqual(icns.size[0], 512)
        import os
        for name in ("BLUMOTEL.command", "build_mac.command"):
            p = ROOT / name; txt = p.read_text(encoding="utf-8")
            self.assertTrue(txt.startswith("#!/bin/bash"), name); self.assertTrue(os.access(p, os.X_OK), f"{name} must be executable")
        inst = (ROOT / "BLUMOTEL.command").read_text(encoding="utf-8")
        for need in ("brew install ffmpeg", "python-tk", "import sys, tkinter", '"$DEST/.env"', "_env", "requirements.txt", "Info.plist", "icon.icns",
                     "CFBundleExecutable", "xattr -dr com.apple.quarantine", "launch.py", "codeload.github.com"):
            self.assertIn(need, inst)
        self.assertNotIn(b"\r\n", (ROOT / "BLUMOTEL.command").read_bytes())                 # bash needs LF
        self.assertIn("BLUMOTEL_mac.spec", (ROOT / "build_mac.command").read_text(encoding="utf-8"))

    def test_mac_app_has_no_windows_only_calls_outside_guards(self):
        src = (ROOT / "blumotel" / "app.py").read_text(encoding="utf-8")
        for call in ("os.startfile", "ctypes.windll", "winreg"):
            for line in src.splitlines():
                if call in line: self.assertTrue("win32" in "".join(src.splitlines()[max(0, src.splitlines().index(line) - 12):src.splitlines().index(line)]), line)


class CustomCoverTests(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())

    def test_prepare_formats_alpha_rotation_and_errors(self):
        from blumotel.artwork import prepare_custom_cover
        from blumotel.media import MediaError
        Image.new("RGB", (300, 200), (200, 30, 30)).save(self.d / "a.png")
        out = prepare_custom_cover(self.d / "a.png", self.d / "out" / "c.jpg")
        with Image.open(out) as im: self.assertEqual((im.format, im.mode, im.size), ("JPEG", "RGB", (300, 200)))
        Image.new("RGBA", (100, 100), (255, 255, 255, 0)).save(self.d / "t.png")                      # fully transparent -> black, not garbage
        with Image.open(prepare_custom_cover(self.d / "t.png", self.d / "t.jpg")) as im: self.assertLess(sum(im.getpixel((50, 50))), 30)
        Image.new("P", (80, 80), 3).save(self.d / "p.gif"); prepare_custom_cover(self.d / "p.gif", self.d / "p.jpg")
        ex = Image.new("RGB", (200, 100), (0, 200, 0)); e = Image.Exif(); e[274] = 6                  # EXIF "rotate 90" (phone photo)
        ex.save(self.d / "r.jpg", exif=e)
        with Image.open(prepare_custom_cover(self.d / "r.jpg", self.d / "r2.jpg")) as im: self.assertEqual(im.size, (100, 200))
        Image.new("RGB", (5000, 2500), (1, 2, 3)).save(self.d / "big.png")
        with Image.open(prepare_custom_cover(self.d / "big.png", self.d / "big.jpg")) as im: self.assertEqual(max(im.size), 4096)
        Image.new("RGB", (20, 20)).save(self.d / "tiny.png"); (self.d / "x.png").write_bytes(b"not an image"); (self.d / "e.png").write_bytes(b"")
        for name in ("tiny.png", "x.png", "e.png", "missing.png"):
            with self.assertRaises(MediaError, msg=name): prepare_custom_cover(self.d / name, self.d / "n.jpg")
        self.assertFalse((self.d / "n.jpg").exists())

    @unittest.skipUnless(__import__("shutil").which("ffmpeg"), "ffmpeg not installed")
    def test_export_really_uses_the_custom_picture(self):
        import subprocess
        from blumotel.artwork import prepare_custom_cover
        from blumotel.media import MODE_COVER, probe_media, run_export
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "sine=duration=4", str(self.d / "a.wav")], check=True)
        Image.new("RGB", (640, 640), (230, 20, 20)).save(self.d / "spotify.jpg")                      # "album cover": red
        Image.new("RGB", (500, 500), (20, 20, 230)).save(self.d / "mine.png")                         # custom picture: blue
        mine = prepare_custom_cover(self.d / "mine.png", self.d / "mine.jpg")
        out = run_export(mode=MODE_COVER, info=probe_media(str(self.d / "a.wav")), cover=str(mine), start=0, end=2, output=self.d / "o.mp4")
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(out), "-frames:v", "1", str(self.d / "frame.png")], check=True)
        with Image.open(self.d / "frame.png") as f: r, g, b = f.convert("RGB").getpixel((540, 540))
        self.assertGreater(b, 150); self.assertLess(r, 90)                                            # blue picture, not the red album cover

    @unittest.skipUnless(__import__("shutil").which("ffmpeg"), "ffmpeg not installed")
    def test_export_does_not_crop_or_reshape_pictures(self):
        """Border removal was dropped: a wide picture is fitted inside a 1080x1080 frame exactly as before."""
        import subprocess
        from blumotel.media import MODE_COVER, build_export_command, probe_media, run_export
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "sine=duration=3", str(self.d / "a.wav")], check=True)
        Image.new("RGB", (1280, 720), (30, 140, 200)).save(self.d / "wide.jpg")
        o = probe_media(str(run_export(mode=MODE_COVER, info=probe_media(str(self.d / "a.wav")), cover=str(self.d / "wide.jpg"), start=0, end=2, output=self.d / "o.mp4")))
        self.assertEqual((o.width, o.height), (1080, 1080))
        cmd = build_export_command("ffmpeg", mode=MODE_COVER, source="a.wav", cover="c.jpg", start=0, duration=2, output="o.mp4")
        self.assertNotIn("crop", " ".join(cmd)); self.assertNotIn("cropdetect", " ".join(cmd))

    def test_legacy_export_mode_name_is_migrated(self):
        d = Path(tempfile.mkdtemp()); (d / "preferences.json").write_text(json.dumps({"export_mode": "Spotify cover + audio"}))
        from blumotel.media import MODE_COVER
        self.assertEqual(Preferences(d).get("export_mode"), MODE_COVER)


if __name__ == "__main__":
    unittest.main()
