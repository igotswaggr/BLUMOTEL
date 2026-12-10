"""In-app clip player: still frames for scrubbing, and a preview whose picture follows the sound.

No GUI code in here. The app shows the frames; this module runs FFmpeg and keeps time.

Why the picture and the sound stay together
* The clip's audio is first cut to a small WAV file. Playing a WAV starts almost instantly (Windows' own
  ``winsound``, macOS ``afplay``, Linux ``paplay``/``aplay``), unlike launching a media player, which used to
  make the sound start noticeably after the picture.
* The video decoder starts first and a few frames are buffered *before* the sound is started.
* The moment the sound is started is the clock. Each frame is shown when ``clock - t0`` reaches its time, so the
  picture follows the audio; late frames are skipped instead of drifting.
* ``offset_ms`` (Settings > Sound sync) nudges the picture if a particular computer's speakers are slower.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections import deque
from pathlib import Path
from typing import Callable, Deque, List, Optional, Tuple

from .media import MediaError, find_tool

PREVIEW_FPS = 24
DECODE_BOX = (640, 360)          # frames are decoded at most this big (the monitor scales them)
PREBUFFER = 4                    # frames decoded before the sound starts
MAX_BUFFER = 36                  # frames kept ahead (about 1.5 s)
# How long after "start" each player's sound really comes out of the speakers (seconds).
LATENCY = {"winsound": 0.045, "afplay": 0.11, "paplay": 0.09, "aplay": 0.05, "ffplay": 0.28, "none": 0.0}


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
def frame_command(ffmpeg: str, source: str, t: float, w: int, h: int, fast: bool = False) -> List[str]:
    """One frame at ``t`` seconds as raw RGB. Exact by default; ``fast`` takes the nearest keyframe (filmstrip)."""
    pre = ["-noaccurate_seek"] if fast else []
    return [ffmpeg, "-hide_banner", "-loglevel", "error", *pre, "-ss", f"{max(0.0, t):.3f}", "-i", source,
            "-frames:v", "1", "-an", "-sn", "-dn", "-vf", f"scale={w}:{h}:flags=bilinear",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]


def video_command(ffmpeg: str, source: str, start: float, duration: float, w: int, h: int,
                  fps: int = PREVIEW_FPS) -> List[str]:
    return [ffmpeg, "-hide_banner", "-loglevel", "error", "-ss", f"{start:.3f}", "-i", source,
            "-t", f"{duration:.3f}", "-an", "-sn", "-dn", "-vf", f"fps={fps},scale={w}:{h}:flags=bilinear",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]


def wav_command(ffmpeg: str, source: str, start: float, duration: float, out: str) -> List[str]:
    """Cut start..end of the audio to a plain 16-bit WAV (sample-accurate: FFmpeg decodes up to ``start``)."""
    return [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{start:.3f}", "-i", source,
            "-t", f"{duration:.3f}", "-vn", "-sn", "-dn", "-ac", "2", "-ar", "44100", "-c:a", "pcm_s16le", out]


# ------------------------------------------------------------------------------------- audio out
class AudioOut:
    """Plays a WAV file without a window. ``name`` picks the latency estimate."""

    def __init__(self, name: str, start: Callable[[str], object], stop: Callable[[object], None]):
        self.name, self._start, self._stop = name, start, stop
        self._handle = None

    @property
    def latency(self) -> float:
        return LATENCY.get(self.name, 0.1)

    def play(self, wav: str) -> None:
        self._handle = self._start(wav)

    def stop(self) -> None:
        h, self._handle = self._handle, None
        if h is not None or self.name == "winsound":
            try:
                self._stop(h)
            except Exception:
                pass


def pick_audio_out(platform: Optional[str] = None, popen=subprocess.Popen, which=shutil.which,
                   winsound_mod=None) -> Optional[AudioOut]:
    """The quickest way this computer can play a WAV, or None (then previews are silent)."""
    plat = platform or sys.platform
    if plat == "win32":
        ws = winsound_mod
        if ws is None:
            try:
                import winsound as ws  # type: ignore
            except ImportError:
                ws = None
        if ws is not None:
            return AudioOut("winsound",
                            lambda p: ws.PlaySound(p, ws.SND_FILENAME | ws.SND_ASYNC | ws.SND_NODEFAULT) or True,
                            lambda h: ws.PlaySound(None, 0))

    def proc_out(name, cmd):
        def start(p):
            return popen(cmd + [p], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, creationflags=_flags())

        def stop(h):
            if h is not None and h.poll() is None:
                h.kill()
            if h is not None:
                h.wait(timeout=2)
        return AudioOut(name, start, stop)

    if plat == "darwin" and which("afplay"):
        return proc_out("afplay", [which("afplay")])
    for name in ("paplay", "aplay"):
        if which(name):
            return proc_out(name, [which(name)] + (["-q"] if name == "aplay" else []))
    ffplay = find_tool("ffplay")
    if ffplay:
        return proc_out("ffplay", [ffplay, "-hide_banner", "-loglevel", "error", "-nodisp", "-autoexit"])
    return None


# ------------------------------------------------------------------------------------- still frame
def grab_frame(source: str, t: float, w: int, h: int, ffmpeg: Optional[str] = None, timeout: float = 20,
               fast: bool = False) -> bytes:
    """Raw RGB bytes (w*h*3) of the frame at ``t``. Near the very end it steps back until a frame exists."""
    ffmpeg = ffmpeg or find_tool("ffmpeg")
    if not ffmpeg:
        raise MediaError("Showing the video needs FFmpeg.")
    need = w * h * 3
    for back in (0.0, 0.1, 0.5, 1.5):
        try:
            out = subprocess.run(frame_command(ffmpeg, source, t - back, w, h, fast), capture_output=True,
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
LOADING, PLAYING, IDLE = "loading", "playing", "idle"


class ClipPlayer:
    """Plays start..end. ``latest()``, ``position()``, ``finished`` and ``state`` are polled by the UI.

    Lifecycle: ``play(...)`` -> (state "loading" while the sound file and first frames are prepared)
    -> "playing" -> ``stop()``. ``on_error(exc)`` is called (from a worker thread) if preparing fails.
    """

    def __init__(self, popen=subprocess.Popen, clock=time.monotonic, audio_out=None, run=subprocess.run,
                 tmpdir: Optional[str] = None):
        self._popen, self._clock, self._run = popen, clock, run
        self._audio_factory = audio_out
        self._audio: Optional[AudioOut] = None
        self._lock = threading.Lock()
        self._procs: List[subprocess.Popen] = []
        self._frames: Deque[Tuple[int, bytes]] = deque()
        self._shown: Optional[Tuple[int, bytes]] = None
        self._eof = False
        self._t0 = 0.0
        self.start = self.duration = 0.0
        self.size: Optional[Tuple[int, int]] = None
        self.state = IDLE
        self.has_audio_output = False
        self.offset_ms = 0
        self.error: Optional[Exception] = None
        self._gen = 0
        self._tmp = Path(tmpdir or tempfile.gettempdir())
        self._wav: Optional[Path] = None

    @property
    def playing(self) -> bool:
        return self.state != IDLE

    # -------------------------------------------------------------------------- control
    def play(self, source: str, start: float, end: float, size: Optional[Tuple[int, int]], has_audio: bool = True,
             ffmpeg: Optional[str] = None, wait: bool = False) -> None:
        """Start the preview. ``size`` = decode (w, h) for the picture, or None for audio-only sources.
        Preparing happens on a worker thread (``wait=True`` runs it here, for tests)."""
        self.stop()
        if end <= start:
            raise MediaError("Invalid clip range: the start must be before the end.")
        ffmpeg = ffmpeg or find_tool("ffmpeg")
        if not ffmpeg:
            raise MediaError("Previewing needs FFmpeg.")
        with self._lock:
            self._gen += 1
            gen = self._gen
            self.start, self.duration, self.size = start, end - start, size
            self._frames.clear()
            self._shown = None
            self._eof = False
            self.error = None
            self.state = LOADING
        args = (gen, source, ffmpeg, has_audio)
        if wait:
            self._prepare(*args)
        else:
            threading.Thread(target=self._prepare, args=args, daemon=True).start()

    def _prepare(self, gen, source, ffmpeg, has_audio):
        try:
            wav = None
            if has_audio:
                if self._audio is None:
                    self._audio = (self._audio_factory or pick_audio_out)()
                if self._audio is not None:
                    wav = self._tmp / f"blumotel_preview_{os.getpid()}_{gen}.wav"
                    res = self._run(wav_command(ffmpeg, source, self.start, self.duration, str(wav)),
                                    capture_output=True, timeout=60, creationflags=_flags())
                    if getattr(res, "returncode", 0) != 0 or not wav.exists():
                        wav = None
            if gen != self._gen:
                return
            if self.size:
                proc = self._spawn(video_command(ffmpeg, source, self.start, self.duration, *self.size))
                threading.Thread(target=self._read_frames, args=(proc, self.size, gen), daemon=True).start()
                deadline = self._clock() + 4.0
                while self._clock() < deadline:            # a few frames ready before the sound starts
                    with self._lock:
                        if gen != self._gen:
                            return
                        if len(self._frames) >= PREBUFFER or self._eof:
                            break
                    time.sleep(0.005)
            with self._lock:
                if gen != self._gen:
                    return
                self._clean_wav()
                self._wav = wav
                lead = 0.0
                if wav is not None:
                    self._audio.play(str(wav))
                    lead = self._audio.latency
                    self.has_audio_output = True
                else:
                    self.has_audio_output = False
                self._t0 = self._clock() + lead + self.offset_ms / 1000.0
                self.state = PLAYING
        except Exception as exc:  # noqa: BLE001 - reported to the UI
            with self._lock:
                if gen == self._gen:
                    self.error = exc
                    self.state = IDLE

    def _spawn(self, cmd):
        p = self._popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                        creationflags=_flags())
        with self._lock:
            self._procs.append(p)
        return p

    def stop(self) -> None:
        with self._lock:
            self._gen += 1
            procs, self._procs = self._procs, []
            self.state = IDLE
            self._frames.clear()
        if self._audio is not None:
            self._audio.stop()
        for p in procs:
            try:
                if p.poll() is None:
                    p.kill()
                p.wait(timeout=2)
            except (OSError, subprocess.TimeoutExpired):
                pass
            if getattr(p, "stdout", None) is not None:
                try:
                    p.stdout.close()
                except (OSError, ValueError):
                    pass

    def _clean_wav(self):
        old, self._wav = self._wav, None
        if old is not None:
            try:
                old.unlink()
            except OSError:
                pass                  # still open by the sound player: removed next time

    # ---------------------------------------------------------------------------- state
    def elapsed(self) -> float:
        if self.state != PLAYING:
            return 0.0
        return max(0.0, min(self.duration, self._clock() - self._t0))

    def position(self) -> float:
        """Current time in the source (seconds), following the sound."""
        return self.start + self.elapsed()

    @property
    def finished(self) -> bool:
        return self.state == PLAYING and self._clock() - self._t0 >= self.duration

    def latest(self) -> Optional[Tuple[int, bytes]]:
        """The frame that belongs to the current moment (frames that are already late are skipped)."""
        with self._lock:
            if self.state == LOADING:
                return self._frames[0] if self._frames else None
            now = self._clock() - self._t0
            while self._frames and self._frames[0][0] / PREVIEW_FPS <= now:
                self._shown = self._frames.popleft()
            return self._shown if self._shown is not None else (self._frames[0] if self._frames and now >= 0 else None)

    # --------------------------------------------------------------------------- reader
    def _read_frames(self, proc, size, gen) -> None:
        need = size[0] * size[1] * 3
        n = 0
        try:
            while True:
                with self._lock:
                    full = len(self._frames) >= MAX_BUFFER
                    if gen != self._gen:
                        return
                if full:
                    time.sleep(0.01)
                    continue
                buf = _read_exact(proc.stdout, need)
                if buf is None:
                    break
                with self._lock:
                    if gen != self._gen:
                        return
                    self._frames.append((n, buf))
                n += 1
        except (OSError, ValueError):
            pass
        with self._lock:
            if gen == self._gen:
                self._eof = True


def _read_exact(stream, n: int) -> Optional[bytes]:
    chunks, got = [], 0
    while got < n:
        b = stream.read(n - got)
        if not b:
            return None
        chunks.append(b)
        got += len(b)
    return b"".join(chunks)
