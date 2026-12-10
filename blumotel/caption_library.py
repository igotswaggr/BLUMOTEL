"""The caption library: every caption you export, kept inside BLUMOTEL (no more captions.txt).

Stored as ``captions.json`` in BLUMOTEL's own data folder. Writes are atomic (temp file + replace) so a crash
can never leave a half-written library. Re-exporting a song moves its caption to the top instead of adding a
duplicate. Old ``captions.txt`` files from earlier versions can be imported once.
"""
from __future__ import annotations

import json
import os
import tempfile
import time
import unicodedata
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import List, Optional

FILENAME = "captions.json"
MAX_ENTRIES = 5000


def _norm(s: str) -> str:
    return " ".join(unicodedata.normalize("NFC", (s or "").replace("﻿", "")).split())


@dataclass
class CaptionEntry:
    caption: str
    title: str = ""
    artist: str = ""
    year: str = ""
    file: str = ""
    time: float = field(default_factory=time.time)
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])

    @classmethod
    def from_json(cls, d) -> Optional["CaptionEntry"]:
        if not isinstance(d, dict) or not isinstance(d.get("caption"), str) or not _norm(d["caption"]):
            return None
        try:
            return cls(caption=_norm(d["caption"]), title=str(d.get("title") or ""), artist=str(d.get("artist") or ""),
                       year=str(d.get("year") or ""), file=str(d.get("file") or ""),
                       time=float(d.get("time") or 0), id=str(d.get("id") or uuid.uuid4().hex[:12]))
        except (TypeError, ValueError):
            return None


class CaptionLibrary:
    def __init__(self, folder: Path):
        self.path = Path(folder) / FILENAME
        self.entries: List[CaptionEntry] = []
        self.load()

    # ------------------------------------------------------------------ storage
    def load(self) -> None:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raw = []
        items = raw.get("captions", []) if isinstance(raw, dict) else raw
        self.entries = [e for e in (CaptionEntry.from_json(d) for d in items or []) if e][:MAX_ENTRIES]

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = json.dumps({"version": 1, "captions": [asdict(e) for e in self.entries]}, ensure_ascii=False, indent=1)
        fd, tmp = tempfile.mkstemp(prefix=".captions-", suffix=".json", dir=str(self.path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(data)
            os.replace(tmp, self.path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    # ------------------------------------------------------------------ editing
    def add(self, caption: str, title: str = "", artist: str = "", year: str = "", file: str = "",
            when: Optional[float] = None) -> CaptionEntry:
        """Add a caption (newest first). The same caption again just moves to the top with the new file."""
        cap = _norm(caption)
        if not cap:
            raise ValueError("The caption is empty.")
        old = next((e for e in self.entries if e.caption == cap), None)
        if old is not None:
            self.entries.remove(old)
            old.time = when if when is not None else time.time()
            old.file = file or old.file
            entry = old
        else:
            entry = CaptionEntry(cap, title, artist, year, file, when if when is not None else time.time())
        self.entries.insert(0, entry)
        del self.entries[MAX_ENTRIES:]
        self.save()
        return entry

    def remove(self, entry_id: str) -> bool:
        before = len(self.entries)
        self.entries = [e for e in self.entries if e.id != entry_id]
        if len(self.entries) != before:
            self.save()
            return True
        return False

    def search(self, query: str = "") -> List[CaptionEntry]:
        words = _norm(query).casefold().split()
        if not words:
            return list(self.entries)
        return [e for e in self.entries if all(w in e.caption.casefold() for w in words)]

    def import_txt(self, txt: Path) -> int:
        """Bring in the lines of an old captions.txt (oldest first in the file). Returns how many were new."""
        try:
            lines = Path(txt).read_text(encoding="utf-8-sig").splitlines()
        except (OSError, UnicodeDecodeError):
            return 0
        have = {e.caption for e in self.entries}
        try:
            stamp = Path(txt).stat().st_mtime
        except OSError:
            stamp = time.time()
        new = []
        for i, line in enumerate(lines):
            cap = _norm(line)
            if cap and cap not in have:
                have.add(cap)
                new.append(CaptionEntry(cap, time=stamp - (len(lines) - i)))     # keep the file's order
        if new:
            self.entries = sorted(self.entries + new, key=lambda e: e.time, reverse=True)[:MAX_ENTRIES]
            self.save()
        return len(new)

    def __len__(self) -> int:
        return len(self.entries)
