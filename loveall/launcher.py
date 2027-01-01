"""Tiny desktop/portable auto-launcher for LoveAll (Linux, macOS, Windows)."""
from __future__ import annotations

import socket
import sys
import threading
import time
import urllib.request
import webbrowser

from .config import DEFAULT_HOST, DEFAULT_PORT
from .server import serve_loveall
from .storage import LoveAllStore


def _is_port_open(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=0.4):
            return True
    except OSError:
        return False


def launch_desktop(port: int = DEFAULT_PORT, open_browser: bool = True) -> int:
    url = f"http://{DEFAULT_HOST}:{port}/"
    # If already running, simply open the UI tab and exit cleanly!
    if _is_port_open(DEFAULT_HOST, port):
        if open_browser:
            webbrowser.open(url)
        return 0

    if open_browser:
        def _open_when_ready() -> None:
            for _ in range(30):
                if _is_port_open(DEFAULT_HOST, port):
                    webbrowser.open(url)
                    return
                time.sleep(0.15)
        threading.Thread(target=_open_when_ready, daemon=True).start()

    serve_loveall(LoveAllStore(), port=port, enable_scheduler=True)
    return 0


if __name__ == "__main__":
    no_br = "--no-browser" in sys.argv
    port = DEFAULT_PORT
    for i, a in enumerate(sys.argv):
        if a == "--port" and i + 1 < len(sys.argv):
            try:
                port = int(sys.argv[i + 1])
            except ValueError:
                pass
    raise SystemExit(launch_desktop(port=port, open_browser=not no_br))
