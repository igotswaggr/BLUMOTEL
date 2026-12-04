"""Clip range model behind the start/end sliders.

Times are stored as integer milliseconds so repeated fine adjustments never drift.
Invariant after every operation:  0 <= start < end <= duration  (once a duration is known).
"""
from __future__ import annotations

from typing import Optional

MIN_CLIP_MS = 1                      # smallest allowed clip length
FINE_STEPS_MS = (1000, 100, 10, 1)   # 1 s, 0.1 s, 0.01 s, 0.001 s


def to_ms(seconds: float) -> int:
    return int(round(float(seconds) * 1000))


def format_time(ms: int) -> str:
    """HH:MM:SS.mmm"""
    ms = max(0, int(ms))
    s, milli = divmod(ms, 1000)
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{sec:02d}.{milli:03d}"


def parse_time(text: str) -> int:
    """Parse 'SS', 'MM:SS(.mmm)' or 'HH:MM:SS(.mmm)' into milliseconds (used for tests/tools)."""
    parts = text.strip().split(":")
    try:
        nums = [float(p) for p in parts]
    except ValueError:
        raise ValueError(f"Invalid time: {text!r}")
    if not 1 <= len(nums) <= 3 or any(n < 0 for n in nums):
        raise ValueError(f"Invalid time: {text!r}")
    total = 0.0
    for n in nums:
        total = total * 60 + n
    return to_ms(total)


class ClipRange:
    def __init__(self) -> None:
        self.duration_ms: Optional[int] = None
        self.start_ms = 0
        self.end_ms = 0

    # ------------------------------------------------------------------ loading
    def set_duration(self, seconds: Optional[float]) -> None:
        """New media loaded: start=0, end=duration (spec default)."""
        if seconds is None or seconds <= 0:
            self.duration_ms = None
            self.start_ms = self.end_ms = 0
            return
        self.duration_ms = max(MIN_CLIP_MS, to_ms(seconds))
        self.start_ms = 0
        self.end_ms = self.duration_ms

    @property
    def has_media(self) -> bool:
        return self.duration_ms is not None

    # ---------------------------------------------------------------- mutations
    def set_start(self, ms: int) -> int:
        if not self.has_media:
            return self.start_ms
        ms = max(0, min(int(ms), self.duration_ms - MIN_CLIP_MS))
        self.start_ms = ms
        if self.end_ms <= ms:                      # pushed past end -> move end safely
            self.end_ms = min(self.duration_ms, ms + max(MIN_CLIP_MS, 1000))
            if self.end_ms <= ms:
                self.end_ms = ms + MIN_CLIP_MS
        return self.start_ms

    def set_end(self, ms: int) -> int:
        if not self.has_media:
            return self.end_ms
        ms = max(MIN_CLIP_MS, min(int(ms), self.duration_ms))
        self.end_ms = ms
        if self.start_ms >= ms:                    # pulled before start -> move start safely
            self.start_ms = max(0, ms - MIN_CLIP_MS)
        return self.end_ms

    def nudge_start(self, delta_ms: int) -> int:
        return self.set_start(self.start_ms + delta_ms)

    def nudge_end(self, delta_ms: int) -> int:
        return self.set_end(self.end_ms + delta_ms)

    # ------------------------------------------------------------------ queries
    @property
    def clip_ms(self) -> int:
        return max(0, self.end_ms - self.start_ms)

    @property
    def start_s(self) -> float:
        return self.start_ms / 1000.0

    @property
    def end_s(self) -> float:
        return self.end_ms / 1000.0

    @property
    def clip_s(self) -> float:
        return self.clip_ms / 1000.0

    def validate(self) -> None:
        if not self.has_media:
            raise ValueError("Load a media file first so the clip range is known.")
        if not (0 <= self.start_ms < self.end_ms <= self.duration_ms):
            raise ValueError("Invalid clip range: start must be before end and inside the media duration.")
