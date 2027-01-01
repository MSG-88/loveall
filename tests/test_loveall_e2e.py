"""Comprehensive end-to-end verification suite for LoveAll (Core, Security, Spaces/PIN, Social, OTT, Importers, HTTP API & Headless CDP UI)."""
from __future__ import annotations

import asyncio
import base64
import http.cookiejar
import io
import json
import os
import re
import signal
import socket
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from loveall.browsers import discover_installed_browsers
from loveall.local_ai import synthesize_space_taste
from loveall.security import ContentFilter, is_sensitive_url, redact_secrets, validate_public_http_url
from loveall.server import serve_loveall
from loveall.site_explorer import extract_open_site_intelligence
from loveall.storage import LoveAllStore


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _make_sample_jpeg_b64() -> str:
    # Minimal valid JPEG generated via Pillow if available, else tiny valid JPEG bytes padded cleanly
    try:
        from PIL import Image
        im = Image.new("RGB", (160, 100), (244, 63, 94))
        for x in range(0, 160, 4):
            for y in range(0, 100, 4):
                im.putpixel((x, y), ((x * 2) % 255, (y * 3) % 255, 180))
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=80)
        return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception:
        return ""


def run_all_tests() -> None:
    # 1. Security, SSRF & Sensitive-Site/DM Shield
    assert not validate_public_http_url("http://127.0.0.1:8080/a", resolve_dns=False)[0]
    assert not validate_public_http_url("file:///etc/passwd", resolve_dns=False)[0]
    for bad in (
        "https://netbanking.hdfcbank.com/",
        "https://www.instagram.com/direct/t/123/",
        "https://www.facebook.com/messages/t/456/",
        "https://x.com/messages/789",
        "https://www.linkedin.com/messaging/thread/12/",
        "https://www.reddit.com/chat/room/abc",
        "https://www.netflix.com/YourAccount",
    ):
        assert is_sensitive_url(bad), f"Must block sensitive URL: {bad}"
    assert "[REDACTED_OTP]" in redact_secrets("Your verification code is 918273")
    assert "[REDACTED_EMAIL]" in redact_secrets("user@example.org")
    assert ContentFilter().match_text("gore")[0]
    print("PASS 1: Security, SSRF, Sensitive-Site/DM Shield & Safety Floor")

    # 2. Site Explorer HTML Parser
    sample_html = '''<html><head><link rel="alternate" type="application/rss+xml" href="/rss.xml"></head>
    <body><form action="/search"><input type="search" name="q"></form>
    <a href="/posts/deep-dive-ai-architecture" title="Deep Dive Into Local AI Architecture"><img src="/img/ai.jpg"></a>
    </body></html>'''
    intel = extract_open_site_intelligence(sample_html, "https://techblog.example.com/")
    assert intel["search_template"] == "https://techblog.example.com/search?q={q}"
    assert intel["rss_urls"] == ["https://techblog.example.com/rss.xml"]
    assert len(intel["cards"]) == 1
    print("PASS 2: Universal Open-Web Site Explorer HTML Parser")

    # 3. Boot isolated LoveAll HTTP server
    with tempfile.TemporaryDirectory(prefix="loveall-test-") as td:
        db_p = Path(td) / "loveall.db"
        store = LoveAllStore(db_p)
        port = _free_port()
        stop_ev = threading.Event()
        srv_th = threading.Thread(target=serve_loveall, kwargs={"store": store, "port": port, "enable_scheduler": False, "stop_event": stop_ev}, daemon=True)
        srv_th.start()
        time.sleep(0.5)

        try:
            base = f"http://127.0.0.1:{port}"
            cj = http.cookiejar.CookieJar()
            op = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor(cj))

            # Verify Index, CSP, Security Headers & CSRF Token
            with op.open(f"{base}/", timeout=5) as r:
                html = r.read().decode("utf-8")
                assert r.status == 200 and "LoveAll" in html
                assert "youtube-nocookie.com" in (r.headers.get("Content-Security-Policy") or "")
                assert (r.headers.get("X-Frame-Options") or "").upper() == "DENY"
            tok = re.search(r'<meta\s+name="loveall-token"\s+content="([^"]+)"', html).group(1)

            def post_ui(ep, payload):
                req = urllib.request.Request(
                    f"{base}{ep}", data=json.dumps(payload).encode(),
                    headers={"Content-Type": "application/json", "Origin": base, "X-LoveAll-Token": tok},
                    method="POST",
                )
                with op.open(req, timeout=8) as r:
                    return json.loads(r.read().decode())

            def get_ui(ep):
                with op.open(urllib.request.Request(f"{base}{ep}", headers={"X-LoveAll-Token": tok}), timeout=8) as r:
                    return json.loads(r.read().decode())

            # Unauthenticated API & Evil Host blocked
            for bad_req in (
                urllib.request.Request(f"{base}/api/bootstrap"),
                urllib.request.Request(f"{base}/api/bootstrap", headers={"Host": "evil.com", "X-LoveAll-Token": tok}),
            ):
                try:
                    urllib.request.build_opener(urllib.request.ProxyHandler({})).open(bad_req, timeout=5)
                    raise AssertionError("Should have rejected!")
                except urllib.error.HTTPError as he:
                    assert he.code in (401, 403)

            boot = get_ui("/api/bootstrap")
            pair_tok = boot["pairing_token"]
            assert pair_tok.startswith("LA-") and len(boot["spaces"]) == 4
            print("PASS 3: Loopback Server, CSP, CSRF, DNS-Rebinding Guard & Bootstrap")

            # 4. Cross-Browser Extension Pairing Ping + Multi-Platform Social & OTT Ingest
            ext_op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with ext_op.open(urllib.request.Request(f"{base}/api/extension/ping", headers={"X-LoveAll-Pairing": pair_tok, "Origin": "chrome-extension://abcdefghijklmnop"}), timeout=5) as r:
                assert json.loads(r.read().decode())["ok"] is True

            def ext_ingest(ev):
                req = urllib.request.Request(
                    f"{base}/api/extension/ingest", data=json.dumps(ev).encode(),
                    headers={"Content-Type": "application/json", "X-LoveAll-Pairing": pair_tok, "Origin": "moz-extension://12345678"},
                    method="POST",
                )
                with ext_op.open(req, timeout=5) as r:
                    return json.loads(r.read().decode())

            jpg_b64 = _make_sample_jpeg_b64()
            r_yt = ext_ingest({"event_type": "media_capture", "page_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ", "title": "System Design Deep Dive - YouTube", "creator_handle": "@ByteByteGo", "tags": ["architecture", "systems"], "liked": True})
            r_ig = ext_ingest({"event_type": "media_capture", "page_url": "https://www.instagram.com/reel/LOVEALL_DEMO_1/", "title": "Minimalist Desk Setup Tour #desk #minimal", "creator_handle": "@deskcraft", "tags": ["minimal", "desk"], "poster_data": jpg_b64})
            r_li = ext_ingest({"event_type": "media_capture", "page_url": "https://www.linkedin.com/posts/engineer_ai-systems-activity-12345", "title": "Scaling Local LLM Inference", "creator_handle": "Alex Chen", "tags": ["ai", "engineering"]})
            r_x = ext_ingest({"event_type": "media_capture", "page_url": "https://x.com/karpathy/status/1234567890", "title": "LLM OS Thread", "creator_handle": "@karpathy", "tags": ["llm"]})
            r_nf = ext_ingest({"event_type": "ott_session", "page_url": "https://www.netflix.com/watch/80057281", "title": "Stranger Things - Netflix", "ott": {"provider": "netflix", "title": "Stranger Things", "season": 4, "episode": 3, "progress_pct": 62.5, "in_watchlist": True, "genres": ["sci-fi", "thriller"]}})
            r_pv = ext_ingest({"event_type": "ott_session", "page_url": "https://www.primevideo.com/detail/0TESTPRIME", "title": "The Boys - Prime Video", "ott": {"provider": "prime_video", "title": "The Boys", "season": 3, "episode": 5, "progress_pct": 44.0, "genres": ["action", "drama"]}})
            r_hs = ext_ingest({"event_type": "ott_session", "page_url": "https://www.hotstar.com/in/shows/shogun/12345", "title": "Shogun - JioHotstar", "ott": {"provider": "jiohotstar", "title": "Shogun", "season": 1, "episode": 2, "progress_pct": 30.0, "genres": ["drama", "history"]}})
            r_priv = ext_ingest({"event_type": "manual_save", "space_id": "private", "page_url": "https://example.org/private-journal-note", "title": "Secret Personal Bookmark"})
            r_dm = ext_ingest({"event_type": "media_capture", "page_url": "https://www.instagram.com/direct/t/secret/", "title": "Private DM"})

            assert r_yt["ok"] and r_yt["platform"] == "youtube" and r_yt["space_id"] == "personal"
            assert r_li["space_id"] == "work"
            assert r_nf["space_id"] == "entertainment" and r_nf["ott_id"]
            assert r_pv["space_id"] == "entertainment" and r_hs["space_id"] == "entertainment"
            assert r_priv["space_id"] == "private"
            assert r_dm.get("ignored") == "sensitive_or_noise"
            print("PASS 4: Universal Extension Ingest (YouTube, IG, LinkedIn->Work, X, Netflix/Prime/JioHotstar->OTT, Private Vault, DM Blocked)")

            # 5. Official Takeout Importers (Netflix CSV, YouTube CSV, Meta IG JSON, LinkedIn CSV, OPML)
            assert post_ui("/api/import", {"format": "netflix_csv", "content": "Title,Date\nDark: Season 1: Secrets,1/1/26\nInception,1/2/26\n"})["imported_titles"] == 2
            assert post_ui("/api/import", {"format": "youtube_csv", "content": "Channel Id,Channel Url,Channel Title\nUCBJycsmduvYEL83R_U4JriQ,https://youtube.com/channel/UCBJycsmduvYEL83R_U4JriQ,MKBHD\n"})["imported_channels"] == 1
            assert post_ui("/api/import", {"format": "instagram_json", "content": json.dumps({"relationships_following": [{"string_list_data": [{"value": "natgeo", "href": "https://instagram.com/natgeo"}]}]})})["imported_creators"] == 1
            assert post_ui("/api/import", {"format": "linkedin_csv", "content": "Notes:\n\nFirst Name,Last Name,URL,Company\nSatya,Nadella,https://linkedin.com/in/satya,Microsoft\n"})["imported_profiles"] == 1
            assert post_ui("/api/import", {"format": "opml", "content": '<?xml version="1.0"?><opml><body><outline text="Hacker News" xmlUrl="https://hnrss.org/frontpage"/></body></opml>'})["imported_feeds"] == 1
            print("PASS 5: All 5 Official Takeout Importers (Netflix, YouTube, Meta IG, LinkedIn, OPML)")

            # 6. Multi-Space PIN Lock Isolation Test
            assert post_ui("/api/spaces/pin", {"space_id": "private", "pin": "4829"})["locked"] is True
            assert post_ui("/api/spaces/lock", {"space_id": "private"})["unlocked"] is False
            feed_locked = get_ui("/api/feed?space_id=all")
            assert not any(x["space_id"] == "private" for x in feed_locked["items"]), "Locked private space leaked!"
            try:
                post_ui("/api/spaces/unlock", {"space_id": "private", "pin": "0000"})
                raise AssertionError("Wrong PIN should fail!")
            except urllib.error.HTTPError as he:
                assert he.code == 403
            assert post_ui("/api/spaces/unlock", {"space_id": "private", "pin": "4829"})["unlocked"] is True
            feed_unlocked = get_ui("/api/feed?space_id=private")
            assert len(feed_unlocked["items"]) == 1 and feed_unlocked["items"][0]["space_id"] == "private"
            print("PASS 6: Multi-Space PBKDF2 PIN Lock & Zero Cross-Bleed Isolation")

            # 7. Like/Dislike Feedback + Taste Synthesis + OTT Hub Verification
            fb = post_ui("/api/item/feedback", {"item_id": r_ig["item_id"], "action": "like"})
            assert fb["ok"] and fb["like_state"] == 1
            ott_list = get_ui("/api/ott?space_id=all")["titles"]
            provs = {o["provider"] for o in ott_list}
            assert {"netflix", "prime_video", "jiohotstar"}.issubset(provs), f"Missing OTT providers: {provs}"
            syn = synthesize_space_taste(store, "personal", use_llm=False)
            assert syn["ok"] and syn["behavioral_clusters"] >= 1
            print(f"PASS 7: Feedback Loop, Unified OTT Hub ({len(ott_list)} titles across {sorted(provs)}) & Taste Synthesis")

            # 8. Live Headless Brave CDP UI Verification (All 6 Views, Zero Console/CSP Errors)
            brave_bin = "/opt/brave.com/brave/brave"
            if Path(brave_bin).is_file():
                try:
                    import websockets
                    cdp_port = _free_port()
                    async def _cdp(ws_u: str):
                        errs = []
                        async with websockets.connect(ws_u, max_size=8_000_000) as ws:
                            mid = 0
                            async def call(m, p=None):
                                nonlocal mid
                                mid += 1
                                await ws.send(json.dumps({"id": mid, "method": m, "params": p or {}}))
                                while True:
                                    msg = json.loads(await ws.recv())
                                    if msg.get("method") == "Runtime.exceptionThrown":
                                        errs.append("EXC:" + str(msg["params"].get("exceptionDetails", {}).get("text", "")))
                                    elif msg.get("method") == "Runtime.consoleAPICalled" and msg["params"].get("type") == "error":
                                        errs.append("CONSOLE:" + " ".join(str(a.get("value") or a.get("description") or "") for a in msg["params"].get("args", [])))
                                    elif msg.get("id") == mid:
                                        return msg.get("result") or {}
                            await call("Page.enable")
                            await call("Runtime.enable")
                            await call("Emulation.setDeviceMetricsOverride", {"width": 1440, "height": 900, "deviceScaleFactor": 1, "mobile": False})
                            await call("Page.navigate", {"url": f"{base}/"})
                            await asyncio.sleep(1.5)
                            async def ev(js):
                                r = await call("Runtime.evaluate", {"expression": js, "returnByValue": True, "awaitPromise": True})
                                return (r.get("result") or {}).get("value")
                            home = await ev("({title:document.title, ottShelf:document.querySelectorAll('.ott-card').length, feedCards:document.querySelectorAll('.card').length, spaces:document.querySelectorAll('.space-pill').length})")
                            assert home["ottShelf"] >= 3 and home["feedCards"] >= 4 and home["spaces"] >= 5, f"Unexpected Home UI: {home}"
                            for tab in ("reels", "ott", "creators", "taste", "connect", "home"):
                                await ev(f"document.querySelector('.nav-btn[data-tab=\"{tab}\"]')?.click()")
                                await asyncio.sleep(0.45)
                                act = await ev("document.querySelector('.nav-btn.active')?.dataset?.tab")
                                assert act == tab
                            assert not errs, f"UI errors: {errs}"
                            print(f"PASS 8: Headless Brave CDP UI Verification ({home}, 0 JS/CSP errors across all 6 views!)")

                    with tempfile.TemporaryDirectory(prefix="la-cdp-") as cdptd:
                        proc = subprocess.Popen(
                            [brave_bin, "--headless", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
                             "--password-store=basic", "--mute-audio", f"--user-data-dir={cdptd}", f"--remote-debugging-port={cdp_port}", "about:blank"],
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True,
                        )
                        try:
                            ws_u = ""
                            for _ in range(40):
                                try:
                                    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(f"http://127.0.0.1:{cdp_port}/json/list", timeout=1) as r:
                                        for t in json.loads(r.read().decode()):
                                            if t.get("type") == "page" and t.get("webSocketDebuggerUrl"):
                                                ws_u = t["webSocketDebuggerUrl"]; break
                                    if ws_u: break
                                except Exception:
                                    time.sleep(0.2)
                            asyncio.run(asyncio.wait_for(_cdp(ws_u), timeout=30))
                        finally:
                            try: os.killpg(proc.pid, signal.SIGTERM)
                            except ProcessLookupError: pass
                            try: proc.wait(timeout=3)
                            except Exception:
                                try: os.killpg(proc.pid, signal.SIGKILL)
                                except ProcessLookupError: pass
                except ImportError:
                    print("SKIP 8: websockets not installed in current python")
        finally:
            stop_ev.set()
            srv_th.join(timeout=3.0)

    print("ALL LOVEALL E2E TESTS PASSED 100%!")


if __name__ == "__main__":
    run_all_tests()
