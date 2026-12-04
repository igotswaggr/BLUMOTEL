"""Shared captions.txt handling.

Rules
* One caption per line, UTF-8, saved in the chosen output folder.
* Existing bytes are never rewritten - we only append - so older captions cannot be corrupted.
* If the file does not end with a newline we add one first (no blank lines are ever created).
* An exact duplicate of an existing line (after Unicode NFC + trimming) is skipped.
* A short lock file prevents two app instances from interleaving writes.
"""
from __future__ import annotations

import os
import time
import unicodedata
from dataclasses import dataclass
from pathlib import Path

CAPTIONS_FILENAME = "captions.txt"


@dataclass
class AppendResult:
    path: Path
    appended: bool
    reason: str = ""


def _norm(line: str) -> str:
    return unicodedata.normalize("NFC", line.replace("\ufeff", "")).strip()


def _one_line(caption: str) -> str:
    return " ".join(caption.replace("\r", " ").replace("\n", " ").split())


class _Lock:
    def __init__(self, path: Path, timeout: float = 5.0):
        self.path = path.with_name(path.name + ".lock")
        self.timeout = timeout
        self.fd = None

    def __enter__(self):
        deadline = time.monotonic() + self.timeout
        while True:
            try:
                self.fd = os.open(str(self.path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                return self
            except FileExistsError:
                # Stale lock (crashed app)? Remove if older than 30 s.
                try:
                    if time.time() - self.path.stat().st_mtime > 30:
                        self.path.unlink()
                        continue
                except OSError:
                    pass
                if time.monotonic() > deadline:
                    raise OSError("captions.txt is busy (another BLUMOTEL window is writing to it). Try again.")
                time.sleep(0.05)

    def __exit__(self, *exc):
        try:
            if self.fd is not None:
                os.close(self.fd)
            self.path.unlink()
        except OSError:
            pass


def append_caption(folder: Path | str, caption: str, filename: str = CAPTIONS_FILENAME) -> AppendResult:
    """Append ``caption`` as a single line to ``folder/captions.txt``."""
    line = _one_line(caption or "")
    if not line:
        raise ValueError("Caption is empty; nothing to save.")
    folder = Path(folder).expanduser()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / filename
    with _Lock(path):
        existing = b""
        if path.exists():
            existing = path.read_bytes()
            text = existing.decode("utf-8-sig", errors="replace")
            if any(_norm(l) == _norm(line) for l in text.splitlines()):
                return AppendResult(path, False, "This exact caption is already in captions.txt.")
        newline = "\r\n" if b"\r\n" in existing else "\n"
        payload = b""
        if existing and not existing.endswith(b"\n"):
            payload += newline.encode("ascii")
        payload += (line + newline).encode("utf-8")
        with open(path, "ab") as fh:
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())
    return AppendResult(path, True)
