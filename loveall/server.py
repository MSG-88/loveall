"""Hardened cross-platform local PWA Portal Server for LoveAll (127.0.0.1:8788)."""
from __future__ import annotations

import concurrent.futures
import hmac
import http.cookies
import json
import re
import secrets
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

from .browsers import discover_installed_browsers, ingest_browser_event, sync_browser_profile
from .config import DEFAULT_HOST, DEFAULT_PORT, MEDIA_DIR, ensure_private_dir, read_web_asset
from .connectors import enrich_ott_with_tmdb, resolve_youtube_channel_feed, sync_rss_or_atom_feed
from .importers import (
    import_linkedin_csv,
    import_meta_social_json,
    import_netflix_csv,
    import_opml_feeds,
    import_youtube_subscriptions_csv,
)
from .local_ai import detect_local_ai_provider, synthesize_space_taste
from .profiler import build_space_insights, run_space_refresh_cycle
from .scheduler import LoveAllScheduler
from .security import safe_child_path, validate_public_http_url
from .storage import LoveAllStore

MAX_POST_BYTES = 2 * 1024 * 1024  # Allows Takeout CSV/JSON uploads cleanly while bounded
_DISCONNECT_ERRORS = (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, TimeoutError)
STATIC_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".webmanifest": "application/manifest+json; charset=utf-8",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".mp4": "video/mp4",
}


class BoundedHTTPServer(HTTPServer):
    allow_reuse_address = True

    def __init__(self, server_address, handler_cls, max_workers: int = 8) -> None:
        self._pool = concurrent.futures.ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="loveall")
        super().__init__(server_address, handler_cls)

    def process_request(self, request, client_address) -> None:
        self._pool.submit(self._worker, request, client_address)

    def _worker(self, request, client_address) -> None:
        try:
            self.finish_request(request, client_address)
        except _DISCONNECT_ERRORS:
            pass
        except Exception:
            self.handle_error(request, client_address)
        finally:
            self.shutdown_request(request)

    def server_close(self) -> None:
        super().server_close()
        self._pool.shutdown(wait=False, cancel_futures=True)


def make_handler(store: LoveAllStore, session_token: str, port: int):
    allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    allowed_origins = {f"http://127.0.0.1:{port}", f"http://localhost:{port}"}
    unlocked_spaces: Set[str] = set()
    lock_mu = threading.Lock()

    def get_allowed_spaces() -> List[str]:
        with lock_mu:
            unlocked = set(unlocked_spaces)
        out = []
        for sp in store.list_spaces():
            if not sp["is_locked"] or sp["space_id"] in unlocked:
                out.append(sp["space_id"])
        return out

    class LoveAllHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def _is_extension_origin(self) -> bool:
            org = (self.headers.get("Origin") or "").strip()
            return org.startswith(("chrome-extension://", "moz-extension://", "safari-web-extension://"))

        def _send_bytes(self, body: bytes, ctype: str, status: int = 200, extra_headers: Optional[Dict[str, str]] = None) -> None:
            try:
                self.send_response(status)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("X-Frame-Options", "DENY")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header(
                    "Content-Security-Policy",
                    "default-src 'self'; "
                    "img-src 'self' https: data:; "
                    "media-src 'self' https:; "
                    "frame-src https://www.youtube-nocookie.com https://www.youtube.com; "
                    "style-src 'self' 'unsafe-inline'; "
                    "script-src 'self'; "
                    "connect-src 'self'; "
                    "object-src 'none'; "
                    "frame-ancestors 'none';",
                )
                if extra_headers:
                    for k, v in extra_headers.items():
                        self.send_header(k, v)
                self.end_headers()
                if body:
                    self.wfile.write(body)
            except _DISCONNECT_ERRORS:
                pass

        def _send_json(self, payload: Dict[str, Any], status: int = 200, extra_headers: Optional[Dict[str, str]] = None) -> None:
            self._send_bytes(json.dumps(payload, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8", status=status, extra_headers=extra_headers)

        def _check_host(self) -> bool:
            host = (self.headers.get("Host") or "").strip().lower()
            if host not in allowed_hosts:
                self._send_json({"ok": False, "error": "forbidden_host"}, status=403)
                return False
            return True

        def _has_valid_ui_auth(self) -> bool:
            hdr = (self.headers.get("X-LoveAll-Token") or "").strip()
            if hdr and hmac.compare_digest(hdr, session_token):
                return True
            raw_c = self.headers.get("Cookie") or ""
            if raw_c:
                c = http.cookies.SimpleCookie()
                try:
                    c.load(raw_c)
                    m = c.get("loveall_session")
                    if m and hmac.compare_digest(m.value, session_token):
                        return True
                except http.cookies.CookieError:
                    pass
            return False

        def _has_valid_pairing(self) -> bool:
            got = (self.headers.get("X-LoveAll-Pairing") or "").strip()
            want = store.get_pairing_token()
            return bool(got and want and hmac.compare_digest(got, want))

        def do_OPTIONS(self) -> None:
            if not self._check_host():
                return
            org = (self.headers.get("Origin") or "").strip()
            if self._is_extension_origin():
                self._send_bytes(b"", "text/plain", status=204, extra_headers={
                    "Access-Control-Allow-Origin": org,
                    "Access-Control-Allow-Methods": "POST, GET, OPTIONS",
                    "Access-Control-Allow-Headers": "Content-Type, X-LoveAll-Pairing",
                })
                return
            self._send_bytes(b"", "text/plain", status=403)

        def do_GET(self) -> None:
            if not self._check_host():
                return
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            qs = urllib.parse.parse_qs(parsed.query)
            q = lambda k, d="": (qs.get(k) or [d])[0]

            if path in ("/", "/index.html"):
                raw_idx = read_web_asset("index.html")
                if not raw_idx:
                    self._send_json({"ok": False, "error": "missing_index"}, status=500)
                    return
                rendered = raw_idx.decode("utf-8").replace("__LOVEALL_TOKEN__", session_token).encode("utf-8")
                self._send_bytes(rendered, "text/html; charset=utf-8", extra_headers={
                    "Set-Cookie": f"loveall_session={session_token}; HttpOnly; SameSite=Strict; Path=/"
                })
                return

            if path in ("/app.css", "/app.js", "/manifest.webmanifest"):
                fname = path.lstrip("/")
                data_b = read_web_asset(fname)
                if data_b is not None:
                    ext = Path(fname).suffix.lower()
                    self._send_bytes(data_b, STATIC_TYPES.get(ext, "application/octet-stream"))
                    return

            if path.startswith("/media/"):
                if not self._has_valid_ui_auth():
                    self._send_json({"ok": False, "error": "unauthorized"}, status=401)
                    return
                fname = urllib.parse.unquote(path[len("/media/"):]).strip("/")
                try:
                    fp = safe_child_path(MEDIA_DIR, fname)
                except ValueError:
                    self._send_json({"ok": False, "error": "invalid_path"}, status=403)
                    return
                if fp.is_file():
                    self._send_bytes(fp.read_bytes(), STATIC_TYPES.get(fp.suffix.lower(), "application/octet-stream"))
                    return
                self._send_json({"ok": False, "error": "not_found"}, status=404)
                return

            if path == "/api/extension/ping":
                org = (self.headers.get("Origin") or "").strip()
                cors = {"Access-Control-Allow-Origin": org} if self._is_extension_origin() else None
                if not self._has_valid_pairing():
                    self._send_json({"ok": False, "error": "invalid_pairing_token"}, status=401, extra_headers=cors)
                    return
                self._send_json({"ok": True, "app": "LoveAll", "spaces": [s["space_id"] for s in store.list_spaces()]}, extra_headers=cors)
                return

            if path.startswith("/api/"):
                if not self._has_valid_ui_auth():
                    self._send_json({"ok": False, "error": "unauthorized"}, status=401)
                    return
                allowed = get_allowed_spaces()
                sp = q("space_id", "")

                if path == "/api/bootstrap":
                    with lock_mu:
                        unl = sorted(unlocked_spaces)
                    spaces_meta = []
                    for s in store.list_spaces():
                        s["unlocked"] = (not s["is_locked"]) or (s["space_id"] in unl)
                        spaces_meta.append(s)
                    self._send_json({
                        "ok": True,
                        "app": "LoveAll",
                        "port": port,
                        "pairing_token": store.get_pairing_token(),
                        "spaces": spaces_meta,
                        "stats": store.get_stats(allowed, space_id=sp),
                        "browsers": discover_installed_browsers(),
                        "ai_provider": detect_local_ai_provider(store),
                        "has_tmdb_key": bool(store.get_setting("tmdb_api_key", "")),
                    })
                    return

                if path == "/api/feed":
                    items, total = store.query_items(
                        allowed_spaces=allowed,
                        space_id=sp,
                        platform=q("platform", ""),
                        content_type=q("content_type", ""),
                        origin_kind=q("origin_kind", ""),
                        domain=q("domain", ""),
                        creator=q("creator", ""),
                        cluster_id=q("cluster_id", ""),
                        tag=q("tag", ""),
                        query=q("q", ""),
                        saved_only=q("saved_only", "") in ("1", "true"),
                        reels_only=q("reels_only", "") in ("1", "true"),
                        sort=q("sort", "smart"),
                        offset=max(0, int(q("offset", "0") or 0)),
                        limit=max(1, min(60, int(q("limit", "30") or 30))),
                    )
                    self._send_json({"ok": True, "items": items, "total": total})
                    return

                if path == "/api/ott":
                    rows = store.list_ott_titles(
                        allowed_spaces=allowed,
                        space_id=sp,
                        provider=q("provider", ""),
                        watchlist_only=q("watchlist", "") in ("1", "true"),
                        continue_only=q("continue", "") in ("1", "true"),
                        query=q("q", ""),
                        limit=80,
                    )
                    self._send_json({"ok": True, "titles": rows})
                    return

                if path == "/api/creators":
                    rows = store.list_creators(space_id=sp if sp in allowed else "", platform=q("platform", ""), limit=80)
                    # Strictly filter to allowed spaces
                    rows = [r for r in rows if r["space_id"] in allowed]
                    self._send_json({"ok": True, "creators": rows})
                    return

                if path == "/api/insights":
                    self._send_json({"ok": True, **build_space_insights(store, allowed, space_id=sp)})
                    return

            self._send_json({"ok": False, "error": "not_found"}, status=404)

        def do_POST(self) -> None:
            if not self._check_host():
                return
            path = urllib.parse.urlparse(self.path).path
            org = (self.headers.get("Origin") or "").strip()

            # Read JSON body safely
            try:
                cl = int(self.headers.get("Content-Length") or "0")
            except ValueError:
                self._send_json({"ok": False, "error": "bad_length"}, status=400)
                return
            if cl < 0 or cl > MAX_POST_BYTES:
                self._send_json({"ok": False, "error": "payload_too_large"}, status=413)
                return
            raw_b = self.rfile.read(cl) if cl > 0 else b"{}"
            try:
                body = json.loads(raw_b.decode("utf-8", errors="replace") or "{}")
                if not isinstance(body, dict):
                    raise ValueError("object required")
            except ValueError:
                self._send_json({"ok": False, "error": "invalid_json"}, status=400)
                return

            # Extension localhost pairing endpoint (Cross-Browser: Chrome/Brave/Edge/Firefox/Safari)
            if path == "/api/extension/ingest":
                cors = {"Access-Control-Allow-Origin": org} if self._is_extension_origin() else None
                if org and not self._is_extension_origin() and org not in allowed_origins:
                    self._send_json({"ok": False, "error": "forbidden_origin"}, status=403)
                    return
                if not self._has_valid_pairing():
                    self._send_json({"ok": False, "error": "invalid_pairing_token"}, status=401, extra_headers=cors)
                    return
                res = ingest_browser_event(store, body)
                self._send_json(res, extra_headers=cors)
                return

            # Standard UI API routes require strict same-origin + CSRF token header
            if org and org not in allowed_origins:
                self._send_json({"ok": False, "error": "forbidden_origin"}, status=403)
                return
            hdr_tok = (self.headers.get("X-LoveAll-Token") or "").strip()
            if not (hdr_tok and hmac.compare_digest(hdr_tok, session_token)):
                self._send_json({"ok": False, "error": "missing_or_invalid_token"}, status=401)
                return

            try:
                if path == "/api/item/feedback":
                    item = store.record_feedback(str(body.get("item_id") or ""), str(body.get("action") or ""), float(body.get("watch_s") or 0.0))
                    if not item:
                        self._send_json({"ok": False, "error": "item_not_found"}, status=404)
                        return
                    self._send_json({"ok": True, "item_id": item["item_id"], "status": item["status"], "like_state": item["like_state"]})
                    return

                if path == "/api/ott/action":
                    ok_a = store.update_ott_action(str(body.get("ott_id") or ""), str(body.get("action") or ""))
                    self._send_json({"ok": ok_a})
                    return

                if path == "/api/ott/add":
                    oid = store.upsert_ott_title(body)
                    tmdb_key = str(store.get_setting("tmdb_api_key", "") or "")
                    enr = enrich_ott_with_tmdb(store, body, tmdb_key) if tmdb_key else {"ok": False, "reason": "no_tmdb_key"}
                    self._send_json({"ok": True, "ott_id": oid, "enriched": enr})
                    return

                if path == "/api/connect/youtube":
                    ch = str(body.get("channel") or "").strip()
                    sp = str(body.get("space_id") or "personal")
                    resolved = resolve_youtube_channel_feed(ch)
                    if not resolved:
                        self._send_json({"ok": False, "error": "could_not_resolve_youtube_channel"}, status=400)
                        return
                    feed_u, cid = resolved
                    store.add_rule(sp, "feed_url", feed_u, weight=3.0)
                    res = sync_rss_or_atom_feed(store, feed_u, space_id=sp, max_items=10, platform_hint="youtube")
                    self._send_json({"ok": True, "channel_id": cid, **res})
                    return

                if path == "/api/connect/feed":
                    fu = str(body.get("feed_url") or "").strip()
                    sp = str(body.get("space_id") or "personal")
                    ok_u, reason = validate_public_http_url(fu, resolve_dns=True)
                    if not ok_u:
                        self._send_json({"ok": False, "error": f"invalid_url:{reason}"}, status=400)
                        return
                    store.add_rule(sp, "feed_url", fu, weight=2.5)
                    res = sync_rss_or_atom_feed(store, fu, space_id=sp, max_items=12)
                    self._send_json(res)
                    return

                if path == "/api/connect/browser-sync":
                    bname = str(body.get("browser") or "").strip().lower()
                    days = max(1, min(90, int(body.get("days") or 30)))
                    sp_ovr = str(body.get("space_id") or "").strip()
                    found = discover_installed_browsers()
                    targets = [b for b in found if (not bname or b["browser"] == bname)]
                    results = [sync_browser_profile(store, b, days=days, space_override=sp_ovr) for b in targets]
                    self._send_json({"ok": True, "synced": results})
                    return

                if path == "/api/import":
                    fmt = str(body.get("format") or "").strip().lower()
                    content = str(body.get("content") or "")
                    sp = str(body.get("space_id") or ("entertainment" if fmt == "netflix_csv" else ("work" if fmt == "linkedin_csv" else "personal")))
                    if fmt == "netflix_csv":
                        res = import_netflix_csv(store, content, space_id=sp)
                    elif fmt == "youtube_csv":
                        res = import_youtube_subscriptions_csv(store, content, space_id=sp)
                    elif fmt in ("instagram_json", "facebook_json"):
                        res = import_meta_social_json(store, content, platform=fmt.split("_")[0], space_id=sp)
                    elif fmt == "linkedin_csv":
                        res = import_linkedin_csv(store, content, space_id=sp)
                    elif fmt == "opml":
                        res = import_opml_feeds(store, content, space_id=sp)
                    else:
                        self._send_json({"ok": False, "error": "unsupported_format"}, status=400)
                        return
                    self._send_json(res)
                    return

                if path == "/api/refresh":
                    sp = str(body.get("space_id") or "personal")
                    use_llm = bool(body.get("use_llm", True))
                    res = run_space_refresh_cycle(store, space_id=sp, use_llm=use_llm)
                    self._send_json(res)
                    return

                if path == "/api/spaces/pin":
                    sp = str(body.get("space_id") or "private")
                    pin = str(body.get("pin") or "").strip()
                    ok_p = store.set_space_pin(sp, pin)
                    with lock_mu:
                        if pin:
                            unlocked_spaces.add(sp)
                        else:
                            unlocked_spaces.discard(sp)
                    self._send_json({"ok": ok_p, "space_id": sp, "locked": bool(pin)})
                    return

                if path == "/api/spaces/unlock":
                    sp = str(body.get("space_id") or "private")
                    pin = str(body.get("pin") or "").strip()
                    if store.verify_space_pin(sp, pin):
                        with lock_mu:
                            unlocked_spaces.add(sp)
                        self._send_json({"ok": True, "space_id": sp, "unlocked": True})
                    else:
                        self._send_json({"ok": False, "error": "incorrect_pin"}, status=403)
                    return

                if path == "/api/spaces/lock":
                    sp = str(body.get("space_id") or "private")
                    with lock_mu:
                        unlocked_spaces.discard(sp)
                    self._send_json({"ok": True, "space_id": sp, "unlocked": False})
                    return

                if path == "/api/rules/add":
                    rid = store.add_rule(str(body.get("space_id") or "personal"), str(body.get("rule_type") or "keyword"), str(body.get("value") or ""))
                    self._send_json({"ok": True, "rule_id": rid})
                    return

                if path == "/api/rules/remove":
                    self._send_json({"ok": store.remove_rule(str(body.get("rule_id") or ""))})
                    return

                if path == "/api/settings":
                    if "tmdb_api_key" in body:
                        store.set_setting("tmdb_api_key", str(body.get("tmdb_api_key") or "").strip())
                    if "ai_config" in body and isinstance(body["ai_config"], dict):
                        store.set_setting("ai_config", body["ai_config"])
                    if body.get("rotate_pairing"):
                        store.rotate_pairing_token()
                    self._send_json({"ok": True, "pairing_token": store.get_pairing_token(), "ai_provider": detect_local_ai_provider(store)})
                    return

                self._send_json({"ok": False, "error": "not_found"}, status=404)
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc)[:200]}, status=500)

    return LoveAllHandler


def serve_loveall(
    store: Optional[LoveAllStore] = None,
    *,
    port: int = DEFAULT_PORT,
    enable_scheduler: bool = True,
    stop_event: Optional[threading.Event] = None,
) -> None:
    st = store or LoveAllStore()
    ensure_private_dir(MEDIA_DIR)
    token = secrets.token_urlsafe(32)
    sched = LoveAllScheduler(st)
    if enable_scheduler:
        sched.start()
    server = BoundedHTTPServer((DEFAULT_HOST, port), make_handler(st, token, port), max_workers=8)
    print(json.dumps({
        "ok": True,
        "app": "LoveAll",
        "url": f"http://{DEFAULT_HOST}:{port}/",
        "pairing_token": st.get_pairing_token(),
    }), flush=True)
    if stop_event is not None:
        threading.Thread(target=lambda: (stop_event.wait(), server.shutdown()), daemon=True).start()
    try:
        server.serve_forever(poll_interval=0.5)
    finally:
        sched.stop()
        server.server_close()
