import shutil, subprocess, tempfile, unittest
from pathlib import Path
from blumotel import media
from blumotel.media import *
from blumotel.spotify import SpotifyClient, SpotifyError
from blumotel.youtube import *
from tests.test_metadata import payload, TID

URL = f"https://open.spotify.com/track/{TID}"


class Resp:
    def __init__(self, code=200, data=None, headers=None, text=""):
        self.status_code, self._d, self.headers, self.text, self.content = code, data, headers or {}, text, b""
    def json(self):
        if self._d is None: raise ValueError()
        return self._d
    def raise_for_status(self): pass


class FakeHttp:
    def __init__(self, token=None, track=None, exc=None):
        self.token = token or Resp(200, {"access_token": "T", "expires_in": 3600})
        self.track = track or Resp(200, payload())
        self.exc, self.calls = exc, []
    def request(self, method, url, **kw):
        self.calls.append((method, url))
        if self.exc: raise self.exc
        return self.token if "accounts.spotify" in url else self.track


class SpotifyTests(unittest.TestCase):
    def client(self, **kw):
        return SpotifyClient("id", "secret", http=FakeHttp(**kw))

    def test_success_and_token_cached(self):
        c = self.client(); m = c.fetch_track(URL); c.fetch_track(URL)
        self.assertEqual(m.year, "1998")
        self.assertEqual(sum("accounts" in u for _, u in c._http.calls), 1)

    def test_errors_are_friendly(self):
        cases = [dict(track=Resp(404)), dict(track=Resp(403)), dict(track=Resp(429, headers={"Retry-After": "7"})),
                 dict(track=Resp(500)), dict(token=Resp(401)), dict(token=Resp(429, headers={"Retry-After": "3"})),
                 dict(exc=ConnectionError("x")), dict(exc=TimeoutError("x")), dict(track=Resp(200, {"nope": 1}))]
        for kw in cases:
            with self.assertRaises(SpotifyError, msg=str(kw)) as cm:
                self.client(**kw).fetch_track(URL)
            self.assertTrue(len(str(cm.exception)) > 15)
        with self.assertRaises(SpotifyError) as cm:
            self.client(track=Resp(429, headers={"Retry-After": "7"})).fetch_track(URL)
        self.assertIn("7 seconds", str(cm.exception))

    def test_missing_credentials_and_bad_url(self):
        with self.assertRaises(SpotifyError) as cm: SpotifyClient("", "", http=FakeHttp()).fetch_track(URL)
        self.assertIn(".env", str(cm.exception))
        self.assertNotIn("Spotify setup", str(cm.exception))
        with self.assertRaises(SpotifyError): self.client().fetch_track("https://example.com")

    def test_no_youtube_fallback_on_failure(self):
        with self.assertRaises(SpotifyError): self.client(track=Resp(403)).fetch_track(URL)


class FakeYDL:
    last_opts = last_query = None
    def __init__(self, opts): FakeYDL.last_opts = opts
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def extract_info(self, q, download=False):
        FakeYDL.last_query = q
        n = int(q.split(":")[0].replace("ytsearch", ""))
        entries = [{"id": f"id{i:03d}", "title": f"T{i}", "channel": f"C{i}", "duration": 60 + i,
                    "thumbnails": [{"url": f"u{i}", "width": 10, "height": 10}]} for i in range(n)]
        entries += [None, {"title": "no id"}, {"id": "id000", "title": "dup"}]
        return {"entries": entries}


class YouTubeTests(unittest.TestCase):
    def test_requests_100_and_maps_metadata(self):
        r = search_ytdlp("song artist", ydl_cls=FakeYDL)
        self.assertEqual(FakeYDL.last_query, "ytsearch100:song artist")
        self.assertEqual(len(r), 100)
        self.assertEqual((r[5].title, r[5].channel, r[5].duration_text, r[5].thumbnail), ("T5", "C5", "1:05", "u5"))
        self.assertEqual(r[5].url, "https://www.youtube.com/watch?v=id005")

    def test_empty_query_and_failure(self):
        with self.assertRaises(YouTubeError): search_ytdlp("  ", ydl_cls=FakeYDL)
        class Bad(FakeYDL):
            def extract_info(self, *a, **k): raise RuntimeError("getaddrinfo failed")
        with self.assertRaises(YouTubeError) as cm: search_ytdlp("x", ydl_cls=Bad)
        self.assertIn("Network", str(cm.exception))

    def test_duration_helpers(self):
        self.assertEqual(parse_iso8601_duration("PT3M45S"), 225.0)
        self.assertEqual(parse_iso8601_duration("PT1H2M3S"), 3723.0)
        self.assertIsNone(parse_iso8601_duration("junk"))
        self.assertEqual(format_duration(3661), "1:01:01"); self.assertEqual(format_duration(None), "\u2014")

    def test_download_failure_is_friendly_and_missing_file_detected(self):
        class Fail(FakeYDL):
            def extract_info(self, *a, **k): raise RuntimeError("ERROR: Video unavailable")
        with self.assertRaises(YouTubeError) as cm:
            download_media("u", Path(tempfile.mkdtemp()), audio_only=True, ydl_cls=Fail)
        self.assertIn("unavailable", str(cm.exception).lower())
        class Ghost(FakeYDL):
            def extract_info(self, *a, **k): return {"id": "zzz", "requested_downloads": [{"filepath": "/nonexistent.m4a"}]}
        with self.assertRaises(YouTubeError):
            download_media("u", Path(tempfile.mkdtemp()), audio_only=True, ydl_cls=Ghost)

    def test_download_success_and_formats(self):
        d = Path(tempfile.mkdtemp()); msgs = []
        class Ok(FakeYDL):
            def extract_info(self, url, download=True):
                f = d / "x [abc].m4a"; f.write_bytes(b"data")
                for h in FakeYDL.last_opts["progress_hooks"]:
                    h({"status": "downloading", "downloaded_bytes": 50, "total_bytes": 100})
                return {"id": "abc", "requested_downloads": [{"filepath": str(f)}]}
        p = download_media("u", d, audio_only=True, ydl_cls=Ok, progress=lambda m, f: msgs.append((m, f)))
        self.assertEqual(p.name, "x [abc].m4a"); self.assertEqual(msgs[0][1], 0.5)
        self.assertEqual(FakeYDL.last_opts["format"], "bestaudio/best")
        download_media("u", d, audio_only=False, ydl_cls=Ok)
        self.assertEqual(FakeYDL.last_opts["merge_output_format"], "mp4")

    def test_api_search_caps_at_50_and_parses_duration(self):
        class H:
            calls = []
            def get(self, url, **kw):
                H.calls.append(kw["params"])
                if "search" in url:
                    return Resp(200, {"items": [{"id": {"videoId": "v1"}, "snippet": {"title": "t", "channelTitle": "c", "thumbnails": {"high": {"url": "th"}}}}]})
                return Resp(200, {"items": [{"id": "v1", "contentDetails": {"duration": "PT2M"}}]})
        r = search_api("q", "KEY", http=H(), limit=100)
        self.assertEqual(H.calls[0]["maxResults"], 50); self.assertEqual(r[0].duration_text, "2:00")


HAVE_FF = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


@unittest.skipUnless(HAVE_FF, "ffmpeg/ffprobe not installed")
class MediaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PIL import Image
        cls.d = Path(tempfile.mkdtemp())
        sh = lambda *a: subprocess.run(["ffmpeg", "-loglevel", "error", "-y", *a], check=True)
        sh("-f", "lavfi", "-i", "sine=frequency=440:duration=10", str(cls.d / "a.wav"))
        sh("-f", "lavfi", "-i", "testsrc=duration=6:size=320x240:rate=25", "-f", "lavfi", "-i", "sine=duration=6", "-shortest", str(cls.d / "v.mp4"))
        Image.new("RGB", (640, 640), (200, 120, 140)).save(cls.d / "c.jpg")
        (cls.d / "bad.mp3").write_bytes(b"not media" * 40); (cls.d / "empty.mp3").write_bytes(b"")

    def test_probe(self):
        a = probe_media(str(self.d / "a.wav")); self.assertAlmostEqual(a.duration, 10, 1); self.assertFalse(a.has_video)
        v = probe_media(str(self.d / "v.mp4")); self.assertTrue(v.has_video and v.has_audio)

    def test_invalid_media(self):
        for name in ("bad.mp3", "empty.mp3", "c.jpg", "missing.mp3"):
            with self.assertRaises(MediaError, msg=name): probe_media(str(self.d / name))

    def test_missing_ffprobe(self):
        orig = media.find_tool; media.find_tool = lambda n: None
        try:
            with self.assertRaises(MediaError) as cm: probe_media(str(self.d / "a.wav"))
            self.assertIn("FFprobe", str(cm.exception))
            with self.assertRaises(MediaError) as cm: run_export(mode=MODE_COVER, info=probe_media(str(self.d / "a.wav"), ffprobe=shutil.which("ffprobe")),
                                                               cover=str(self.d / "c.jpg"), start=0, end=1, output=self.d / "x.mp4")
            self.assertIn("FFmpeg", str(cm.exception))
        finally:
            media.find_tool = orig

    def test_cover_export_correct_length_and_square(self):
        info = probe_media(str(self.d / "a.wav")); prog = []
        out = run_export(mode=MODE_COVER, info=info, cover=str(self.d / "c.jpg"), start=2.5, end=6.0,
                         output=self.d / "o1.mp4", progress=prog.append)
        o = probe_media(str(out))
        self.assertAlmostEqual(o.duration, 3.5, delta=0.15); self.assertEqual((o.width, o.height), (1080, 1080))
        self.assertTrue(o.has_audio); self.assertTrue(prog and prog[-1] == 1.0)
        self.assertFalse((self.d / "o1.partial.mp4").exists())

    def test_video_export_and_audio_only_autoswitch(self):
        v = probe_media(str(self.d / "v.mp4"))
        out = run_export(mode=MODE_VIDEO, info=v, cover=None, start=1, end=4.25, output=self.d / "o2.mp4")
        self.assertAlmostEqual(probe_media(str(out)).duration, 3.25, delta=0.2)
        self.assertEqual((probe_media(str(out)).width), 320)
        a = probe_media(str(self.d / "a.wav"))
        self.assertEqual(plan_export(MODE_VIDEO, a).mode, MODE_COVER); self.assertTrue(plan_export(MODE_VIDEO, a).notice)

    def test_export_validation_and_failure_cleanup(self):
        a = probe_media(str(self.d / "a.wav"))
        for s, e in ((5, 5), (6, 2), (-1, 3), (0, 99)):
            with self.assertRaises(MediaError): run_export(mode=MODE_COVER, info=a, cover=str(self.d / "c.jpg"), start=s, end=e, output=self.d / "bad.mp4")
        with self.assertRaises(MediaError): run_export(mode=MODE_COVER, info=a, cover=None, start=0, end=1, output=self.d / "bad.mp4")
        with self.assertRaises(MediaError) as cm:   # unreadable cover -> ffmpeg fails -> clean error, no leftovers
            run_export(mode=MODE_COVER, info=a, cover=str(self.d / "bad.mp3"), start=0, end=1, output=self.d / "bad.mp4")
        self.assertIn("FFmpeg", str(cm.exception))
        self.assertFalse((self.d / "bad.mp4").exists()); self.assertFalse((self.d / "bad.partial.mp4").exists())

    def test_preview_command_and_missing_ffplay(self):
        cmd = build_preview_command("ffplay", "f.mp3", 1.5, 2.25)
        self.assertIn("-ss", cmd); self.assertEqual(cmd[cmd.index("-ss") + 1], "1.500"); self.assertEqual(cmd[cmd.index("-t") + 1], "2.250")
        orig = media.find_tool; media.find_tool = lambda n: None
        try:
            with self.assertRaises(MediaError) as cm: start_preview(str(self.d / "a.wav"), 0, 1)
            self.assertIn("ffplay", str(cm.exception))
        finally:
            media.find_tool = orig


class FilenameTests(unittest.TestCase):
    def test_safe_filename(self):
        self.assertNotRegex(safe_filename('a:b/c\\d|e?f*g"h<i>'), r'[<>:"/\\|?*]')
        self.assertEqual(safe_filename("CON"), "_CON"); self.assertEqual(safe_filename("  ..  "), "BLUMOTEL_Clip")
        self.assertLessEqual(len(safe_filename("x" * 500)), 150)


if __name__ == "__main__":
    unittest.main()
