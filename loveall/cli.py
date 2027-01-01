"""Unified cross-platform CLI for LoveAll."""
from __future__ import annotations

import argparse
import json
import signal
import threading

from .browsers import discover_installed_browsers, sync_browser_profile
from .config import DEFAULT_PORT
from .profiler import run_space_refresh_cycle
from .server import serve_loveall
from .storage import LoveAllStore


def main(argv: list[str] | None = None) -> int:
    stop_ev = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, lambda *_: stop_ev.set())
        except Exception:
            pass

    parser = argparse.ArgumentParser(prog="loveall", description="LoveAll — Local-First Single-View Hub for Social, Creators, Open Web & OTT")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_srv = sub.add_parser("serve", help="Start LoveAll local portal server (default: http://127.0.0.1:8788)")
    p_srv.add_argument("--port", type=int, default=DEFAULT_PORT)
    p_srv.add_argument("--no-scheduler", action="store_true")

    sub.add_parser("browsers", help="Auto-detect installed local browsers")

    p_sync = sub.add_parser("sync", help="Sync history/bookmarks from detected local browsers")
    p_sync.add_argument("--browser", default="", help="Specific browser name (chrome, brave, edge, firefox, safari, etc.)")
    p_sync.add_argument("--days", type=int, default=30)

    p_ref = sub.add_parser("refresh", help="Refresh feeds, auto-learned sites & local AI taste clusters")
    p_ref.add_argument("--space", default="personal")
    p_ref.add_argument("--no-llm", action="store_true")

    sub.add_parser("status", help="Show local stats, pairing code, and Spaces")

    args = parser.parse_args(argv)
    store = LoveAllStore()

    if args.cmd == "serve":
        serve_loveall(store, port=args.port, enable_scheduler=not args.no_scheduler, stop_event=stop_ev)
        return 0

    if args.cmd == "browsers":
        print(json.dumps({"ok": True, "browsers": discover_installed_browsers()}, indent=2))
        return 0

    if args.cmd == "sync":
        found = discover_installed_browsers()
        targets = [b for b in found if not args.browser or b["browser"] == args.browser.lower()]
        res = [sync_browser_profile(store, b, days=args.days) for b in targets]
        print(json.dumps({"ok": True, "synced": res}, indent=2))
        return 0

    if args.cmd == "refresh":
        res = run_space_refresh_cycle(store, space_id=args.space, use_llm=not args.no_llm)
        print(json.dumps(res, indent=2))
        return 0

    if args.cmd == "status":
        spaces = store.list_spaces()
        unlocked = [s["space_id"] for s in spaces if not s["is_locked"]]
        print(json.dumps({
            "ok": True,
            "app": "LoveAll",
            "pairing_token": store.get_pairing_token(),
            "spaces": spaces,
            "stats": store.get_stats(unlocked),
            "browsers": discover_installed_browsers(),
        }, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
