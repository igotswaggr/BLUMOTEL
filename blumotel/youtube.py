"""YouTube search (yt-dlp, optional Data API) and downloading with yt-dlp.

YouTube data is used ONLY to find/identify a video. It is never used for caption text.
Only download media you are authorised to use; availability depends on YouTube and yt-dlp.
"""
from __future__ import annotations

import re
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, List, Optional

SEARCH_LIMIT = 100          # yt-dlp search results requested
API_SEARCH_LIMIT = 50       # YouTube Data API hard cap per request
MEDIA_EXTS = {".mp4", ".mkv", ".webm", ".mov", ".m4v", ".mp3", ".m4a", ".opus", ".ogg", ".wav", ".aac", ".flac"}


class YouTubeError(Exception):
    """User-presentable YouTube/yt-dlp failure."""


@dataclass
class VideoResult:
    id: str
    title: str
    channel: str
    duration: Optional[float]      # seconds
    thumbnail: str = ""
    views: Optional[int] = None

    @property
    def views_text(self) -> str:
        return format_views(self.views)

    @property
    def url(self) -> str:
        return f"https://www.youtube.com/watch?v={self.id}"

    @property
    def duration_text(self) -> str:
        return format_duration(self.duration)


def format_views(n) -> str:
    """1234567 -> '1.2M views'; unknown -> ''."""
    try:
        n = int(n)
    except (TypeError, ValueError):
        return ""
    for div, unit in ((1_000_000_000, "B"), (1_000_000, "M"), (1_000, "K")):
        if n >= div:
            v = n / div
            return f"{v:.1f}".rstrip("0").rstrip(".") + f"{unit} views"
    return f"{n} view" + ("" if n == 1 else "s")


def format_duration(seconds) -> str:
    if seconds in (None, ""):
        return "\u2014"
    try:
        s = int(float(seconds))
    except (TypeError, ValueError):
        return "\u2014"
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m}:{sec:02d}"


def parse_iso8601_duration(text: str) -> Optional[float]:
    """'PT3M45S' -> 225.0 (YouTube Data API format)."""
    m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", text or "")
    if not m or not any(m.groups()):
        return None
    d, h, mi, s = (int(x or 0) for x in m.groups())
    return float(d * 86400 + h * 3600 + mi * 60 + s)


class _QuietLogger:
    """yt-dlp must never write to a missing stdout (windowed EXE has none)."""
    def debug(self, msg): pass
    def info(self, msg): pass
    def warning(self, msg): pass
    def error(self, msg): pass


def _load_yt_dlp():
    try:
        import yt_dlp
        return yt_dlp
    except ImportError as exc:
        raise YouTubeError("yt-dlp is not installed. Double-click install_requirements.bat, then restart.") from exc


def friendly_download_error(message: str) -> str:
    low = message.lower()
    if "ffmpeg" in low and ("not found" in low or "not installed" in low or "ffprobe" in low):
        return "FFmpeg is needed to finish this download. See the FFmpeg section of the README (install_ffmpeg.bat)."
    if "private video" in low or "sign in" in low or "confirm you" in low or ("age" in low and "restrict" in low):
        return "YouTube requires sign-in/verification for this video. Try another result or a local file."
    if "unavailable" in low or "removed" in low or "not available" in low:
        return "This video is unavailable (removed, private or blocked in your region). Try another result."
    if "copyright" in low or "blocked" in low:
        return "This video is blocked (copyright/provider restriction). Try another result or a local file."
    if "unable to download" in low or "urlopen" in low or "network" in low or "timed out" in low or "getaddrinfo" in low:
        return "Network problem while contacting YouTube. Check your internet connection and retry."
    return "Download failed: " + message.strip().splitlines()[-1][:300]


# --------------------------------------------------------------------- search
def search_ytdlp(query: str, limit: int = SEARCH_LIMIT, ydl_cls=None) -> List[VideoResult]:
    query = (query or "").strip()
    if not query:
        raise YouTubeError("Enter something to search for (fetch a Spotify track first).")
    limit = max(1, int(limit))
    if ydl_cls is None:
        ydl_cls = _load_yt_dlp().YoutubeDL
    opts = {"quiet": True, "no_warnings": True, "skip_download": True, "extract_flat": True,
            "noplaylist": True, "logger": _QuietLogger(), "socket_timeout": 20}
    try:
        with ydl_cls(opts) as ydl:
            info = ydl.extract_info(f"ytsearch{limit}:{query}", download=False)
    except YouTubeError:
        raise
    except Exception as exc:
        raise YouTubeError("YouTube search failed: " + friendly_download_error(str(exc)).replace("Download failed: ", "")) from exc
    results: List[VideoResult] = []
    seen = set()
    for item in (info or {}).get("entries") or []:
        if not item:
            continue
        vid = item.get("id")
        if not vid or vid in seen:
            continue
        seen.add(vid)
        thumbs = item.get("thumbnails") or []
        thumb = ""
        if thumbs:
            thumb = (sorted(thumbs, key=lambda t: (t.get("width") or 0) * (t.get("height") or 0))[-1] or {}).get("url", "")
        thumb = thumb or item.get("thumbnail") or f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"
        results.append(VideoResult(
            id=vid, title=item.get("title") or "(untitled)",
            channel=item.get("channel") or item.get("uploader") or "",
            duration=item.get("duration"), thumbnail=thumb, views=item.get("view_count")))
    return results[:limit]


def search_api(query: str, key: str, http=None, limit: int = API_SEARCH_LIMIT) -> List[VideoResult]:
    """Optional YouTube Data API v3 search (max 50 per request)."""
    if http is None:
        import requests as http  # type: ignore
    limit = min(limit, API_SEARCH_LIMIT)
    try:
        r = http.get("https://www.googleapis.com/youtube/v3/search", timeout=20,
                     params={"part": "snippet", "type": "video", "maxResults": limit, "q": query, "key": key})
    except Exception as exc:
        raise YouTubeError("Could not reach the YouTube API. Check your internet connection.") from exc
    if r.status_code != 200:
        raise YouTubeError(f"YouTube API search failed (HTTP {r.status_code}). Check the API key/quota or remove it "
                           f"from .env to use yt-dlp search instead.")
    items = r.json().get("items", [])
    ids = [i["id"]["videoId"] for i in items if (i.get("id") or {}).get("videoId")]
    durations = {}
    if ids:
        try:
            d = http.get("https://www.googleapis.com/youtube/v3/videos", timeout=20,
                         params={"part": "contentDetails", "id": ",".join(ids), "key": key})
            if d.status_code == 200:
                durations = {x["id"]: parse_iso8601_duration(x.get("contentDetails", {}).get("duration", ""))
                             for x in d.json().get("items", [])}
        except Exception:
            pass
    out = []
    for it in items:
        vid = (it.get("id") or {}).get("videoId")
        if not vid:
            continue
        sn = it.get("snippet", {})
        th = sn.get("thumbnails", {})
        out.append(VideoResult(id=vid, title=sn.get("title", ""), channel=sn.get("channelTitle", ""),
                               duration=durations.get(vid),
                               thumbnail=(th.get("high") or th.get("medium") or th.get("default") or {}).get("url", "")))
    return out


# ------------------------------------------------------------------- download
class DownloadCancelled(Exception):
    pass


def download_media(url: str, dest_dir: Path, *, audio_only: bool, video_id: str = "",
                   progress: Optional[Callable[[str, Optional[float]], None]] = None,
                   cancel: Optional[threading.Event] = None, ydl_cls=None, ffmpeg: Optional[str] = None) -> Path:
    """Download with yt-dlp and return the final file path (verified to exist and be non-empty).
    ``audio_only`` downloads just the sound and converts it to an MP3 (needs FFmpeg)."""
    if ydl_cls is None:
        ydl_cls = _load_yt_dlp().YoutubeDL
    dest_dir = Path(dest_dir)
    try:
        dest_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise YouTubeError(f"Cannot create the download folder {dest_dir}: {exc}") from exc

    def hook(d):
        if cancel is not None and cancel.is_set():
            raise DownloadCancelled()
        if not progress:
            return
        if d.get("status") == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            frac = (d.get("downloaded_bytes", 0) / total) if total else None
            speed = (d.get("_speed_str") or "").strip()
            progress(f"Downloading {int(frac * 100) if frac is not None else '?'}% {speed}".strip(), frac)
        elif d.get("status") == "finished":
            progress("Download received, finishing...", 1.0)

    opts = {
        "format": "bestaudio/best" if audio_only else "bv*[height<=1080]+ba/b[height<=1080]/bv*+ba/b",
        "outtmpl": str(dest_dir / "%(title).120B [%(id)s].%(ext)s"),
        "noplaylist": True, "quiet": True, "no_warnings": True, "logger": _QuietLogger(),
        "progress_hooks": [hook], "windowsfilenames": True, "continuedl": True,
        "socket_timeout": 30, "retries": 5,
    }
    if ffmpeg:
        opts["ffmpeg_location"] = str(ffmpeg)
    if audio_only:
        opts["postprocessors"] = [{"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "0"}]
    else:
        opts["merge_output_format"] = "mp4"
    try:
        with ydl_cls(opts) as ydl:
            info = ydl.extract_info(url, download=True)
    except DownloadCancelled:
        raise
    except Exception as exc:
        if isinstance(getattr(exc, "exc_info", (None,))[0], type) and issubclass(exc.exc_info[0], DownloadCancelled):
            raise DownloadCancelled() from exc
        raise YouTubeError(friendly_download_error(str(exc))) from exc

    candidates: List[Path] = []
    for entry in (info or {}).get("requested_downloads") or []:
        fp = entry.get("filepath") or entry.get("_filename")
        if fp:
            candidates.append(Path(fp))
    if (info or {}).get("filepath"):
        candidates.append(Path(info["filepath"]))
    vid = video_id or (info or {}).get("id", "")
    if vid:
        candidates += [p for p in dest_dir.iterdir()
                       if f"[{vid}]" in p.name and p.suffix.lower() in MEDIA_EXTS]
    good = [p for p in candidates if p.is_file() and p.stat().st_size > 0 and not p.name.endswith((".part", ".ytdl"))]
    if audio_only and any(p.suffix.lower() == ".mp3" for p in good):    # the converted MP3, not the raw stream
        good = [p for p in good if p.suffix.lower() == ".mp3"]
    if not good:
        raise YouTubeError("yt-dlp finished, but no media file was produced. Try another result.")
    return max(good, key=lambda p: p.stat().st_mtime)


def stream_url(video_url: str, ydl_cls=None) -> str:
    """Direct media URL of a low-resolution single-file stream, for quick ffplay previews (no download)."""
    if ydl_cls is None:
        ydl_cls = _load_yt_dlp().YoutubeDL
    opts = {"quiet": True, "no_warnings": True, "noplaylist": True, "logger": _QuietLogger(),
            "format": "best[ext=mp4][height<=480]/best[height<=480]/best", "socket_timeout": 20}
    try:
        with ydl_cls(opts) as ydl:
            info = ydl.extract_info(video_url, download=False)
    except Exception as exc:
        raise YouTubeError(friendly_download_error(str(exc))) from exc
    url = (info or {}).get("url")
    if not url:
        raise YouTubeError("YouTube did not provide a playable stream for this video. Use \"Open in browser\".")
    return url
