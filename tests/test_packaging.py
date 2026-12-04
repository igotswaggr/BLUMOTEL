import re, unittest
from pathlib import Path
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
read = lambda n: (ROOT / n).read_text(encoding="utf-8")


class PackagingTests(unittest.TestCase):
    def test_spec_is_windowed_with_icon_and_assets(self):
        spec = read("BLUMOTEL.spec")
        self.assertRegex(spec, r"console\s*=\s*False")
        self.assertRegex(spec, r'icon\s*=\s*"assets/icon\.ico"')
        self.assertIn('("assets", "assets")', spec)
        self.assertIn("yt_dlp", spec)
        self.assertTrue((ROOT / "assets" / "icon.ico").is_file())

    def test_build_script_uses_spec(self):
        bat = read("build_windows.bat")
        self.assertIn("PyInstaller", bat); self.assertIn("BLUMOTEL.spec", bat)

    def test_normal_launcher_windowless_and_debug_launcher_present(self):
        run = read("BLUMOTEL.bat")
        self.assertRegex(run, r"pythonw\.exe\" \"%[A-Z]+%\\?launch\.py"); self.assertNotRegex(run, r"(?m)^\s*py -3 ")
        self.assertTrue((ROOT / "run_blumotel_debug.bat").is_file())

    def test_all_required_files_exist(self):
        for n in ("requirements.txt", "BLUMOTEL.bat", "BLUMOTEL.command", "launch.py", "update.json", "build_windows.bat", "README.md", "blumotel_app.py",
                  "assets/logo_black.png", "assets/logo_white.png", "assets/icon.png", "assets/icon.ico", ".env.example"):
            self.assertTrue((ROOT / n).is_file(), n)

    def test_requirements_declare_versions(self):
        for line in read("requirements.txt").split():
            self.assertRegex(line, r"[<>=]=")
        self.assertIn("yt-dlp", read("requirements.txt"))

    def test_icon_has_multiple_sizes_and_is_not_blank(self):
        with Image.open(ROOT / "assets" / "icon.ico") as ico:
            self.assertIn((256, 256), ico.info["sizes"]); self.assertIn((16, 16), ico.info["sizes"])
        with Image.open(ROOT / "assets" / "logo_black.png") as im:
            self.assertEqual(im.size, (1024, 1024))                                   # the redesigned B mark

    def test_fonts_bundled_and_loadable(self):
        from PIL import ImageFont
        for n, fam in (("Exo-Black.ttf", "Exo"), ("NotoSansWancho-Regular.ttf", "Noto Sans Wancho")):
            p = ROOT / "assets" / "fonts" / n
            self.assertTrue(p.is_file(), n)
            self.assertEqual(ImageFont.truetype(str(p), 20).getname()[0], fam)
        from blumotel import fonts
        names = [Path(x).name for x in fonts.font_paths()]
        self.assertEqual(names[:2], ["Exo-Black.ttf", "NotoSansWancho-Regular.ttf"])
        self.assertTrue(all(Path(x).is_file() for x in fonts.font_paths()))

    def test_no_credentials_file_is_shipped_in_the_project(self):
        for name in (".env", "_env"):
            self.assertFalse((ROOT / name).exists(), f"{name} must not be bundled; the installer copies the user's own file")

    def test_no_secrets_in_source(self):
        for p in list((ROOT / "blumotel").glob("*.py")) + [ROOT / "blumotel_app.py"]:
            self.assertNotRegex(p.read_text(encoding="utf-8"), r"(?i)client_secret\s*=\s*[\"'][A-Za-z0-9]{16,}")


if __name__ == "__main__":
    unittest.main()
