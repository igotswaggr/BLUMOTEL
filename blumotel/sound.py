"""The little chime BLUMOTEL plays when an export finishes.

Uses only what every computer already has: Windows' built-in ``winsound``, macOS' ``afplay``, and on Linux
``paplay``/``aplay`` if present. Playback is asynchronous and never raises - a missing sound must never
break an export. Turn it off with "export_sound": false in preferences.json.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from typing import Optional

from .config import resource_path

CHIME = "chime.wav"


def chime_path():
    return resource_path("assets", CHIME)


def play_chime(platform: Optional[str] = None, popen=None, winsound_mod=None) -> bool:
    """Play the export chime in the background. True if a player was started."""
    plat = platform or sys.platform
    path = chime_path()
    if not path.is_file():
        return False
    try:
        if plat == "win32":
            ws = winsound_mod
            if ws is None:
                import winsound as ws  # Windows only
            ws.PlaySound(str(path), ws.SND_FILENAME | ws.SND_ASYNC | ws.SND_NODEFAULT)
            return True
        run = popen or subprocess.Popen
        if plat == "darwin":
            cmd = ["afplay", str(path)]
        else:
            player = shutil.which("paplay") or shutil.which("aplay")
            if not player:
                return False
            cmd = [player, str(path)]
        run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            close_fds=os.name != "nt")
        return True
    except Exception:
        return False
