"""Auto-update from GitHub: real ZIPs in GitHub's 'source code' layout, a fake GitHub API, and a real local HTTP
server for the network layer. Checks that updates apply, protected files survive and failures never block startup."""
import http.server
import io
import json
import os
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from blumotel import updater

SHA1, SHA2 = "a" * 40, "b" * 40


def github_zip(files, sha, repo="me/BLUMOTEL", exe=()):
    """ZIP like codeload.github.com: everything inside one top folder '<repo>-<sha>/'."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        top = f"{repo.split('/')[1]}-{sha}/"
        z.writestr(zipfile.ZipInfo(top), b"")
        for name, data in files.items():
            info = zipfile.ZipInfo(top + name)
            info.external_attr = ((0o755 if name in exe else 0o644) << 16)
            z.writestr(info, data)
    return buf.getvalue()


class FakeGitHub:
    def __init__(self, sha, zips):
        self.sha, self.zips, self.calls = sha, zips, []

    def __call__(self, url, timeout, accept="*/*"):
        self.calls.append(url)
        if "api.github.com" in url:
            return self.sha.encode()
        for sha, data in self.zips.items():
            if url.endswith(sha):
                return data
        raise updater.UpdateError("not found")


V1 = {"blumotel_app.py": b"print('v1')", "launch.py": b"v1", "requirements.txt": b"requests>=2\n",
      "old_module.py": b"gone in v2", "BLUMOTEL.command": b"#!/bin/bash\n", "tests/test_x.py": b"t",
      "update.json": json.dumps({"repo": "me/BLUMOTEL", "branch": "main"}).encode()}
V2 = {"blumotel_app.py": b"print('v2')", "launch.py": b"v2", "requirements.txt": b"requests>=2\nPillow>=10\n",
      "blumotel/new.py": b"new", "BLUMOTEL.command": b"#!/bin/bash\necho 2\n",
      "update.json": V1["update.json"], ".env": b"SPOTIFY_CLIENT_SECRET=from-repo-should-never-land"}


class UpdaterTests(unittest.TestCase):
    def setUp(self):
        self.app = Path(tempfile.mkdtemp())
        (self.app / "update.json").write_text(json.dumps({"repo": "me/BLUMOTEL", "branch": "main"}), encoding="utf-8")
        (self.app / ".env").write_text("SPOTIFY_CLIENT_SECRET=mine", encoding="utf-8")
        (self.app / ".venv").mkdir(); (self.app / ".venv" / "keep").write_text("venv")
        (self.app / "ffmpeg").mkdir(); (self.app / "ffmpeg" / "ffmpeg.exe").write_bytes(b"MZ")

    def test_disabled_until_a_repo_is_set(self):
        (self.app / "update.json").write_text(json.dumps({"repo": "YOUR-GITHUB-USERNAME/BLUMOTEL"}), encoding="utf-8")
        gh = FakeGitHub(SHA1, {})
        r = updater.check_and_update(self.app, fetch=gh)
        self.assertEqual(r.status, "disabled"); self.assertEqual(gh.calls, [])

    def test_first_install_then_update_then_up_to_date(self):
        gh = FakeGitHub(SHA1, {SHA1: github_zip(V1, SHA1, exe=("BLUMOTEL.command",))})
        r = updater.check_and_update(self.app, fetch=gh)
        self.assertEqual(r.status, "updated")
        self.assertEqual((self.app / "blumotel_app.py").read_bytes(), b"print('v1')")
        self.assertFalse((self.app / "tests").exists())                                 # repo-only files not installed
        self.assertEqual(updater.installed_version(self.app), SHA1)
        self.assertIsNone(updater.take_update_note(self.app))                             # first install isn't "updated"
        if os.name != "nt":
            self.assertTrue(os.access(self.app / "BLUMOTEL.command", os.X_OK))            # executable bit kept

        gh = FakeGitHub(SHA2, {SHA2: github_zip(V2, SHA2)})                               # you push a new version
        r = updater.check_and_update(self.app, fetch=gh)
        self.assertEqual(r.status, "updated"); self.assertTrue(r.deps_changed)            # requirements.txt changed
        self.assertEqual((self.app / "blumotel_app.py").read_bytes(), b"print('v2')")
        self.assertTrue((self.app / "blumotel" / "new.py").is_file())
        self.assertFalse((self.app / "old_module.py").exists())                           # removed upstream -> removed
        self.assertEqual((self.app / ".env").read_text(), "SPOTIFY_CLIENT_SECRET=mine")    # never overwritten
        self.assertTrue((self.app / ".venv" / "keep").is_file())
        self.assertEqual((self.app / "ffmpeg" / "ffmpeg.exe").read_bytes(), b"MZ")
        self.assertEqual(updater.take_update_note(self.app), SHA2[:7])                    # status bar says it once
        self.assertIsNone(updater.take_update_note(self.app))

        gh = FakeGitHub(SHA2, {})
        r = updater.check_and_update(self.app, fetch=gh)
        self.assertEqual(r.status, "up-to-date"); self.assertEqual(len(gh.calls), 1)       # just the tiny version check

    def test_same_requirements_do_not_trigger_pip(self):
        updater.check_and_update(self.app, fetch=FakeGitHub(SHA1, {SHA1: github_zip(V1, SHA1)}))
        v1b = dict(V1, **{"blumotel_app.py": b"print('v1b')"})
        r = updater.check_and_update(self.app, fetch=FakeGitHub(SHA2, {SHA2: github_zip(v1b, SHA2)}))
        self.assertEqual(r.status, "updated"); self.assertFalse(r.deps_changed)

    def test_offline_or_broken_download_never_breaks_the_installed_app(self):
        updater.check_and_update(self.app, fetch=FakeGitHub(SHA1, {SHA1: github_zip(V1, SHA1)}))
        def offline(url, timeout, accept="*/*"):
            raise updater.UpdateError("Could not reach GitHub")
        r = updater.check_and_update(self.app, fetch=offline)
        self.assertEqual(r.status, "error"); self.assertIn("GitHub", r.message)
        r = updater.check_and_update(self.app, fetch=FakeGitHub(SHA2, {SHA2: b"not a zip"}))
        self.assertEqual(r.status, "error")
        r = updater.check_and_update(self.app, fetch=FakeGitHub(SHA2, {SHA2: github_zip({"README.md": b"x"}, SHA2)}))
        self.assertEqual(r.status, "error"); self.assertIn("does not look like BLUMOTEL", r.message)
        self.assertEqual((self.app / "blumotel_app.py").read_bytes(), b"print('v1')")       # untouched
        self.assertEqual(updater.installed_version(self.app), SHA1)

    def test_zip_cannot_write_outside_the_app_folder(self):
        evil = dict(V1, **{"../escape.txt": b"x", "blumotel/../../escape2.txt": b"x"})
        updater.check_and_update(self.app, fetch=FakeGitHub(SHA1, {SHA1: github_zip(evil, SHA1)}))
        self.assertFalse((self.app.parent / "escape.txt").exists())
        self.assertFalse((self.app.parent / "escape2.txt").exists())

    def test_background_check_reports_newer_version(self):
        updater.check_and_update(self.app, fetch=FakeGitHub(SHA1, {SHA1: github_zip(V1, SHA1)}))
        self.assertIsNone(updater.newer_version_available(self.app, fetch=FakeGitHub(SHA1, {})))
        self.assertEqual(updater.newer_version_available(self.app, fetch=FakeGitHub(SHA2, {})), SHA2)


class NetworkLayerTests(unittest.TestCase):
    """The real urllib code against a local server: 200, 404 (wrong/private repo) and 403 (rate limit)."""

    @classmethod
    def setUpClass(cls):
        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                code = {"/ok": 200, "/missing": 404, "/limited": 403}.get(self.path, 500)
                self.send_response(code); self.end_headers()
                if code == 200:
                    self.wfile.write(SHA1.encode())
            def log_message(self, *a):
                pass
        cls.srv = http.server.HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.srv.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown(); cls.srv.server_close()

    def test_status_codes_become_friendly_messages(self):
        with mock.patch.dict(os.environ, {"NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1"}):
            self.assertEqual(updater._get(self.base + "/ok", 5), SHA1.encode())
            with self.assertRaisesRegex(updater.UpdateError, "not found"):
                updater._get(self.base + "/missing", 5)
            with self.assertRaisesRegex(updater.UpdateError, "rate-limiting"):
                updater._get(self.base + "/limited", 5)
        with self.assertRaisesRegex(updater.UpdateError, "Could not reach GitHub"):
            updater._get("http://127.0.0.1:1/nothing", 2)


class LauncherTests(unittest.TestCase):
    def test_restarts_after_update_and_opens_app_otherwise(self):
        import launch
        started, opened = [], []
        fake_app = type("M", (), {"main": staticmethod(lambda: opened.append(1) or 0)})
        with mock.patch.object(launch, "update_with_window",
                               return_value=updater.UpdateResult("updated", SHA2, "", False)), \
             mock.patch.object(launch.subprocess, "Popen", lambda *a, **k: started.append(a[0])), \
             mock.patch.dict("sys.modules", {"blumotel_app": fake_app}), mock.patch.object(launch.sys, "argv", ["launch.py"]):
            self.assertEqual(launch.main(), 0)
        self.assertTrue(started and started[0][-1] == "--no-update"); self.assertEqual(opened, [])
        started.clear()
        with mock.patch.object(launch, "update_with_window",
                               return_value=updater.UpdateResult("error", SHA1, "offline")), \
             mock.patch.object(launch.subprocess, "Popen", lambda *a, **k: started.append(a[0])), \
             mock.patch.dict("sys.modules", {"blumotel_app": fake_app}), mock.patch.object(launch.sys, "argv", ["launch.py"]):
            launch.main()
        self.assertEqual(started, []); self.assertEqual(opened, [1])                         # offline -> just opens


if __name__ == "__main__":
    unittest.main()
