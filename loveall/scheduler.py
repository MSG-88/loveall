"""Cross-platform built-in background refresh scheduler (zero systemd/cron dependency; works on Linux/macOS/Windows)."""
from __future__ import annotations

import threading
import time
from typing import Optional

from .config import portable_file_lock
from .profiler import run_space_refresh_cycle
from .storage import LoveAllStore


class LoveAllScheduler:
    """Gentle background thread syncing feeds, learned sites, and local AI taste clusters."""

    def __init__(self, store: LoveAllStore, interval_s: float = 1800.0) -> None:
        self.store = store
        self.interval_s = max(300.0, interval_s)
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._loop, name="loveall-scheduler", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        # Initial gentle delay so server startup stays instantaneous
        if self._stop.wait(45.0):
            return
        while not self._stop.is_set():
            try:
                with portable_file_lock("loveall_refresh", wait_s=1.0) as got:
                    if got:
                        for sp in ("personal", "entertainment", "work"):
                            if self._stop.is_set():
                                break
                            if not self.store.is_space_locked(sp):
                                run_space_refresh_cycle(self.store, space_id=sp, use_llm=False)
            except Exception:
                pass
            if self._stop.wait(self.interval_s):
                break
