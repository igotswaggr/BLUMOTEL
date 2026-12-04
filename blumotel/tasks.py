"""Run slow work (network, yt-dlp, ffmpeg) off the UI thread and hand results back safely."""
from __future__ import annotations

import queue
import threading
from typing import Callable, Optional


class TaskRunner:
    """Worker threads put callables on a queue; the UI thread drains it with ``pump()``."""

    def __init__(self) -> None:
        self._q: "queue.Queue[Callable[[], None]]" = queue.Queue()

    def post(self, fn: Callable, *args) -> None:
        """Schedule ``fn(*args)`` to run on the UI thread (safe to call from any thread)."""
        self._q.put(lambda: fn(*args))

    def run(self, work: Callable[[], object], on_ok: Optional[Callable] = None,
            on_error: Optional[Callable[[BaseException], None]] = None) -> threading.Thread:
        def target():
            try:
                result = work()
            except BaseException as exc:  # noqa: BLE001 - reported to the UI
                if on_error:
                    self._q.put(lambda e=exc: on_error(e))
                return
            if on_ok:
                self._q.put(lambda r=result: on_ok(r))
        t = threading.Thread(target=target, daemon=True)
        t.start()
        return t

    def pump(self, limit: int = 50) -> int:
        n = 0
        while n < limit:
            try:
                job = self._q.get_nowait()
            except queue.Empty:
                break
            try:
                job()
            finally:
                n += 1
        return n
