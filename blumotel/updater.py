"""Auto-update from GitHub: every launch checks the repository's branch and installs the newest version.

How it works
* ``update.json`` (next to blumotel_app.py) names the repository, e.g. {"repo": "yourname/BLUMOTEL", "branch": "main"}.
* The latest commit id of that branch is read from the GitHub API (one small request, a few seconds' timeout).
* If it differs from the installed one (``.blumotel_version``), the source ZIP of that commit is downloaded and its
  files are copied over the installed ones. Files that were part of the previous version but no longer exist are
  removed (tracked in ``.blumotel_manifest.json``). Your ``.env``, the Python environment (``.venv``), FFmpeg
  binaries you put in ``ffmpeg/`` and everything outside the app folder (settings, downloads, exports) are never touched.
* If ``requirements.txt`` changed, the caller re-installs the Python packages.

Offline, rate-limited or misconfigured? The check simply fails quietly and the installed version starts.
Only the Python standard library is used, so this works before the app's own packages are installed.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import tempfile
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Callable, Dict, Optional

CONFIG_FILE = "update.json"
VERSION_FILE = ".blumotel_version"
MANIFEST_FILE = ".blumotel_manifest.json"
UPDATED_NOTE = ".blumotel_updated"            # read once by the app to say "Updated to ..."
PLACEHOLDER = "YOUR-GITHUB-USERNAME"
USER_AGENT = "BLUMOTEL-updater"

# Never overwritten or deleted by an update (top-level names / prefixes, POSIX style).
PROTECTED = (".env", "_env", ".venv", "venv", ".git", VERSION_FILE, MANIFEST_FILE, UPDATED_NOTE, "ffmpeg/")
# Repository files that are not needed in an installed copy.
SKIP = ("tests/", ".github/", "installer/", "tools/", ".gitignore", ".gitattributes")


class UpdateError(Exception):
    pass


@dataclass
class UpdateResult:
    status: str                       # "updated" | "up-to-date" | "disabled" | "error"
    version: str = ""
    message: str = ""
    deps_changed: bool = False


# --------------------------------------------------------------------------------------------- config
def read_config(app_dir: Path) -> Dict[str, str]:
    try:
        data = json.loads((Path(app_dir) / CONFIG_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def repo_from_config(cfg: Dict[str, str]) -> Optional[str]:
    repo = str(cfg.get("repo", "")).strip().strip("/")
    if cfg.get("enabled", True) is False or not repo or PLACEHOLDER in repo or repo.count("/") != 1:
        return None
    return repo


def installed_version(app_dir: Path) -> str:
    try:
        return (Path(app_dir) / VERSION_FILE).read_text(encoding="utf-8").strip()
    except OSError:
        return ""


# -------------------------------------------------------------------------------------------- network
def _get(url: str, timeout: float, accept: str = "*/*") -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": accept})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise UpdateError("The GitHub repository was not found (check update.json, and that the repo is public).") from exc
        if exc.code in (403, 429):
            raise UpdateError("GitHub is rate-limiting update checks right now; will try again next launch.") from exc
        raise UpdateError(f"GitHub answered {exc.code}.") from exc
    except (urllib.error.URLError, OSError, TimeoutError) as exc:
        raise UpdateError(f"Could not reach GitHub ({exc}).") from exc


def latest_version(repo: str, branch: str = "main", timeout: float = 6, fetch=_get) -> str:
    """Commit id of the newest version on GitHub."""
    sha = fetch(f"https://api.github.com/repos/{repo}/commits/{branch}", timeout,
                "application/vnd.github.sha").decode("ascii", "replace").strip()
    if len(sha) < 7 or not all(c in "0123456789abcdef" for c in sha.lower()):
        raise UpdateError("GitHub returned an unexpected answer for the latest version.")
    return sha


def download_zip(repo: str, sha: str, timeout: float = 60, fetch=_get) -> bytes:
    return fetch(f"https://codeload.github.com/{repo}/zip/{sha}", timeout)


# ------------------------------------------------------------------------------------------ apply zip
def _skip(rel: str) -> bool:
    return any(rel == p.rstrip("/") or rel.startswith(p) for p in PROTECTED + SKIP)


def _file_hash(path: Path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return ""


def zip_members(data: bytes) -> Dict[str, bytes]:
    """{relative posix path: bytes} for every file in a GitHub source ZIP (its single top folder stripped)."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise UpdateError("The downloaded update was not a valid ZIP file.") from exc
    out: Dict[str, bytes] = {}
    for info in zf.infolist():
        if info.is_dir():
            continue
        parts = PurePosixPath(info.filename).parts
        if len(parts) < 2:
            continue
        rel = str(PurePosixPath(*parts[1:]))
        if rel.startswith("/") or ".." in PurePosixPath(rel).parts:      # never write outside the app folder
            continue
        if _skip(rel):
            continue
        out[rel] = zf.read(info)
        mode = (info.external_attr >> 16) & 0o777
        if mode & 0o111:
            out[rel + "\0x"] = b""                                         # remember the executable bit
    if "blumotel_app.py" not in out:
        raise UpdateError("The downloaded update does not look like BLUMOTEL (blumotel_app.py missing).")
    return out


def apply_files(app_dir: Path, files: Dict[str, bytes]) -> bool:
    """Write the new version into ``app_dir``. Returns True if requirements.txt changed."""
    app_dir = Path(app_dir)
    old_req = _file_hash(app_dir / "requirements.txt")
    execs = {k[:-2] for k in files if k.endswith("\0x")}
    new = {k: v for k, v in files.items() if not k.endswith("\0x")}
    # stage everything first, so a failure half-way (disk full...) never leaves a broken mix of versions
    stage = Path(tempfile.mkdtemp(prefix=".update-", dir=app_dir))
    try:
        for rel, data in new.items():
            dst = stage / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(data)
            if rel in execs and os.name != "nt":
                dst.chmod(0o755)
        for rel, data in new.items():
            target = app_dir / rel
            try:
                if target.is_file() and target.read_bytes() == data:
                    continue                      # unchanged: don't touch it (an open BLUMOTEL locks its fonts)
            except OSError:
                pass
            target.parent.mkdir(parents=True, exist_ok=True)
            os.replace(stage / rel, target)
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    # remove files that belonged to the previous version but are gone now
    try:
        old_list = json.loads((app_dir / MANIFEST_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        old_list = []
    for rel in old_list:
        if rel not in new and not _skip(rel):
            try:
                (app_dir / rel).unlink()
            except OSError:
                pass
    (app_dir / MANIFEST_FILE).write_text(json.dumps(sorted(new), indent=0), encoding="utf-8")
    return _file_hash(app_dir / "requirements.txt") != old_req


# ----------------------------------------------------------------------------------------------- main
def check_and_update(app_dir: Path, fetch=_get, progress: Optional[Callable[[str], None]] = None) -> UpdateResult:
    """Bring ``app_dir`` up to date with GitHub. Never raises: problems come back as status "error"."""
    app_dir = Path(app_dir)
    say = progress or (lambda m: None)
    cfg = read_config(app_dir)
    repo = repo_from_config(cfg)
    if not repo:
        return UpdateResult("disabled", installed_version(app_dir), "Auto-update is off (set your repo in update.json).")
    branch = str(cfg.get("branch") or "main")
    try:
        say("Checking for updates...")
        latest = latest_version(repo, branch, fetch=fetch)
        current = installed_version(app_dir)
        if current == latest:
            return UpdateResult("up-to-date", latest)
        say("Downloading the new version...")
        files = zip_members(download_zip(repo, latest, fetch=fetch))
        say("Installing the new version...")
        deps = apply_files(app_dir, files)
        (app_dir / VERSION_FILE).write_text(latest, encoding="utf-8")
        if current:                                        # first install is not announced as an "update"
            (app_dir / UPDATED_NOTE).write_text(latest[:7], encoding="utf-8")
        return UpdateResult("updated", latest, f"Updated to version {latest[:7]}.", deps)
    except UpdateError as exc:
        return UpdateResult("error", installed_version(app_dir), str(exc))
    except Exception as exc:                               # never stop BLUMOTEL from starting
        return UpdateResult("error", installed_version(app_dir), f"Update failed: {exc}")


def take_update_note(app_dir: Path) -> Optional[str]:
    """Short version id if the last launch installed an update (shown once in the status bar), else None."""
    p = Path(app_dir) / UPDATED_NOTE
    try:
        note = p.read_text(encoding="utf-8").strip()
        p.unlink()
        return note or None
    except OSError:
        return None


def newer_version_available(app_dir: Path, fetch=_get) -> Optional[str]:
    """Background check while the app is open: newest version id if it differs from the installed one."""
    repo = repo_from_config(read_config(app_dir))
    current = installed_version(app_dir)
    if not repo or not current:
        return None
    try:
        latest = latest_version(repo, str(read_config(app_dir).get("branch") or "main"), fetch=fetch)
    except Exception:
        return None
    return latest if latest != current else None


def check_now(app_dir: Path, fetch=_get):
    """For the "Check for updates" button: (state, detail).

    state: "newer" (detail = newest version id), "current", "disabled" (no repo set up / not installed from
    GitHub), or "error" (detail = what went wrong, e.g. no internet)."""
    repo = repo_from_config(read_config(app_dir))
    if not repo:
        return "disabled", "Updates are not set up for this copy (update.json)."
    current = installed_version(app_dir)
    try:
        latest = latest_version(repo, str(read_config(app_dir).get("branch") or "main"), fetch=fetch)
    except Exception as exc:  # noqa: BLE001
        return "error", str(exc)
    if latest == current:
        return "current", latest
    return "newer", latest


if __name__ == "__main__":                                  # python -m blumotel.updater [app_dir]
    import sys
    here = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
    r = check_and_update(here, progress=print)
    print(json.dumps(r.__dict__))
    sys.exit(0 if r.status in ("updated", "up-to-date", "disabled") else 1)
