"""Spotify sign-in (Authorization Code with PKCE) - needed only for playlists.

Since Feb 2026 Spotify apps in Development Mode can only read the songs of playlists the signed-in user owns or
collaborates on, which requires a user token. PKCE needs just the Client ID (no secret). The refresh token is kept
in the per-user settings folder, never in the source or EXE.

One-time setup in the Spotify Developer Dashboard: add this Redirect URI to your app:  http://127.0.0.1:8888/callback
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import parse_qs, urlencode, urlparse

AUTH_URL = "https://accounts.spotify.com/authorize"
TOKEN_URL = "https://accounts.spotify.com/api/token"
REDIRECT_HOST, REDIRECT_PORT = "127.0.0.1", 8888
REDIRECT_URI = f"http://{REDIRECT_HOST}:{REDIRECT_PORT}/callback"
SCOPES = "playlist-read-private playlist-read-collaborative"


class AuthError(Exception):
    """User-presentable sign-in failure."""


def make_verifier() -> str:
    return base64.urlsafe_b64encode(secrets.token_bytes(64)).rstrip(b"=").decode("ascii")


def challenge_for(verifier: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")


def build_authorize_url(client_id: str, challenge: str, state: str) -> str:
    return AUTH_URL + "?" + urlencode({
        "client_id": client_id, "response_type": "code", "redirect_uri": REDIRECT_URI, "scope": SCOPES,
        "code_challenge_method": "S256", "code_challenge": challenge, "state": state})


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        q = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
        if urlparse(self.path).path != "/callback":
            self.send_response(404); self.end_headers(); return
        self.server.result = q               # type: ignore[attr-defined]
        ok = "code" in q
        body = ("<html><body style='font-family:sans-serif;text-align:center;padding:60px'>"
                f"<h2>{'You are signed in.' if ok else 'Sign-in was cancelled.'}</h2>"
                "<p>You can close this tab and return to BLUMOTEL.</p></body></html>").encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):  # silence
        pass


def wait_for_callback(timeout: float = 180.0, port: int = REDIRECT_PORT, started: Optional[threading.Event] = None) -> dict:
    """Run a one-shot loopback server and return the query parameters Spotify redirects back with."""
    try:
        server = HTTPServer((REDIRECT_HOST, port), _Handler)
    except OSError as exc:
        raise AuthError(f"Port {port} is busy, so sign-in cannot start. Close other programs using it and retry.") from exc
    server.result = None                      # type: ignore[attr-defined]
    server.timeout = 0.5
    if started:
        started.set()
    deadline = time.monotonic() + timeout
    try:
        while server.result is None and time.monotonic() < deadline:   # type: ignore[attr-defined]
            server.handle_request()
    finally:
        server.server_close()
    if server.result is None:                 # type: ignore[attr-defined]
        raise AuthError("Sign-in timed out. Click Fetch again and approve access in your browser.")
    return server.result                      # type: ignore[attr-defined]


class SpotifyUserAuth:
    def __init__(self, client_id: str, token_file: Path, http=None, clock: Callable[[], float] = time.time,
                 open_browser: Callable[[str], object] = webbrowser.open, callback_port: int = REDIRECT_PORT):
        self.client_id, self.token_file = client_id, Path(token_file)
        self._http, self._clock, self._open, self._port = http, clock, open_browser, callback_port
        self._access: Optional[str] = None
        self._expiry = 0.0

    # --------------------------------------------------------------- storage
    def _load_refresh(self) -> Optional[str]:
        try:
            return json.loads(self.token_file.read_text(encoding="utf-8")).get("refresh_token")
        except (OSError, ValueError):
            return None

    def _save_refresh(self, token: str) -> None:
        try:
            self.token_file.parent.mkdir(parents=True, exist_ok=True)
            self.token_file.write_text(json.dumps({"refresh_token": token}), encoding="utf-8")
        except OSError:
            pass

    def sign_out(self) -> None:
        self._access, self._expiry = None, 0.0
        try:
            self.token_file.unlink()
        except OSError:
            pass

    def _post(self, data: dict):
        http = self._http
        if http is None:
            import requests as http  # type: ignore
        try:
            return http.post(TOKEN_URL, data=data, timeout=20)
        except Exception as exc:
            raise AuthError("Could not reach Spotify to sign in. Check your internet connection.") from exc

    def _store(self, resp) -> str:
        if resp.status_code != 200:
            try:
                err = resp.json()
                detail = f"{err.get('error', '')}: {err.get('error_description', '')}"
            except Exception:
                detail = f"HTTP {resp.status_code}"
            if "redirect" in detail.lower():
                raise AuthError(f"Spotify rejected the redirect address. In the Spotify Developer Dashboard add this "
                                f"Redirect URI to your app and save: {REDIRECT_URI}")
            raise AuthError(f"Spotify sign-in failed ({detail.strip()}).")
        body = resp.json()
        self._access = body["access_token"]
        self._expiry = self._clock() + float(body.get("expires_in", 3600))
        if body.get("refresh_token"):
            self._save_refresh(body["refresh_token"])
        return self._access

    # ----------------------------------------------------------------- tokens
    def has_saved_login(self) -> bool:
        return bool(self._load_refresh())

    def get_token(self, interactive: bool = True) -> str:
        if not self.client_id:
            raise AuthError("Spotify Client ID was not found. Put your .env file in the BLUMOTEL folder, then click Fetch Track again.")
        if self._access and self._clock() < self._expiry - 30:
            return self._access
        refresh = self._load_refresh()
        if refresh:
            resp = self._post({"grant_type": "refresh_token", "refresh_token": refresh, "client_id": self.client_id})
            if resp.status_code == 200:
                return self._store(resp)
            self.sign_out()                   # refresh token no longer valid -> sign in again
        if not interactive:
            raise AuthError("Spotify sign-in is needed for playlists.")
        return self._interactive_login()

    def _interactive_login(self) -> str:
        verifier, state = make_verifier(), secrets.token_urlsafe(16)
        started = threading.Event()
        result: dict = {}
        err: list = []

        def serve():
            try:
                result.update(wait_for_callback(port=self._port, started=started))
            except AuthError as e:
                err.append(e)
                started.set()

        t = threading.Thread(target=serve, daemon=True)
        t.start()
        started.wait(5)
        if err:
            raise err[0]
        self._open(build_authorize_url(self.client_id, challenge_for(verifier), state))
        t.join(200)
        if err:
            raise err[0]
        if result.get("state") != state:
            raise AuthError("Spotify sign-in could not be verified. Please try again.")
        if "code" not in result:
            raise AuthError("Spotify sign-in was cancelled or refused.")
        resp = self._post({"grant_type": "authorization_code", "code": result["code"], "redirect_uri": REDIRECT_URI,
                           "client_id": self.client_id, "code_verifier": verifier})
        return self._store(resp)
