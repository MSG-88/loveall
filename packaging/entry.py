"""Top-level PyInstaller entry point for LoveAll native binaries (.exe, .AppImage, .app)."""
from __future__ import annotations

import sys

from loveall.cli import main as cli_main
from loveall.launcher import launch_desktop


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] in ("serve", "browsers", "sync", "refresh", "status", "-h", "--help"):
        raise SystemExit(cli_main())
    raise SystemExit(launch_desktop())
