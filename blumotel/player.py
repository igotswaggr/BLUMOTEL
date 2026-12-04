"""In-app clip player: still frames for scrubbing and a paced, frame-by-frame preview with sound.

No GUI code in here. The app shows the frames; this module only runs FFmpeg and keeps time.

* ``grab_frame`` decodes ONE frame at an exact time (used while you drag the Start/End sliders).
* ``ClipPlayer`` plays start..end: FFmpeg decodes small RGB frames into a pipe, a reader thread keeps the
  newest frame that is due on the wall clock, and audio plays through ``ffplay -nodisp`` (no window) or, on a
  Mac whose FFmpeg has no ffplay, FFmpeg's built-in ``audiotoolbox`` output. With neither, the preview is silent.
"""
from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from typing import List, Optional, Tuple

from .media import MediaError, find_tool

PREVIEW_FPS = 24
DECODE_BOX = (384, 216)          # frames are decoded at most this big (the viewer scales them down)
AUDIO_LEAD = 0.12                # seconds the picture waits so it lines up with the audio device starting


def _flags() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0


def fit_size(src_w: int, src_h: int, box_w: int, box_h: int) -> Tuple[int, int]:
    """Largest even-sized (w, h) with the source aspect ratio that fits inside the box."""
    if src_w <= 0 or src_h <= 0:
        src_w, src_h = 16, 9
    scale = min(box_w / src_w, box_h / src_h)
    w = max(2, int(src_w * scale) // 2 * 2)
    h = max(2, int(src_h * scale) // 2 * 2)
    return w, h


# ------------------------------------------------------------------------------- command builders
def frame_command(ffmpeg: str, source: str, t: float, w: int, h: int) -> List[str]:
    """One exact frame at ``t`` seconds as raw RGB (input seeking is frame accurate when re-encoding)."""
    return [ffmpeg, "-hide_banner", "-loglevel", "error", "-ss", f"{max(0.0, t):.3f}", "-i", source,
            "-frames:v", "1", "-an", "-sn", "-dn", "-vf", f"scale={w}:{h}:flags=bilinear",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]


def video_command(ffmpeg: str, source: str, start: float, duration: float, w: int, h: int,
                  fps: int = PREVIEW_FPS) -> List[str]:
    return [ffmpeg, "-hide_banner", "-loglevel", "error", "-ss", f"{start:.3f}", "-i", source,
            "-t", f"{duration:.3f}", "-an", "-sn", "-dn", "-vf", f"fps={fps},scale={w}:{h}:flags=bilinear",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]


def audio_command(source: str, start: float, duration: float, ffplay: Optional[str] = None,
                  ffmpeg: Optional[str] = None, platform: Optional[str] = None) -> Optional[List[str]]:
    """Command that plays just the audio of start..end with no window, or None if nothing can play sound."""
    plat = platform or sys.platform
    if ffplay:
        return [ffplay, "-hide_banner", "-loglevel", "error", "-nodisp", "-autoexit", "-vn", "-sn",
                "-ss", f"{start:.3f}", "-t", f"{duration:.3f}", source]
    if ffmpeg and plat == "darwin":            # Homebrew's FFmpeg no longer ships ffplay; it can play via Core Audio
        return [ffmpeg, "-hide_banner", "-loglevel", "error", "-re", "-ss", f"{start:.3f}", "-t", f"{duration:.3f}",
                "-i", source, "-vn", "-sn", "-f", "audiotoolbox", "-"]
    return None


# ------------------------------------------------------------------------------------- still frame
def grab_frame(source: str, t: float, w: int, h: int, ffmpeg: Optional[str] = None, timeout: float = 20) -> bytes:
    """Raw RGB bytes (w*h*3) of the frame at ``t``. Near the very end it steps back until a frame exists."""
    ffmpeg = ffmpeg or find_tool("ffmpeg")
    if not ffmpeg:
        raise MediaError("Showing the video needs FFmpeg.")
    need = w * h * 3
    for back in (0.0, 0.1, 0.5, 1.5):
        try:
            out = subprocess.run(frame_command(ffmpeg, source, t - back, w, h), capture_output=True,
                                 timeout=timeout, creationflags=_flags())
        except subprocess.TimeoutExpired as exc:
            raise MediaError("Reading a video frame took too long.") from exc
        except OSError as exc:
            raise MediaError(f"Could not run FFmpeg: {exc}") from exc
        if len(out.stdout) >= need:
            return out.stdout[:need]
        if t - back <= 0:
            break
    raise MediaError("Could not read a video frame at that time.")


# ------------------------------------------------------------------------------------------ player
class ClipPlayer:
    """Plays start..end. Thread-safe getters (``latest``, ``position``) are polled by the UI.

    Lifecycle: ``play(...)`` -> poll ``latest()`` / ``position()`` / ``finished`` -> ``stop()``.
    """

    def __init__(self, popen=subprocess.Popen, clock=time.monotonic):
        self._popen, self._clock = popen, clock
        self._lock = threading.Lock()
        self._procs: List[subprocess.Popen] = []
        self._frame: Optional[Tuple[int, bytes]] = None       # (frame number, rgb bytes)
        self._t0 = 0.0
        self.start = self.duration = 0.0
        self.size: Optional[Tuple[int, int]] = None
        self.playing = False
        self.has_audio_output = False
        self._gen = 0

    # -------------------------------------------------------------------------- control
    def play(self, source: str, start: float, end: float, size: Optional[Tuple[int, int]], has_audio: bool = True,
             ffmpeg: Optional[str] = None, ffplay: Optional[str] = None, platform: Optional[str] = None) -> None:
        """Start playing. ``size`` = decode (w, h) for the picture, or None for audio-only sources."""
        self.stop()
        if end <= start:
            raise MediaError("Invalid clip range: the start must be before the end.")
        ffmpeg = ffmpeg or find_tool("ffmpeg")
        if ffplay is None:
            ffplay = find_tool("ffplay")
        if size and not ffmpeg:
            raise MediaError("Previewing needs FFmpeg.")
        dur = end - start
        with self._lock:
            self._gen += 1
            gen = self._gen
            self.start, self.duration, self.size = start, dur, size
            self._frame = None
            self.has_audio_output = False
        acmd = audio_command(source, start, dur, ffplay=ffplay, ffmpeg=ffmpeg, platform=platform) if has_audio else None
        try:
            if acmd:
                self._spawn(acmd, pipe=False)
                self.has_audio_output = True
            if size:
                vproc = self._spawn(video_command(ffmpeg, source, start, dur, *size), pipe=True)
        except OSError as exc:
            self.stop()
            raise MediaError(f"Could not start the preview: {exc}") from exc
        self._t0 = self._clock() + (AUDIO_LEAD if acmd else 0.0)
        self.playing = True
        if size:
            threading.Thread(target=self._read_frames, args=(vproc, size, gen), daemon=True).start()

    def _spawn(self, cmd, pipe: bool):
        p = self._popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE if pipe else subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL, creationflags=_flags())
        self._procs.append(p)
        return p

    def stop(self) -> None:
        with self._lock:
            self._gen += 1
            procs, self._procs = self._procs, []
        for p in procs:
            try:
                if p.poll() is None:
                    p.kill()
                p.wait(timeout=2)
            except (OSError, subprocess.TimeoutExpired):
                pass
            if p.stdout is not None:
                try:
                    p.stdout.close()
                except (OSError, ValueError):
                    pass
        self.playing = False

    # ---------------------------------------------------------------------------- state
    def elapsed(self) -> float:
        return max(0.0, min(self.duration, self._clock() - self._t0))

    def position(self) -> float:
        """Current time in the source (seconds)."""
        return self.start + self.elapsed()

    @property
    def finished(self) -> bool:
        return self.playing and self._clock() - self._t0 >= self.duration

    def latest(self) -> Optional[Tuple[int, bytes]]:
        with self._lock:
            return self._frame

    # --------------------------------------------------------------------------- reader
    def _read_frames(self, proc, size, gen) -> None:
        need = size[0] * size[1] * 3
        n = 0
        try:
            while True:
                buf = _read_exact(proc.stdout, need)
                if buf is None:
                    return
                due = self._t0 + n / PREVIEW_FPS
                wait = due - self._clock()
                if wait > 0:
                    time.sleep(wait)
                with self._lock:
                    if gen != self._gen:
                        return
                    # frames that are already more than a frame late are skipped (the picture catches up)
                    if self._clock() - due < 1.5 / PREVIEW_FPS or self._frame is None:
                        self._frame = (n, buf)
                n += 1
        except (OSError, ValueError):
            return


def _read_exact(stream, n: int) -> Optional[bytes]:
    chunks, got = [], 0
    while got < n:
        b = stream.read(n - got)
        if not b:
            return None
        chunks.append(b)
        got += len(b)
    return b"".join(chunks)
