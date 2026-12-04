"""Minimal Spotify Web API client (Client Credentials flow, track lookup only).

Every failure is translated into ``SpotifyError`` with a message a non-technical person can act on.
The client never falls back to any other data source.
"""
from __future__ import annotations

import time
from typing import Callable, Optional

from dataclasses import dataclass, field
from typing import List

from .metadata import TrackMetadata, extract_track_metadata, parse_spotify_track_id

TOKEN_URL = "https://accounts.spotify.com/api/token"
TRACK_URL = "https://api.spotify.com/v1/tracks/{id}"
PLAYLIST_URL = "https://api.spotify.com/v1/playlists/{id}"
PLAYLIST_ITEMS_URL = "https://api.spotify.com/v1/playlists/{id}/items"   # renamed from /tracks (Feb 2026)
MAX_PLAYLIST_TRACKS = 1000


class SpotifyError(Exception):
    """User-presentable Spotify failure."""


def _snippet(resp) -> str:
    try:
        data = resp.json()
        err = data.get("error")
        if isinstance(err, dict):
            return str(err.get("message", ""))[:200]
        if err:
            return f"{err}: {data.get('error_description', '')}"[:200]
    except Exception:
        pass
    return (getattr(resp, "text", "") or "")[:200]


class SpotifyClient:
    def __init__(self, client_id: str = "", client_secret: str = "", http=None,
                 clock: Callable[[], float] = time.time, timeout: float = 20.0):
        self.client_id = client_id or ""
        self.client_secret = client_secret or ""
        self._http = http
        self._clock = clock
        self.timeout = timeout
        self._token: Optional[str] = None
        self._token_expiry = 0.0

    # -------------------------------------------------------------------- http
    def _requests(self):
        if self._http is not None:
            return self._http
        try:
            import requests
        except ImportError as exc:  # pragma: no cover
            raise SpotifyError("The 'requests' package is missing. Run install_requirements.bat.") from exc
        return requests

    def _call(self, method: str, url: str, **kw):
        http = self._requests()
        try:
            return http.request(method, url, timeout=self.timeout, **kw)
        except Exception as exc:
            name = type(exc).__name__
            if "Timeout" in name:
                raise SpotifyError("Spotify did not answer in time. Check your internet connection and try again.") from exc
            raise SpotifyError("Could not reach Spotify. Check your internet connection and try again.") from exc

    # -------------------------------------------------------------------- auth
    def _auth(self) -> str:
        if not self.client_id or not self.client_secret:
            raise SpotifyError(
                "Spotify credentials were not found. Put your .env file in the BLUMOTEL folder "
                "(next to BLUMOTEL.exe) and click Fetch Track again.")
        if self._token and self._clock() < self._token_expiry - 30:
            return self._token
        resp = self._call("POST", TOKEN_URL, data={"grant_type": "client_credentials"},
                          auth=(self.client_id, self.client_secret))
        if resp.status_code == 429:
            raise SpotifyError(self._rate_limit_text(resp))
        if resp.status_code in (400, 401):
            raise SpotifyError("Spotify rejected your Client ID / Secret. Re-copy them from the Spotify "
                               "Developer Dashboard into the .env file (no spaces or quotes) and restart.")
        if resp.status_code != 200:
            raise SpotifyError(f"Spotify sign-in failed (HTTP {resp.status_code}). {_snippet(resp)}")
        try:
            body = resp.json()
            self._token = body["access_token"]
            self._token_expiry = self._clock() + float(body.get("expires_in", 3600))
        except Exception as exc:
            raise SpotifyError("Spotify returned an unexpected sign-in response.") from exc
        return self._token

    @staticmethod
    def _rate_limit_text(resp) -> str:
        wait = ""
        try:
            wait = f" Wait about {int(float(resp.headers.get('Retry-After')))} seconds and try again."
        except Exception:
            wait = " Wait a minute and try again."
        reason = _snippet(resp)
        extra = " (Spotify's development-mode quota may be used up.)" if "QUOTA" in reason.upper() else ""
        return "Spotify is rate-limiting requests." + wait + extra

    # ------------------------------------------------------------------- track
    def fetch_track(self, url_or_id: str) -> TrackMetadata:
        try:
            tid = parse_spotify_track_id(url_or_id)
        except ValueError as exc:
            raise SpotifyError(str(exc)) from exc
        token = self._auth()
        resp = self._call("GET", TRACK_URL.format(id=tid), headers={"Authorization": f"Bearer {token}"})
        code = resp.status_code
        if code == 401:
            self._token = None
            raise SpotifyError("Spotify sign-in expired. Click Fetch Track again.")
        if code == 404:
            raise SpotifyError("Spotify could not find that track. It may be removed, region-locked or private.")
        if code == 403:
            raise SpotifyError(
                "Spotify refused access to this track (403). Spotify has restricted Development Mode apps "
                "(the app owner needs Spotify Premium, and some endpoints are limited). Check your app in the "
                "Spotify Developer Dashboard. BLUMOTEL will not substitute YouTube data.")
        if code == 429:
            raise SpotifyError(self._rate_limit_text(resp))
        if code >= 500:
            raise SpotifyError(f"Spotify is having problems right now (HTTP {code}). Try again shortly.")
        if code != 200:
            raise SpotifyError(f"Spotify lookup failed (HTTP {code}). {_snippet(resp)}")
        try:
            return extract_track_metadata(resp.json())
        except ValueError as exc:
            raise SpotifyError(str(exc)) from exc
        except Exception as exc:
            raise SpotifyError("Spotify returned data in an unexpected format.") from exc


@dataclass
class PlaylistInfo:
    id: str
    name: str
    owner: str = ""
    tracks: List[TrackMetadata] = field(default_factory=list)
    skipped: int = 0          # podcasts, local files and unavailable entries


def playlist_entry_track(entry: dict):
    """The track object inside a playlist entry (Spotify renamed ``track`` to ``item`` in 2026)."""
    if not isinstance(entry, dict):
        return None
    obj = entry.get("item") if entry.get("item") is not None else entry.get("track")
    if not isinstance(obj, dict) or obj.get("is_local") or not obj.get("id"):
        return None
    if obj.get("type") not in (None, "track"):
        return None
    return obj


def _playlist_error(code: int, resp) -> SpotifyError:
    if code == 401:
        return SpotifyError("Spotify sign-in expired. Click Fetch again to sign in.")
    if code == 404:
        return SpotifyError("Spotify could not find that playlist. It may be private, deleted or the link is wrong.")
    if code == 403:
        return SpotifyError("Spotify will not show this playlist's songs to BLUMOTEL. Since Feb 2026 apps in Spotify "
                            "Development Mode can only read playlists you own or collaborate on. Add the songs to one "
                            "of your own playlists, or paste individual song links.")
    if code == 429:
        return SpotifyClient._rate_limit_text_static(resp)
    return SpotifyError(f"Spotify playlist lookup failed (HTTP {code}). {_snippet(resp)}")


def _fetch_playlist(self, url_or_id: str, user_token: str) -> PlaylistInfo:
    from .metadata import parse_spotify_link
    try:
        kind, pid = parse_spotify_link(url_or_id)
    except ValueError as exc:
        raise SpotifyError(str(exc)) from exc
    if kind != "playlist":
        raise SpotifyError("That is a song link, not a playlist link.")
    headers = {"Authorization": f"Bearer {user_token}"}
    meta = self._call("GET", PLAYLIST_URL.format(id=pid), headers=headers, params={"fields": "id,name,owner(display_name)"})
    if meta.status_code != 200:
        raise _playlist_error(meta.status_code, meta)
    try:
        md = meta.json()
    except Exception as exc:
        raise SpotifyError("Spotify returned an unexpected playlist response.") from exc
    info = PlaylistInfo(pid, md.get("name") or "Playlist", (md.get("owner") or {}).get("display_name") or "")
    url, params = PLAYLIST_ITEMS_URL.format(id=pid), {"limit": 100, "offset": 0}
    while url and len(info.tracks) + info.skipped < MAX_PLAYLIST_TRACKS:
        resp = self._call("GET", url, headers=headers, params=params)
        if resp.status_code != 200:
            raise _playlist_error(resp.status_code, resp)
        try:
            page = resp.json()
        except Exception as exc:
            raise SpotifyError("Spotify returned an unexpected playlist page.") from exc
        for entry in page.get("items") or []:
            obj = playlist_entry_track(entry)
            if obj is None:
                info.skipped += 1
                continue
            try:
                info.tracks.append(extract_track_metadata(obj))
            except ValueError:
                info.skipped += 1
        url, params = page.get("next"), None            # "next" already carries its own query string
    return info


def _rate_limit_static(resp) -> SpotifyError:
    return SpotifyError(SpotifyClient._rate_limit_text(resp))


SpotifyClient.fetch_playlist = _fetch_playlist
SpotifyClient._rate_limit_text_static = staticmethod(_rate_limit_static)
