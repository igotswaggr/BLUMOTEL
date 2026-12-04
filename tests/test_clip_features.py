"""Auto YouTube search, caption auto-copy, export-folder button, in-app viewer/scrubbing and preview.

The player engine is checked against REAL FFmpeg with a colour-coded video (red 0-2 s, green 2-4 s, blue 4-6 s),
so seeking accuracy and playback timing are measured, not assumed. UI parts run on the recording fake Tk.
"""
import shutil
import subprocess
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path

from tests import fake_tk

HAVE_FFMPEG = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


def make_rgb_video(folder: Path) -> Path:
    out = folder / "rgb.mp4"
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                    "-f", "lavfi", "-i", "color=red:s=320x180:d=2:r=30", "-f", "lavfi", "-i", "color=lime:s=320x180:d=2:r=30",
                    "-f", "lavfi", "-i", "color=blue:s=320x180:d=2:r=30", "-f", "lavfi", "-i", "sine=f=440:d=6",
                    "-filter_complex", "[0][1][2]concat=n=3:v=1:a=0[v]", "-map", "[v]", "-map", "3:a",
                    "-c:v", "libx264", "-g", "90", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(out)], check=True)
    return out


def colour(rgb) -> str:
    r, g, b = rgb[:3]
    return "R" if r > 200 and g < 80 else "G" if g > 200 and r < 80 else "B" if b > 200 and r < 80 else "?"


@unittest.skipUnless(HAVE_FFMPEG, "needs ffmpeg/ffprobe")
class PlayerEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp())
        cls.src = str(make_rgb_video(cls.dir))

    def test_grab_frame_is_frame_accurate(self):
        from blumotel.player import grab_frame
        for t, want in ((0.5, "R"), (1.95, "R"), (2.05, "G"), (3.9, "G"), (4.1, "B"), (6.5, "B")):   # 6.5 = past the end
            data = grab_frame(self.src, t, 64, 36)
            self.assertEqual(len(data), 64 * 36 * 3)
            self.assertEqual(colour(data), want, t)

    def test_play_is_paced_by_the_clock_and_stops(self):
        from blumotel.player import ClipPlayer, PREVIEW_FPS
        p = ClipPlayer()
        p.play(self.src, 1.5, 2.5, (64, 36), has_audio=True, ffplay="", platform="linux")   # no sound device here
        self.assertFalse(p.has_audio_output)
        seen, last = [], None
        while not p.finished:
            f = p.latest()
            if f and f[0] != last:
                last = f[0]
                seen.append((p.position(), colour(f[1])))
            time.sleep(0.005)
        p.stop()
        self.assertFalse(p.playing)
        self.assertGreaterEqual(len(seen), PREVIEW_FPS * 0.8)                   # ~1 s of frames actually shown
        switch = next(pos for pos, c in seen if c == "G")
        self.assertAlmostEqual(switch, 2.0, delta=0.12)                        # picture changes when the clock says so

    def test_audio_command_choices(self):
        from blumotel.player import audio_command
        a = audio_command("s.mp4", 1, 2, ffplay="ffplay", ffmpeg="ffmpeg", platform="win32")
        self.assertIn("-nodisp", a)                                            # sound only, no player window
        m = audio_command("s.mp4", 1, 2, ffplay=None, ffmpeg="ffmpeg", platform="darwin")
        self.assertIn("audiotoolbox", m)                                       # Homebrew FFmpeg has no ffplay
        self.assertIsNone(audio_command("s.mp4", 1, 2, ffplay=None, ffmpeg="ffmpeg", platform="win32"))


class AppFlowTests(unittest.TestCase):
    def setUp(self):
        self._saved = fake_tk.snapshot()
        self.tk = fake_tk.install()
        from blumotel import app as appmod
        from blumotel.config import Preferences
        from blumotel.tasks import TaskRunner
        self.appmod, self.dir = appmod, Path(tempfile.mkdtemp())
        self.root = self.tk.Tk()
        prefs = Preferences(self.dir)
        prefs.update(animations=False, output_dir=str(self.dir / "out"))
        self.app = appmod.App(self.root, prefs=prefs, env={}, splash=False)

        class Sync(TaskRunner):
            def run(self, work, on_ok=None, on_error=None):
                try:
                    r = work()
                except BaseException as e:  # noqa: BLE001
                    if on_error:
                        on_error(e)
                    return None
                if on_ok:
                    on_ok(r)
        self.app.runner = Sync()
        self.app.out_var.set(str(self.dir / "out"))
        self.app._relayout(force=True)

        class Photo:                                                           # stands in for ImageTk.PhotoImage
            def __init__(self, im):
                self.im = im

            def width(self): return self.im.width

            def height(self): return self.im.height

            def paste(self, im): self.im = im
        self._orig = (appmod.ImageTk, appmod.search_ytdlp, appmod.download_media, appmod.find_tool)
        appmod.ImageTk = types.SimpleNamespace(PhotoImage=Photo)

    def tearDown(self):
        a = self.appmod
        a.ImageTk, a.search_ytdlp, a.download_media, a.find_tool = self._orig
        self.app.player.stop()
        fake_tk.restore(self._saved)

    def track(self, title="Wake Me Up", artist="Avicii"):
        from blumotel.metadata import extract_track_metadata
        from tests.test_metadata import payload
        return extract_track_metadata(payload(name=title, artists=(artist,)))

    # ------------------------------------------------------------------ 1. auto search
    def test_fetch_track_searches_youtube_automatically(self):
        from blumotel.youtube import VideoResult
        queries = []
        self.appmod.search_ytdlp = lambda q, n: queries.append(q) or [VideoResult("abc", q + " (Official)", "Chan", 200)]
        self.app._on_track(self.track())
        self.assertEqual(queries, ["Wake Me Up Avicii"])
        self.assertEqual(self.app.tree.rows["0"][0], "Wake Me Up Avicii (Official)")

    def test_a_second_fetch_during_a_search_is_searched_afterwards(self):
        from blumotel.youtube import VideoResult
        queries = []
        self.appmod.search_ytdlp = lambda q, n: queries.append(q) or [VideoResult("x", q, "c", 1)]
        a = self.app
        a._set_busy("search", True)                                           # a search is still running...
        a._on_track(self.track("Levels"))
        self.assertTrue(a._pending_search); self.assertEqual(queries, [])
        a._on_results(([], "yt-dlp"))                                         # ...it finishes -> the new song is searched
        self.assertEqual(queries, ["Levels Avicii"])
        self.assertEqual(a.tree.rows["0"][0], "Levels Avicii")

    def test_auto_search_failure_has_no_popup_and_keeps_spotify_status(self):
        from blumotel.youtube import YouTubeError
        def boom(q, n): raise YouTubeError("yt-dlp is not installed.")
        self.appmod.search_ytdlp = boom
        orig_cover = self.appmod.fetch_cover
        self.appmod.fetch_cover = lambda url, path: path                     # no network in tests
        self.addCleanup(setattr, self.appmod, "fetch_cover", orig_cover)
        mb = sys.modules["tkinter.messagebox"]; mb.calls.clear()
        self.app._on_track(self.track())
        self.assertIn("Spotify loaded", self.app.status_var.get())
        self.assertIn("YouTube search failed", self.app.status_var.get())
        self.assertFalse([c for c in mb.calls if c[0] == "showerror"])

    # ------------------------------------------------------------ 2. caption auto copy
    def test_export_copies_the_caption_to_the_clipboard(self):
        out = self.dir / "out"; out.mkdir()
        video = out / "Wake Me Up - Avicii.mp4"; video.write_bytes(b"x")
        self.app._on_exported(video, "Wake Me Up - Avicii (2013) ★")
        self.assertEqual(self.root.clipboard, "Wake Me Up - Avicii (2013) ★")
        self.assertIn("Caption copied", self.app.status_var.get())
        self.assertEqual(self.app._last_export, video)

    # ------------------------------------------------------------- 5. open export folder
    def test_open_folder_button_reveals_last_export_or_opens_folder(self):
        a = self.app
        self.assertEqual(a.open_out_btn.text, "Open folder")
        opened, revealed = [], []
        a.open_folder = opened.append
        a.reveal_file = lambda p: revealed.append(p) or True
        a.open_output_folder()                                                # nothing exported yet
        self.assertEqual(opened, [self.dir / "out"]); self.assertTrue((self.dir / "out").is_dir())
        video = self.dir / "out" / "clip.mp4"; video.write_bytes(b"x")
        a._last_export = video
        a.open_output_folder()
        self.assertEqual(revealed, [video])                                   # shows the exported file selected

    # ------------------------------------------------------- 4. downloads include video
    def test_download_always_includes_the_video(self):
        from blumotel.youtube import VideoResult
        seen = {}
        self.appmod.find_tool = lambda n: "/bin/" + n
        self.appmod.download_media = lambda url, dest, **kw: seen.update(kw) or (_ for _ in ()).throw(RuntimeError("stop"))
        a = self.app
        a.export_mode_var.set(self.appmod.MODE_COVER)
        a.selected = VideoResult("abc", "t", "c", 1)
        a.download_selected()
        self.assertIs(seen["audio_only"], False)

    # ------------------------------------------------------ 4. viewer + scrubbing (real FFmpeg)
    @unittest.skipUnless(HAVE_FFMPEG, "needs ffmpeg/ffprobe")
    def test_viewer_follows_the_start_and_end_handles(self):
        from blumotel.media import probe_media
        a = self.app
        a._on_probed(probe_media(str(make_rgb_video(self.dir))))
        self.assertFalse(a.view_box._grid.get("_removed"))                   # the viewer appears for a video
        a._scrub_kick()
        mid = lambda: colour(a._view_frame.getpixel((a._view_frame.width // 2, a._view_frame.height // 2)))
        self.assertEqual(mid(), "R")                                          # first frame
        a._on_start_scale(3.0); a._scrub_kick()
        self.assertEqual(mid(), "G")                                          # start handle at 3 s -> green part
        a._on_end_scale(5.5); a._scrub_kick()
        self.assertEqual(mid(), "B")                                          # end handle at 5.5 s -> blue part
        a._on_end_scale(4.0); a._scrub_kick()
        self.assertEqual(mid(), "G")                                          # end is exclusive: last frame before 4 s
        a._nudge("start", -1, 10); a._scrub_kick()                            # arrow buttons scrub too (3.0 -> 2.0 s)
        self.assertIn(mid(), ("G", "R"))
        self.assertEqual(a.view_var.get().split()[0], "Start")
        photo = a._view_photo
        self.assertEqual((photo.width(), photo.height()), a._viewer_size())   # rounded 16:9 picture in the card
        self.assertEqual(photo.im.getpixel((0, 0))[3], 0)

    def test_audio_only_file_shows_the_cover_and_viewer_hides_without_one(self):
        from blumotel.media import MediaInfo
        a = self.app
        a._on_probed(MediaInfo(str(self.dir / "a.m4a"), 30.0, False, True))
        self.assertTrue(a.view_box._grid.get("_removed"))                    # no picture and no cover yet

    # ----------------------------------------------------------- 3. in-app preview toggle
    def test_preview_plays_in_the_app_and_toggles_to_stop(self):
        from blumotel.media import MediaInfo
        a = self.app
        calls = []

        class FakePlayer:
            playing = False; has_audio_output = True; finished = False
            def play(s, src, start, end, size, has_audio=True):
                calls.append((src, start, end, size)); s.playing = True
            def stop(s): s.playing = False
            def latest(s): return None
            def position(s): return 1.0
        a.player = FakePlayer()
        a._on_probed(MediaInfo(str(self.dir / "v.mp4"), 10.0, True, True, 1920, 1080))
        a.clip.set_start(2000); a.clip.set_end(5000)
        a.preview_clip()
        self.assertEqual(calls, [(str(self.dir / "v.mp4"), 2.0, 5.0, a._decode_size)])
        self.assertEqual(a._decode_size, (384, 216))
        self.assertEqual(a.preview_btn.text, "Stop preview")
        self.assertIn("Previewing 00:00:02.000", a.status_var.get())
        a._play_tick(); self.assertIn("▶", a.view_var.get())             # playhead shown under the picture
        a.preview_clip()                                                      # press again = stop
        self.assertFalse(a.player.playing); self.assertEqual(a.preview_btn.text, "Preview clip")
        a.preview_clip(); a.player.finished = True; a._play_tick()             # plays to the end -> resets itself
        self.assertEqual(a.preview_btn.text, "Preview clip"); self.assertIn("finished", a.status_var.get())


if __name__ == "__main__":
    unittest.main()
