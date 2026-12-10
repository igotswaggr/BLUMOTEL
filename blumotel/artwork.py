"""Spotify album-cover download (the only artwork source) and small image helpers."""
from __future__ import annotations

from io import BytesIO
from pathlib import Path
from typing import Optional

from .media import MediaError


def fetch_cover(url: str, dest: Path, http=None, timeout: float = 20.0) -> Path:
    """Download the Spotify cover and store it as an RGB JPEG that FFmpeg can always read."""
    if not url:
        raise MediaError("Spotify did not provide an album cover for this track.")
    if http is None:
        try:
            import requests as http  # type: ignore
        except ImportError as exc:
            raise MediaError("The 'requests' package is missing. Run install_requirements.bat.") from exc
    try:
        from PIL import Image
    except ImportError as exc:
        raise MediaError("The 'Pillow' package is missing. Run install_requirements.bat.") from exc
    try:
        r = http.get(url, timeout=timeout)
        r.raise_for_status()
        data = r.content
    except Exception as exc:
        raise MediaError("Could not download the Spotify album cover. Check your internet connection.") from exc
    try:
        im = Image.open(BytesIO(data))
        im = im.convert("RGB")
    except Exception as exc:
        raise MediaError("The album cover from Spotify could not be read as an image.") from exc
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    im.save(dest, "JPEG", quality=95)
    if not dest.exists() or dest.stat().st_size == 0:
        raise MediaError("Saving the album cover failed.")
    return dest


def fetch_image_bytes(url: str, http=None, timeout: float = 15.0) -> Optional[bytes]:
    """Best-effort download of a preview thumbnail (returns None on failure)."""
    if not url:
        return None
    try:
        if http is None:
            import requests as http  # type: ignore
        r = http.get(url, timeout=timeout)
        r.raise_for_status()
        return r.content
    except Exception:
        return None


MIN_COVER_PX = 64
MAX_COVER_PX = 4096


def prepare_custom_cover(src, dest: Path) -> Path:
    """Validate a picture from the user's computer and store it as an RGB JPEG that FFmpeg always reads.

    Transparent areas become black (the same colour the video pads with); huge images are scaled down.
    """
    src = Path(src)
    if not src.is_file():
        raise MediaError("That image file could not be found.")
    try:
        from PIL import Image, ImageOps
    except ImportError as exc:
        raise MediaError("The 'Pillow' package is missing. Run the installer again.") from exc
    try:
        with Image.open(src) as im:
            im.load()
            im = ImageOps.exif_transpose(im)             # honour phone-photo rotation
            if im.width < MIN_COVER_PX or im.height < MIN_COVER_PX:
                raise MediaError(f"That image is too small ({im.width}x{im.height}). Choose one at least {MIN_COVER_PX}px wide and tall.")
            if im.mode in ("RGBA", "LA", "P"):
                im = im.convert("RGBA")
                flat = Image.new("RGB", im.size, (0, 0, 0))
                flat.paste(im, mask=im.getchannel("A"))
                im = flat
            else:
                im = im.convert("RGB")
            if max(im.size) > MAX_COVER_PX:
                im.thumbnail((MAX_COVER_PX, MAX_COVER_PX))
            dest = Path(dest)
            dest.parent.mkdir(parents=True, exist_ok=True)
            im.save(dest, "JPEG", quality=95)
    except MediaError:
        raise
    except Exception as exc:
        raise MediaError("That file could not be read as a picture. Choose a PNG, JPG, WEBP, BMP or GIF image.") from exc
    if not dest.exists() or dest.stat().st_size == 0:
        raise MediaError("Saving the cover image failed.")
    return dest


def youtube_thumb_url(video_id: str, fallback: str = "") -> str:
    """A 16:9 thumbnail (mqdefault has no black bars, unlike hqdefault) for a YouTube id."""
    if video_id and len(video_id) == 11 and all(c.isalnum() or c in "-_" for c in video_id):
        return f"https://i.ytimg.com/vi/{video_id}/mqdefault.jpg"
    return fallback


def fetch_thumb(url: str, size, radius: int = 6, http=None, timeout: float = 10.0):
    """Download a video thumbnail and return it as an RGBA image of ``size`` (cover-cropped, rounded corners).
    Returns None if it cannot be downloaded or read (thumbnails are optional)."""
    if not url:
        return None
    try:
        from PIL import Image, ImageDraw
        if http is None:
            import requests as http  # type: ignore
        r = http.get(url, timeout=timeout)
        r.raise_for_status()
        im = Image.open(BytesIO(r.content)).convert("RGB")
    except Exception:
        return None
    w, h = int(size[0]), int(size[1])
    s = max(w / im.width, h / im.height)
    im = im.resize((max(1, round(im.width * s)), max(1, round(im.height * s))), Image.LANCZOS)
    cx, cy = (im.width - w) // 2, (im.height - h) // 2
    im = im.crop((cx, cy, cx + w, cy + h)).convert("RGBA")
    X = 4
    mask = Image.new("L", (w * X, h * X), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w * X - 1, h * X - 1), radius=radius * X, fill=255)
    im.putalpha(mask.resize((w, h), Image.LANCZOS))
    return im
