import json, tempfile, unittest
from pathlib import Path
from blumotel.captions import append_caption
from blumotel.config import Preferences, load_env, parse_env_text, sanitize_prefs, DEFAULT_PREFS
from blumotel.themes import *
from blumotel.timeline import ClipRange, format_time, parse_time
from blumotel.layout import layout_for, MIN_WIDTH, MIN_HEIGHT


class PersistenceTests(unittest.TestCase):
    def test_roundtrip_across_restarts(self):
        d = Path(tempfile.mkdtemp())
        p = Preferences(d)
        p.update(palette="Sea Glass", mode="Dark", suffix="\u266a")
        q = Preferences(d)                       # "restart"
        self.assertEqual((q.get("palette"), q.get("mode"), q.get("suffix")), ("Sea Glass", "Dark", "\u266a"))

    def test_empty_suffix_persists(self):
        d = Path(tempfile.mkdtemp()); Preferences(d).update(suffix="")
        self.assertEqual(Preferences(d).get("suffix"), "")

    def test_invalid_or_missing_file_uses_defaults(self):
        d = Path(tempfile.mkdtemp())
        self.assertEqual(Preferences(d).data, DEFAULT_PREFS)
        (d / "preferences.json").write_text("{not json", encoding="utf-8")
        self.assertEqual(Preferences(d).data, DEFAULT_PREFS)
        (d / "preferences.json").write_text(json.dumps({"palette": "Nope", "mode": 5, "suffix": 3}), encoding="utf-8")
        self.assertEqual(Preferences(d).data, DEFAULT_PREFS)

    def test_env_parsing_and_no_secrets_in_source(self):
        self.assertEqual(parse_env_text('# c\nSPOTIFY_CLIENT_ID="abc"\nX=1\n')["SPOTIFY_CLIENT_ID"], "abc")
        d = Path(tempfile.mkdtemp()); (d / ".env").write_text("SPOTIFY_CLIENT_ID=id1\nSPOTIFY_CLIENT_SECRET=s\n")
        self.assertEqual(load_env(d, environ={}, app_folder=d), {"SPOTIFY_CLIENT_ID": "id1", "SPOTIFY_CLIENT_SECRET": "s"})
        self.assertNotIn("X", load_env(d, environ={}, app_folder=d))


class ThemeTests(unittest.TestCase):
    def test_ten_palettes(self):
        self.assertEqual(len(PALETTE_NAMES), 10)
        for n in ("Rosewater", "Lavender Mist", "Sage Garden", "Powder Blue", "Peach Cloud", "Buttercream",
                  "Mint Macaron", "Lilac Bloom", "Sea Glass", "Apricot Milk"):
            self.assertIn(n, PALETTE_NAMES)

    def test_contrast_all_20_themes(self):
        for p in PALETTE_NAMES:
            for dark in (False, True):
                t = build_theme(p, dark)
                for label, fg, bg, need in t.text_pairs():
                    self.assertGreaterEqual(contrast_ratio(fg, bg), need, f"{p} dark={dark} {label}")

    def test_light_has_dark_text_dark_has_light_text(self):
        for p in PALETTE_NAMES:
            self.assertLess(luminance(build_theme(p, False).text), 0.2)
            self.assertGreater(luminance(build_theme(p, True).text), 0.9)   # dark mode text is near-white
            self.assertGreater(contrast_ratio(build_theme(p, True).muted, build_theme(p, True).surface), 7.0)
            self.assertGreater(luminance(build_theme(p, False).bg), 0.6)
            self.assertLess(luminance(build_theme(p, True).bg), 0.1)

    def test_light_mode_is_not_glaring(self):
        for p in PALETTE_NAMES:
            t = build_theme(p, False)
            self.assertLess(luminance(t.bg), 0.93, p); self.assertLess(luminance(t.surface), 0.97, p)
            self.assertGreater(luminance(t.bg), 0.6, p)

    def test_mode_resolution(self):
        self.assertFalse(resolve_dark(MODE_LIGHT, True))
        self.assertTrue(resolve_dark(MODE_DARK, False))
        self.assertTrue(resolve_dark(MODE_SYSTEM, True))
        self.assertFalse(resolve_dark(MODE_SYSTEM, False))
        self.assertFalse(resolve_dark(MODE_SYSTEM, None))      # detection failed -> Light fallback

    def test_system_detection_with_injected_reader(self):
        self.assertTrue(detect_system_dark(lambda: 0))
        self.assertFalse(detect_system_dark(lambda: 1))
        def boom(): raise OSError()
        self.assertIsNone(detect_system_dark(boom))


class TimelineTests(unittest.TestCase):
    def test_defaults_end_is_duration(self):
        c = ClipRange(); c.set_duration(215.123)
        self.assertEqual((c.start_ms, c.end_ms, c.duration_ms), (0, 215123, 215123))

    def test_start_past_end_moves_end_safely(self):
        c = ClipRange(); c.set_duration(100); c.set_end(10000)
        c.set_start(50000)
        self.assertLess(c.start_ms, c.end_ms); self.assertLessEqual(c.end_ms, c.duration_ms)

    def test_start_at_very_end(self):
        c = ClipRange(); c.set_duration(10)
        c.set_start(10**9)
        self.assertEqual(c.start_ms, 9999); self.assertEqual(c.end_ms, 10000)

    def test_end_before_start_moves_start(self):
        c = ClipRange(); c.set_duration(10); c.set_start(5000)
        c.set_end(1000)
        self.assertLess(c.start_ms, c.end_ms); self.assertGreaterEqual(c.start_ms, 0)

    def test_fine_adjust_exact_no_drift(self):
        c = ClipRange(); c.set_duration(60); c.set_start(1000)
        for _ in range(3): c.nudge_start(1)
        self.assertEqual(c.start_ms, 1003)
        for _ in range(10): c.nudge_start(10)
        self.assertEqual(c.start_ms, 1103)
        c.nudge_end(-1); self.assertEqual(c.end_ms, 59999)

    def test_clamping_and_invariant_fuzz(self):
        import random
        c = ClipRange(); c.set_duration(3.5); r = random.Random(1)
        for _ in range(2000):
            op = r.choice((c.set_start, c.set_end, c.nudge_start, c.nudge_end))
            op(r.randint(-5000, 9000))
            self.assertTrue(0 <= c.start_ms < c.end_ms <= c.duration_ms)

    def test_no_media_and_tiny_media(self):
        c = ClipRange(); self.assertFalse(c.has_media)
        with self.assertRaises(ValueError): c.validate()
        c.set_duration(0.002); c.validate(); self.assertGreater(c.end_ms, c.start_ms)
        c.set_duration(None); self.assertFalse(c.has_media)

    def test_time_format(self):
        self.assertEqual(format_time(3723456), "01:02:03.456")
        self.assertEqual(format_time(0), "00:00:00.000")
        self.assertEqual(parse_time("1:15.5"), 75500)


class CaptionsFileTests(unittest.TestCase):
    def test_multiple_appends_one_per_line_utf8(self):
        d = tempfile.mkdtemp()
        for c in ("Caf\u00e9 - \u00c9dith (1960) \u2605", "\u6b4c - \u30a2\u30fc\u30c6\u30a3\u30b9\u30c8 (2020) \U0001F525", "Plain - A (1999)"):
            self.assertTrue(append_caption(d, c).appended)
        lines = (Path(d) / "captions.txt").read_bytes().decode("utf-8").split("\n")
        self.assertEqual(lines[:3], ["Caf\u00e9 - \u00c9dith (1960) \u2605", "\u6b4c - \u30a2\u30fc\u30c6\u30a3\u30b9\u30c8 (2020) \U0001F525", "Plain - A (1999)"])
        self.assertEqual(lines[3], "")      # only the final newline, no blank lines in between

    def test_duplicate_skipped(self):
        d = tempfile.mkdtemp()
        append_caption(d, "A - B (2000) \u2605")
        r = append_caption(d, "A - B (2000) \u2605")
        self.assertFalse(r.appended)
        self.assertEqual((Path(d) / "captions.txt").read_text(encoding="utf-8").count("A - B"), 1)

    def test_existing_content_preserved_and_missing_newline_handled(self):
        d = Path(tempfile.mkdtemp()); f = d / "captions.txt"
        original = "Old \u2605 caf\u00e9 - X (1990)".encode("utf-8")        # no trailing newline
        f.write_bytes(original)
        append_caption(d, "New - Y (2001)")
        data = f.read_bytes()
        self.assertTrue(data.startswith(original))
        self.assertEqual(data.decode("utf-8").splitlines(), ["Old \u2605 caf\u00e9 - X (1990)", "New - Y (2001)"])

    def test_crlf_file_stays_crlf_and_newlines_in_caption_flattened(self):
        d = Path(tempfile.mkdtemp()); f = d / "captions.txt"; f.write_bytes(b"One\r\n")
        append_caption(d, "Two\nlines")
        self.assertEqual(f.read_bytes(), b"One\r\nTwo lines\r\n")

    def test_empty_caption_rejected_and_lock_cleaned(self):
        d = Path(tempfile.mkdtemp())
        with self.assertRaises(ValueError): append_caption(d, "  ")
        append_caption(d, "A - B (1)")
        self.assertEqual([p.name for p in d.iterdir()], ["captions.txt"])


class LayoutTests(unittest.TestCase):
    def test_breakpoints_and_min_size(self):
        names = {(w): layout_for(w, 800).name for w in (800, 899, 900, 1179, 1180, 2000)}
        self.assertEqual(names, {800: "compact", 899: "compact", 900: "medium", 1179: "medium", 1180: "wide", 2000: "wide"})
        self.assertEqual(layout_for(100, 100), layout_for(MIN_WIDTH, MIN_HEIGHT))

    def test_padding_shrinks_on_small(self):
        self.assertLess(layout_for(800, 640).outer_pad, layout_for(1400, 900).outer_pad)
        self.assertLess(layout_for(1400, 650).tree_rows, layout_for(1400, 900).tree_rows)


if __name__ == "__main__":
    unittest.main()
