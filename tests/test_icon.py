"""The window/taskbar/Dock icon follows the computer's appearance: white B on a dark taskbar, black B on a light one."""
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from tests import fake_tk
from blumotel.themes import detect_taskbar_dark

ASSETS = Path(__file__).resolve().parents[1] / "assets"


class TaskbarDetectTests(unittest.TestCase):
    def test_reads_taskbar_setting(self):
        self.assertTrue(detect_taskbar_dark(lambda: 0))          # SystemUsesLightTheme = 0 -> dark taskbar
        self.assertFalse(detect_taskbar_dark(lambda: 1))
        self.assertIsNone(detect_taskbar_dark(lambda: (_ for _ in ()).throw(OSError())))

    def test_mac_follows_system_appearance(self):
        class R:  # fake `defaults read -g AppleInterfaceStyle`
            def __init__(self, rc, out): self.returncode, self.stdout = rc, out
        self.assertTrue(detect_taskbar_dark(platform="darwin", runner=lambda *a, **k: R(0, "Dark\n")))
        self.assertFalse(detect_taskbar_dark(platform="darwin", runner=lambda *a, **k: R(1, "")))


class IconAssetTests(unittest.TestCase):
    def test_icon_files_exist_and_have_the_right_ink(self):
        for name, light_ink in (("icon_light", False), ("icon_dark", True)):
            for suffix, size in (("", 256), ("_32", 32), ("_16", 16)):
                im = Image.open(ASSETS / f"{name}{suffix}.png").convert("RGBA")
                self.assertEqual(im.size, (size, size))
                px = [p for p in im.getdata() if p[3] > 200]
                self.assertTrue(px, name + suffix)
                avg = sum(p[0] + p[1] + p[2] for p in px) / (3 * len(px))
                self.assertEqual(avg > 128, light_ink, name + suffix)        # white mark for dark taskbars
                self.assertEqual(im.getpixel((0, 0))[3], 0)                  # transparent background
        ico = Image.open(ASSETS / "icon.ico")
        self.assertIn((16, 16), ico.info["sizes"]); self.assertIn((256, 256), ico.info["sizes"])


class AppIconSwitchTests(unittest.TestCase):
    def setUp(self):
        self._saved = fake_tk.snapshot()
        self.tk = fake_tk.install()
        from blumotel import app as appmod
        from blumotel.config import Preferences
        self.appmod = appmod
        prefs = Preferences(Path(tempfile.mkdtemp())); prefs.update(animations=False)
        self.root = self.tk.Tk()
        self.app = appmod.App(self.root, prefs=prefs, env={}, splash=False)
        self._orig = appmod.detect_taskbar_dark

    def tearDown(self):
        self.appmod.detect_taskbar_dark = self._orig
        fake_tk.restore(self._saved)

    def test_icon_switches_when_the_computer_switches(self):
        a, calls = self.app, []
        a._photos = {}
        orig_files = a.icon_files
        a.icon_files = lambda dark: calls.append(dark) or orig_files(dark)
        self.appmod.detect_taskbar_dark = lambda: True
        a._set_icon(force=True)
        self.assertTrue(a._icon_dark)
        self.appmod.detect_taskbar_dark = lambda: True
        a._poll_system_theme()
        self.assertEqual(calls, [True])                                     # unchanged -> nothing reloaded
        self.appmod.detect_taskbar_dark = lambda: False                     # user turns dark mode off
        a._poll_system_theme()
        self.assertFalse(a._icon_dark)
        self.assertEqual(calls, [True, False])

    def test_windows_uses_bare_mark_mac_uses_tiles(self):
        a = self.app
        if sys.platform == "darwin":
            self.assertEqual(a.icon_files(True), ["tile_dark.png"])
        else:
            self.assertEqual(a.icon_files(True), ["icon_dark.png", "icon_dark_32.png", "icon_dark_16.png"])
            self.assertEqual(a.icon_files(False)[0], "icon_light.png")
        for dark in (True, False):
            for n in a.icon_files(dark):
                self.assertTrue((ASSETS / n).exists(), n)


if __name__ == "__main__":
    unittest.main()
