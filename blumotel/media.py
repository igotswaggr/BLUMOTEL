"""FFmpeg / FFprobe / ffplay helpers. No GUI code in here."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, List, Optional

from .config import app_data_dir

MODE_COVER = "Cover + audio"          # the picture is the Spotify album cover, or your own image if you chose one
MODE_VIDEO = "Trim source video"
OUTPUT_SIZE = 1080
_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


class MediaError(Exception):
    """User-presentable media failure."""


# ------------------------------------------------------------------ tool lookup
def extra_tool_dirs(base: Path, platform: Optional[str] = None, local_appdata: Optional[str] = None,
                    data_dir: Optional[Path] = None) -> List[Path]:
    """Where to look for ffmpeg/ffprobe/ffplay when they are not on PATH.

    Finder-launched Mac apps get a minimal PATH that excludes Homebrew, so its folders are listed explicitly.
    """
    plat = platform or sys.platform
    data_dir = data_dir or app_data_dir()
    dirs: List[Path] = []
    if local_appdata:
        dirs.append(Path(local_appdata) / "Microsoft" / "WinGet" / "Links")      # where winget puts ffmpeg shims
    if plat == "darwin":
        dirs += [Path("/opt/homebrew/bin"), Path("/usr/local/bin"), Path("/opt/local/bin")]
    dirs += [base, base / "ffmpeg", base / "ffmpeg" / "bin", data_dir / "ffmpeg", data_dir / "ffmpeg" / "bin"]
    return dirs


def _extra_dirs() -> List[Path]:
    if getattr(sys, "frozen", False):
        from .config import frozen_app_folder
        base = frozen_app_folder(Path(sys.executable).resolve())
    else:
        base = Path(__file__).resolve().parent.parent
    return extra_tool_dirs(base, local_appdata=os.environ.get("LOCALAPPDATA"))


def find_tool(name: str) -> Optional[str]:
    """PATH first, then the winget links folder, then an ``ffmpeg`` folder next to the app / in %APPDATA%\\BLUMOTEL."""
    found = shutil.which(name)
    if found:
        return found
    exe = name + (".exe" if os.name == "nt" else "")
    for d in _extra_dirs():
        cand = d / exe
        if cand.is_file():
            return str(cand)
    return None


def _flags() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0


def ffmpeg_help(platform: Optional[str] = None) -> str:
    if (platform or sys.platform) == "darwin":
        return ("FFmpeg was not found. Run BLUMOTEL.command (it installs FFmpeg with Homebrew), or run "
                "'brew install ffmpeg', then restart BLUMOTEL.")
    return ("FFmpeg was not found. Run BLUMOTEL.bat (it installs FFmpeg with winget), or download FFmpeg and put "
            "ffmpeg.exe, ffprobe.exe and ffplay.exe in the 'ffmpeg' folder next to BLUMOTEL, then restart.")


FFMPEG_HELP = ffmpeg_help()


# ------------------------------------------------------------------- filenames
def safe_filename(name: str, fallback: str = "BLUMOTEL_Clip", max_len: int = 150) -> str:
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name or "")
    s = re.sub(r"\s+", " ", s).strip(" .")
    if s.split(".")[0].upper() in _RESERVED:
        s = "_" + s
    return s[:max_len].rstrip(" .") or fallback


# ----------------------------------------------------------------------- probe
@dataclass
class MediaInfo:
    path: str
    duration: float
    has_video: bool
    has_audio: bool
    width: int = 0
    height: int = 0


def probe_media(path: str, ffprobe: Optional[str] = None) -> MediaInfo:
    ffprobe = ffprobe or find_tool("ffprobe")
    if not ffprobe:
        raise MediaError("FFprobe was not found, so the media length cannot be read. " + FFMPEG_HELP)
    p = Path(path)
    if not p.is_file():
        raise MediaError(f"The file no longer exists: {path}")
    if p.stat().st_size == 0:
        raise MediaError("That file is empty (0 bytes).")
    try:
        # Read RAW bytes and decode as UTF-8 ourselves. With text=True, Windows decodes with its ANSI code page
        # (cp1252); titles with accents / Japanese / Korean etc. made that fail inside subprocess's reader thread,
        # which silently returned no output -> "No audio or video was found" for perfectly good downloads.
        out = subprocess.run([ffprobe, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(p)],
                             capture_output=True, timeout=60, creationflags=_flags())
    except subprocess.TimeoutExpired as exc:
        raise MediaError("Reading the media file timed out.") from exc
    except OSError as exc:
        raise MediaError(f"Could not run FFprobe: {exc}") from exc
    if out.returncode != 0:
        raise MediaError("This file is not a supported audio/video file (FFprobe could not read it).")
    raw = out.stdout or b""
    text = raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else str(raw)
    if not text.strip():
        raise MediaError("FFprobe returned no information for this file. Try downloading it again.")
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise MediaError("FFprobe returned unreadable information for this file.") from exc
    streams = data.get("streams", [])
    # Cover-art "video" streams embedded in mp3/m4a are attachments, not real video.
    real_video = [s for s in streams if s.get("codec_type") == "video"
                  and not (s.get("disposition") or {}).get("attached_pic")]
    audio = [s for s in streams if s.get("codec_type") == "audio"]
    if not real_video and not audio:
        raise MediaError("No audio or video was found in this file.")
    dur = None
    for cand in [data.get("format", {}).get("duration")] + [s.get("duration") for s in streams]:
        try:
            if cand not in (None, "N/A") and float(cand) > 0:
                dur = float(cand)
                break
        except (TypeError, ValueError):
            continue
    if dur is None:
        raise MediaError("Could not determine how long this media is.")
    if not audio and dur < 0.5:
        raise MediaError("This looks like a picture, not audio or video. Choose a music or video file.")
    v = real_video[0] if real_video else {}
    return MediaInfo(str(p), dur, bool(real_video), bool(audio), int(v.get("width") or 0), int(v.get("height") or 0))


# ---------------------------------------------------------------- command builders
def build_export_command(ffmpeg: str, *, mode: str, source: str, cover: Optional[str],
                         start: float, duration: float, output: str, crop: str = "") -> List[str]:
    """``crop`` is an FFmpeg crop filter ('crop=w:h:x:y') applied in video mode; '' keeps the whole frame."""
    common_out = ["-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
                  "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart"]
    if mode == MODE_COVER:
        if not cover:
            raise MediaError("The Spotify album cover is missing. Fetch the track again.")
        vf = (f"scale={OUTPUT_SIZE}:{OUTPUT_SIZE}:force_original_aspect_ratio=decrease:flags=lanczos,"
              f"pad={OUTPUT_SIZE}:{OUTPUT_SIZE}:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1,format=yuv420p")
        return [ffmpeg, "-hide_banner", "-y", "-loop", "1", "-framerate", "30", "-i", cover,
                "-ss", f"{start:.3f}", "-t", f"{duration:.3f}", "-i", source,
                "-map", "0:v:0", "-map", "1:a:0", "-vf", vf, "-r", "30", "-tune", "stillimage",
                *common_out, "-shortest", "-t", f"{duration:.3f}",
                "-progress", "pipe:1", "-nostats", output]
    vf = ["-vf", f"{crop},setsar=1"] if crop else []
    return [ffmpeg, "-hide_banner", "-y", "-ss", f"{start:.3f}", "-i", source, "-t", f"{duration:.3f}",
            "-map", "0:v:0", "-map", "0:a:0?", *vf, *common_out, "-progress", "pipe:1", "-nostats", output]


def build_preview_command(ffplay: str, source: str, start: float, duration: float) -> List[str]:
    return [ffplay, "-hide_banner", "-loglevel", "error", "-autoexit", "-ss", f"{start:.3f}",
            "-t", f"{duration:.3f}", "-window_title", "BLUMOTEL clip preview", source]


# ------------------------------------------------------------------------ export
@dataclass
class ExportPlan:
    mode: str
    notice: str = ""


def plan_export(requested_mode: str, info: MediaInfo) -> ExportPlan:
    """Audio-only sources always use the Spotify cover as the static picture."""
    if requested_mode == MODE_VIDEO and not info.has_video:
        return ExportPlan(MODE_COVER, "This source has no video, so the cover image is used as the picture.")
    if requested_mode == MODE_COVER and not info.has_audio:
        raise MediaError("This source has no audio track, so there is nothing to put under the cover.")
    return ExportPlan(requested_mode)


def run_export(*, mode: str, info: MediaInfo, cover: Optional[str], start: float, end: float,
               output: Path, ffmpeg: Optional[str] = None,
               progress: Optional[Callable[[float], None]] = None,
               cancel: Optional[threading.Event] = None, crop: str = "") -> Path:
    """Encode to a temp file, verify it, then move it into place. Raises MediaError on any problem."""
    ffmpeg = ffmpeg or find_tool("ffmpeg")
    if not ffmpeg:
        raise MediaError(FFMPEG_HELP)
    if not (0 <= start < end):
        raise MediaError("Invalid clip range: the start must be before the end.")
    if end > info.duration + 0.001:
        raise MediaError(f"The end time ({end:.3f}s) is past the end of the media ({info.duration:.3f}s).")
    duration = end - start
    output = Path(output)
    try:
        output.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise MediaError(f"Cannot create the output folder: {exc}") from exc
    tmp = output.with_name(output.stem + ".partial.mp4")
    if tmp.exists():
        tmp.unlink()
    cmd = build_export_command(ffmpeg, mode=mode, source=info.path, cover=cover,
                               start=start, duration=duration, output=str(tmp), crop=crop)
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                encoding="utf-8", errors="replace", creationflags=_flags())
    except OSError as exc:
        raise MediaError(f"Could not start FFmpeg: {exc}") from exc
    err_lines: List[str] = []
    t = threading.Thread(target=lambda: err_lines.extend(proc.stderr.readlines()), daemon=True)
    t.start()
    try:
        for line in proc.stdout:
            if cancel is not None and cancel.is_set():
                proc.kill()
                raise MediaError("Export cancelled.")
            m = re.match(r"out_time_(?:us|ms)=(\d+)", line.strip())
            if m and progress:
                progress(min(1.0, int(m.group(1)) / 1_000_000 / duration))
        proc.wait()
    finally:
        if proc.poll() is None:
            proc.kill()
        t.join(timeout=2)
        for pipe in (proc.stdout, proc.stderr):
            try:
                pipe.close()
            except OSError:
                pass
    if proc.returncode != 0:
        tmp.unlink(missing_ok=True)
        tail = "".join(err_lines)[-900:].strip()
        raise MediaError("FFmpeg could not create the video.\n\n" + (tail or f"(exit code {proc.returncode})"))
    if not tmp.exists() or tmp.stat().st_size == 0:
        tmp.unlink(missing_ok=True)
        raise MediaError("FFmpeg finished but the video file is missing or empty.")
    try:
        out_info = probe_media(str(tmp))
    except MediaError as exc:
        tmp.unlink(missing_ok=True)
        raise MediaError("The exported video failed verification: " + str(exc)) from exc
    if abs(out_info.duration - duration) > max(0.5, duration * 0.05):
        tmp.unlink(missing_ok=True)
        raise MediaError(f"The exported video has the wrong length ({out_info.duration:.2f}s instead of {duration:.2f}s).")
    try:
        os.replace(tmp, output)
    except OSError as exc:
        raise MediaError(f"Could not save the video to {output}: {exc}") from exc
    if not output.exists() or output.stat().st_size == 0:
        raise MediaError("Export verification failed: the output file is missing or empty.")
    if progress:
        progress(1.0)
    return output


def start_preview(source: str, start: float, end: float, ffplay: Optional[str] = None) -> subprocess.Popen:
    ffplay = ffplay or find_tool("ffplay")
    if not ffplay:
        raise MediaError("Clip preview needs ffplay, which comes with the full FFmpeg download. " + FFMPEG_HELP)
    if end <= start:
        raise MediaError("Invalid clip range: the start must be before the end.")
    if not Path(source).is_file():
        raise MediaError("The selected media file no longer exists.")
    try:
        return subprocess.Popen(build_preview_command(ffplay, source, start, end - start),
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=_flags())
    except OSError as exc:
        raise MediaError(f"Could not start ffplay: {exc}") from exc


PEAK_RATE = 2000          # samples per second decoded for the waveform (plenty for ~120 bars)


def waveform_command(ffmpeg: str, source: str, rate: int = PEAK_RATE) -> List[str]:
    return [ffmpeg, "-hide_banner", "-loglevel", "error", "-i", source, "-vn", "-ac", "1", "-ar", str(rate),
            "-f", "s16le", "-acodec", "pcm_s16le", "pipe:1"]


def read_audio_pcm(source: str, ffmpeg: Optional[str] = None, rate: int = PEAK_RATE, timeout: int = 120) -> bytes:
    """Mono 16-bit PCM of the whole file at a low sample rate (used to draw the waveform)."""
    ffmpeg = ffmpeg or find_tool("ffmpeg")
    if not ffmpeg:
        raise MediaError(FFMPEG_HELP)
    proc = subprocess.run(waveform_command(ffmpeg, str(source), rate), capture_output=True, timeout=timeout,
                          creationflags=_flags())
    if proc.returncode != 0 and not proc.stdout:
        raise MediaError("Could not read the audio for the waveform.")
    return proc.stdout
