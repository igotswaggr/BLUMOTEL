"""Songs with accents / other alphabets: 'No audio or video was found' bug.

On Windows, text-mode subprocess pipes are decoded with the ANSI code page (cp1252). FFprobe prints titles as UTF-8;
a decode error inside subprocess's reader thread silently left stdout empty, so good downloads were rejected.
This test emulates exactly that Windows behaviour and runs the real FFprobe/FFmpeg on a Unicode-titled file.
"""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HAVE = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))
TITLE = "Ánimo · Café Ýo — 東京の夜 ✨ 사랑해"
_real_run = subprocess.run


def windows_like_run(cmd, **kw):
    text = kw.pop("text", False) or kw.pop("universal_newlines", False)
    enc, errs = kw.pop("encoding", None), kw.pop("errors", None)
    r = _real_run(cmd, **kw)
    if text:
        try:
            out = r.stdout.decode(enc or "cp1252", errs or "strict")
        except UnicodeDecodeError:
            out = None                                    # CPython's Windows reader thread leaves no output
        r = subprocess.CompletedProcess(r.args, r.returncode, out, r.stderr)
    return r


@unittest.skipUnless(HAVE, "needs ffmpeg/ffprobe")
class UnicodeTitleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp())
        cls.src = cls.dir / "Ánimo Café — 東京の夜 사랑해 [abc123].mp4"
        _real_run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "color=red:s=160x90:d=2:r=25",
                   "-f", "lavfi", "-i", "sine=d=2", "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                   "-metadata", f"title={TITLE}", str(cls.src)], check=True)

    def test_probe_reads_unicode_titled_file_with_windows_decoding(self):
        from blumotel.media import probe_media
        with mock.patch("subprocess.run", windows_like_run):
            info = probe_media(str(self.src))
        self.assertTrue(info.has_video and info.has_audio)
        self.assertAlmostEqual(info.duration, 2.0, delta=0.1)

    def test_export_and_caption_with_unicode_names(self):
        from blumotel.captions import append_caption
        from blumotel.media import MODE_VIDEO, probe_media, run_export, safe_filename
        with mock.patch("subprocess.run", windows_like_run):
            info = probe_media(str(self.src))
            out = self.dir / "out" / (safe_filename("Ánimo Café - 東京の夜 사랑해 (2024)") + ".mp4")
            out.parent.mkdir(exist_ok=True)
            res = run_export(mode=MODE_VIDEO, info=info, cover=None, start=0.2, end=1.2, output=out)
            self.assertAlmostEqual(probe_media(str(res)).duration, 1.0, delta=0.15)
        self.assertIn("東京の夜", res.name)
        append_caption(out.parent, "Ánimo Café - 東京の夜 사랑해 (2024) ★")
        self.assertIn("사랑해", (out.parent / "captions.txt").read_text(encoding="utf-8"))

    def test_empty_ffprobe_output_is_not_reported_as_no_audio(self):
        from blumotel.media import MediaError, probe_media
        empty = lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, b"", b"")
        with mock.patch("subprocess.run", empty):
            with self.assertRaises(MediaError) as cm:
                probe_media(str(self.src))
        self.assertNotIn("No audio or video", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
