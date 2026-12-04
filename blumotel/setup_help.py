"""Text for the Spotify setup button, built from what is actually configured."""
from __future__ import annotations

from pathlib import Path
from typing import Dict

from .spotify_auth import REDIRECT_URI


def credential_status(env: Dict[str, str]) -> Dict[str, bool]:
    return {k: bool(env.get(k)) for k in ("SPOTIFY_CLIENT_ID", "SPOTIFY_CLIENT_SECRET", "YOUTUBE_API_KEY")}


def setup_message(env: Dict[str, str], env_path: Path, signed_in: bool = False) -> str:
    st = credential_status(env)
    ok = lambda b: "found" if b else "MISSING"
    lines = [
        "Your Spotify credentials are read from a file called .env in the BLUMOTEL folder:",
        f"    {env_path}",
        "",
        f"Spotify Client ID:      {ok(st['SPOTIFY_CLIENT_ID'])}",
        f"Spotify Client Secret:  {ok(st['SPOTIFY_CLIENT_SECRET'])}",
        f"YouTube API key:        {ok(st['YOUTUBE_API_KEY'])}  (optional)",
        "",
    ]
    if st["SPOTIFY_CLIENT_ID"] and st["SPOTIFY_CLIENT_SECRET"]:
        lines.append("Song links are ready to use.")
    else:
        lines += ["To set up:",
                  "  1. Create an app at developer.spotify.com/dashboard and copy its Client ID and Client Secret.",
                  "  2. Put them in the .env file (SPOTIFY_CLIENT_ID=... and SPOTIFY_CLIENT_SECRET=...) and save it.",
                  "  3. Click Fetch Track - BLUMOTEL re-reads the file, no restart needed."]
    lines += ["",
              "For playlist links (optional): in your Spotify app's settings add this Redirect URI and save:",
              f"    {REDIRECT_URI}",
              "BLUMOTEL then asks you to sign in once in your browser" + (" (you are already signed in)." if signed_in else "."),
              "Spotify only shares songs from playlists you own or collaborate on.",
              "",
              "Click OK to open the BLUMOTEL folder."]
    return "\n".join(lines)
