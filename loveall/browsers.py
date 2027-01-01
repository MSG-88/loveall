"""Cross-platform Multi-Browser Adapters (Chrome, Brave, Edge, Firefox, Safari, Opera, Vivaldi, Arc, Eighty) & Live Event Ingestor."""
from __future__ import annotations

import base64
import contextlib
import os
import platform
import re
import shutil
import sqlite3
import tempfile
import time
import urllib.parse
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .config import MEDIA_DIR, ensure_private_dir, load_json_safe, write_bytes_atomic
from .security import (
    ContentFilter,
    base_domain,
    canonical_url,
    is_noise_or_ad_url,
    is_non_target_title,
    is_sensitive_url,
    redact_secrets,
    safe_child_path,
    url_hash,
)
from .storage import LoveAllStore

_CHROMIUM_EPOCH_OFFSET_S = 11644473600

PLATFORM_MAP: Tuple[Tuple[str, str], ...] = (
    ("youtube.com", "youtube"),
    ("youtu.be", "youtube"),
    ("instagram.com", "instagram"),
    ("facebook.com", "facebook"),
    ("fb.watch", "facebook"),
    ("x.com", "x"),
    ("twitter.com", "x"),
    ("linkedin.com", "linkedin"),
    ("reddit.com", "reddit"),
    ("pinterest.", "pinterest"),
    ("netflix.com", "netflix"),
    ("primevideo.com", "prime_video"),
    ("hotstar.com", "jiohotstar"),
    ("tv.apple.com", "apple_tv"),
    ("sonyliv.com", "sonyliv"),
    ("crunchyroll.com", "crunchyroll"),
    ("substack.com", "substack"),
    ("medium.com", "medium"),
)

OTT_PLATFORMS = frozenset({"netflix", "prime_video", "jiohotstar", "apple_tv", "sonyliv", "crunchyroll"})
WORK_DOMAINS = frozenset({
    "linkedin.com", "github.com", "gitlab.com", "stackoverflow.com", "arxiv.org",
    "news.ycombinator.com", "dev.to", "medium.com", "substack.com", "huggingface.co",
})

YT_VID_RE = re.compile(r"(?:youtube\.com/(?:watch\?v=|shorts/|embed/)|youtu\.be/)([A-Za-z0-9_-]{11})")
SEARCH_KEYS = ("q", "query", "search_query", "search", "k", "keyword", "s", "text")


def detect_platform(url: str, hint: str = "") -> str:
    h = str(hint or "").strip().lower()
    if h in ("youtube", "instagram", "facebook", "x", "linkedin", "reddit", "pinterest",
             "netflix", "prime_video", "jiohotstar", "apple_tv", "sonyliv", "crunchyroll", "substack", "rss", "web"):
        return h
    dom = base_domain(url)
    path = (urllib.parse.urlparse(url).path or "").lower()
    if ("amazon." in dom) and ("/gp/video" in path or ("/dp/" in path and "prime" in url.lower())):
        return "prime_video"
    for needle, plat in PLATFORM_MAP:
        if needle.endswith("."):
            if dom.startswith(needle) or f".{needle}" in dom:
                return plat
        elif dom == needle or dom.endswith("." + needle):
            return plat
    return "web"


def default_space_for_url(url: str, platform_name: str = "") -> str:
    plat = platform_name or detect_platform(url)
    dom = base_domain(url)
    if plat in OTT_PLATFORMS:
        return "entertainment"
    if plat == "linkedin" or dom in WORK_DOMAINS:
        return "work"
    return "personal"


def extract_youtube_id(url: str) -> str:
    m = YT_VID_RE.search(str(url or ""))
    return m.group(1) if m else ""


def classify_content_type(url: str, platform_name: str = "", title: str = "") -> str:
    plat = platform_name or detect_platform(url)
    path = (urllib.parse.urlparse(url).path or "").lower()
    if plat in OTT_PLATFORMS:
        return "ott"
    if plat == "youtube":
        return "short" if "/shorts/" in path else ("video" if extract_youtube_id(url) else "channel")
    if plat == "instagram":
        return "reel" if ("/reel/" in path or "/reels/" in path) else "post"
    if plat in ("x", "facebook", "linkedin"):
        return "video" if ("/video" in path or "/watch" in path or "/reel" in path) else "post"
    if plat == "reddit":
        return "community"
    if plat == "pinterest":
        return "gallery"
    if any(seg in path for seg in ("/reel", "/short", "/clip")):
        return "reel"
    if any(seg in path for seg in ("/watch", "/video")):
        return "video"
    return "article" if any(k in path for k in ("/p/", "/post/", "/article/", "/blog/")) else "web"


def extract_search_query(url: str) -> Tuple[str, str]:
    try:
        p = urllib.parse.urlparse(url)
    except ValueError:
        return "", ""
    dom = base_domain(url)
    qs = urllib.parse.parse_qs(p.query or "", keep_blank_values=False)
    for k in SEARCH_KEYS:
        vals = qs.get(k)
        if vals:
            q = re.sub(r"\s+", " ", urllib.parse.unquote_plus(vals[0])).strip()
            if 2 <= len(q) <= 140 and not q.startswith("http"):
                return q, dom
    return "", ""


def discover_installed_browsers() -> List[Dict[str, Any]]:
    """Auto-discover available local browser profiles across Linux, macOS, and Windows (read-only)."""
    home = Path.home()
    sys_name = platform.system().lower()
    candidates: List[Tuple[str, str, Path]] = []

    if sys_name == "linux":
        cfg = home / ".config"
        candidates = [
            ("chrome", "chromium", cfg / "google-chrome" / "Default"),
            ("chromium", "chromium", cfg / "chromium" / "Default"),
            ("brave", "chromium", cfg / "BraveSoftware" / "Brave-Browser" / "Default"),
            ("edge", "chromium", cfg / "microsoft-edge" / "Default"),
            ("vivaldi", "chromium", cfg / "vivaldi" / "Default"),
            ("opera", "chromium", cfg / "opera"),
            ("eighty", "chromium", cfg / "eighty" / "Default"),
            ("firefox", "gecko", home / ".mozilla" / "firefox"),
            ("zen", "gecko", home / ".zen"),
            ("floorp", "gecko", home / ".floorp"),
        ]
    elif sys_name == "darwin":
        app_sup = home / "Library" / "Application Support"
        candidates = [
            ("chrome", "chromium", app_sup / "Google" / "Chrome" / "Default"),
            ("brave", "chromium", app_sup / "BraveSoftware" / "Brave-Browser" / "Default"),
            ("edge", "chromium", app_sup / "Microsoft Edge" / "Default"),
            ("arc", "chromium", app_sup / "Arc" / "User Data" / "Default"),
            ("vivaldi", "chromium", app_sup / "Vivaldi" / "Default"),
            ("opera", "chromium", app_sup / "com.operasoftware.Opera"),
            ("firefox", "gecko", app_sup / "Firefox" / "Profiles"),
            ("safari", "webkit", home / "Library" / "Safari"),
        ]
    elif sys_name == "windows":
        local_app = Path(os.environ.get("LOCALAPPDATA") or str(home / "AppData" / "Local"))
        roam_app = Path(os.environ.get("APPDATA") or str(home / "AppData" / "Roaming"))
        candidates = [
            ("chrome", "chromium", local_app / "Google" / "Chrome" / "User Data" / "Default"),
            ("brave", "chromium", local_app / "BraveSoftware" / "Brave-Browser" / "User Data" / "Default"),
            ("edge", "chromium", local_app / "Microsoft" / "Edge" / "User Data" / "Default"),
            ("vivaldi", "chromium", local_app / "Vivaldi" / "User Data" / "Default"),
            ("opera", "chromium", roam_app / "Opera Software" / "Opera Stable"),
            ("firefox", "gecko", roam_app / "Mozilla" / "Firefox" / "Profiles"),
        ]

    found: List[Dict[str, Any]] = []
    for name, engine, path in candidates:
        if engine == "chromium":
            hist = path / "History"
            if hist.is_file():
                found.append({"browser": name, "engine": engine, "profile_dir": str(path), "history_db": str(hist)})
        elif engine == "gecko" and path.is_dir():
            profs = sorted(path.glob("*/places.sqlite"), key=lambda p: p.stat().st_mtime, reverse=True)
            if profs:
                found.append({"browser": name, "engine": engine, "profile_dir": str(profs[0].parent), "history_db": str(profs[0])})
        elif engine == "webkit":
            hist = path / "History.db"
            if hist.is_file():
                found.append({"browser": name, "engine": engine, "profile_dir": str(path), "history_db": str(hist)})
    return found


def _safe_copy_sqlite(src: Path, dst: Path) -> bool:
    if not src.is_file():
        return False
    try:
        shutil.copy2(src, dst)
        for ext in ("-wal", "-shm"):
            side = Path(str(src) + ext)
            if side.is_file():
                shutil.copy2(side, Path(str(dst) + ext))
        return dst.is_file() and dst.stat().st_size > 0
    except OSError:
        return False


def sync_browser_profile(
    store: LoveAllStore,
    browser_info: Dict[str, Any],
    *,
    days: int = 30,
    space_override: str = "",
) -> Dict[str, Any]:
    """Read-only import of visits, searches, OTT pages & YouTube/social URLs from ANY supported browser."""
    engine = browser_info.get("engine") or "chromium"
    bname = browser_info.get("browser") or "browser"
    hist_path = Path(browser_info.get("history_db") or "")
    if not hist_path.is_file():
        return {"ok": False, "browser": bname, "error": "history_not_found"}

    cfilter = ContentFilter()
    visits_n = 0
    items_n = 0
    ott_n = 0
    searches_n = 0

    with tempfile.TemporaryDirectory(prefix="loveall-br-") as td:
        snap = Path(td) / hist_path.name
        if not _safe_copy_sqlite(hist_path, snap):
            return {"ok": False, "browser": bname, "error": "snapshot_failed"}

        rows_raw: List[Tuple[str, str, int, float]] = []
        with contextlib.closing(sqlite3.connect(str(snap), timeout=8.0)) as con:
            if engine == "chromium":
                cutoff_us = int((time.time() - max(1, days) * 86400 + _CHROMIUM_EPOCH_OFFSET_S) * 1_000_000)
                for u, t, vc, lvt in con.execute(
                    "SELECT url, title, visit_count, last_visit_time FROM urls WHERE last_visit_time >= ? ORDER BY last_visit_time DESC LIMIT 1500",
                    (cutoff_us,),
                ):
                    ts = (float(lvt or 0) / 1_000_000.0) - _CHROMIUM_EPOCH_OFFSET_S
                    rows_raw.append((str(u or ""), str(t or ""), int(vc or 1), ts if ts > 946684800 else time.time()))
            elif engine == "gecko":
                cutoff_us = int((time.time() - max(1, days) * 86400) * 1_000_000)
                for u, t, vc, lvd in con.execute(
                    "SELECT url, title, visit_count, last_visit_date FROM moz_places WHERE url LIKE 'http%' AND last_visit_date >= ? ORDER BY last_visit_date DESC LIMIT 1500",
                    (cutoff_us,),
                ):
                    ts = float(lvd or 0) / 1_000_000.0 if lvd else time.time()
                    rows_raw.append((str(u or ""), str(t or ""), int(vc or 1), ts))
            elif engine == "webkit":
                # Safari CoreData epoch starts 2001-01-01
                cutoff_cd = (time.time() - max(1, days) * 86400) - 978307200
                for u, t, vc, vt in con.execute(
                    """
                    SELECT i.url, v.title, i.visit_count, v.visit_time
                    FROM history_items i JOIN history_visits v ON v.history_item = i.id
                    WHERE v.visit_time >= ? ORDER BY v.visit_time DESC LIMIT 1500
                    """,
                    (cutoff_cd,),
                ):
                    rows_raw.append((str(u or ""), str(t or ""), int(vc or 1), float(vt or 0) + 978307200))

        for raw_u, raw_t, vc, ts in rows_raw:
            title = redact_secrets(raw_t.strip())
            if not raw_u or is_sensitive_url(raw_u) or is_noise_or_ad_url(raw_u) or is_non_target_title(title):
                continue
            if cfilter.is_blocked_domain(raw_u) or cfilter.match_text(f"{raw_u} {title}")[0]:
                continue
            plat = detect_platform(raw_u)
            sp = space_override or default_space_for_url(raw_u, plat)
            ct = classify_content_type(raw_u, plat, title)
            q, eng = extract_search_query(raw_u)
            if q and not cfilter.match_text(q)[0]:
                store.upsert_search(sp, redact_secrets(q), engine=eng, domain=base_domain(raw_u), count=vc, ts=ts)
                searches_n += 1
            cu = canonical_url(raw_u)
            if not cu:
                continue
            store.upsert_visit({
                "space_id": sp, "url": cu, "platform": plat, "content_type": ct,
                "title": title, "browser_source": bname, "visit_count": vc, "last_seen": ts, "first_seen": ts,
            })
            visits_n += 1

            # Surface high-value YouTube & OTT entries automatically into the Unified Portal
            if plat == "youtube":
                vid = extract_youtube_id(raw_u)
                if vid and title:
                    store.upsert_item({
                        "space_id": sp, "url": cu, "platform": "youtube", "content_type": ct,
                        "origin_kind": "browser_sync", "title": title.replace(" - YouTube", "").strip(),
                        "embed_url": f"https://www.youtube-nocookie.com/embed/{vid}",
                        "thumb_url": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg",
                        "tags": ["youtube", ct], "score": 7.4, "published_at": ts,
                    })
                    items_n += 1
            elif plat in OTT_PLATFORMS and title and len(title) >= 4:
                clean_ott = re.sub(r"\s*[-|]\s*(?:Netflix|Prime Video|Amazon|Hotstar|Disney\+ Hotstar|JioHotstar|Apple TV\+|SonyLIV).*$", "", title, flags=re.I).strip()
                if clean_ott and clean_ott.lower() not in ("home", "browse", "watch", "netflix", "prime video", "hotstar", "jiohotstar"):
                    store.upsert_ott_title({
                        "space_id": sp, "provider": plat, "title": clean_ott,
                        "resume_url": cu, "last_watched_at": ts,
                    })
                    ott_n += 1

    return {"ok": True, "browser": bname, "visits": visits_n, "items": items_n, "ott_titles": ott_n, "searches": searches_n}


def _save_inline_preview(item_key: str, poster_data: str) -> str:
    prefix = "data:image/jpeg;base64,"
    if not poster_data or not poster_data.startswith(prefix) or len(poster_data) > 280_000:
        return ""
    try:
        raw = base64.b64decode(poster_data[len(prefix):], validate=True)
    except Exception:
        return ""
    if len(raw) < 400 or len(raw) > 260_000 or not raw.startswith(b"\xff\xd8\xff"):
        return ""
    dst = safe_child_path(MEDIA_DIR, f"prev_{item_key}.jpg")
    write_bytes_atomic(dst, raw, mode=0o600)
    return dst.name


def ingest_browser_event(store: LoveAllStore, event: Dict[str, Any]) -> Dict[str, Any]:
    """Ingest live passive Social, OTT, Creator & Open-Web events from the Cross-Browser WebExtension."""
    raw_url = str(event.get("page_url") or event.get("url") or "").strip()
    title = redact_secrets(str(event.get("title") or "").strip()[:240])
    ev_type = str(event.get("event_type") or "visit").strip().lower()[:32]

    if not raw_url or is_sensitive_url(raw_url) or is_noise_or_ad_url(raw_url) or is_non_target_title(title):
        return {"ok": True, "ignored": "sensitive_or_noise"}

    plat = detect_platform(raw_url, str(event.get("platform") or ""))
    req_space = str(event.get("space_id") or "").strip().lower()
    space_id = req_space if req_space in ("personal", "entertainment", "work", "private") else default_space_for_url(raw_url, plat)

    rules = store.list_rules(space_id)
    cfilter = ContentFilter(
        extra_tags=[r["value"] for r in rules if r["rule_type"] == "blocked_tag"],
        extra_domains=[r["value"] for r in rules if r["rule_type"] == "blocked_domain"],
    )
    summary = redact_secrets(str(event.get("summary") or "").strip()[:420])
    if cfilter.is_blocked_domain(raw_url) or cfilter.match_text(f"{raw_url} {title} {summary}")[0]:
        return {"ok": True, "ignored": "filtered"}

    cu = canonical_url(raw_url)
    if not cu:
        return {"ok": True, "ignored": "invalid_url"}

    ct = str(event.get("content_type") or "").strip().lower() or classify_content_type(cu, plat, title)
    dwell_s = max(0.0, min(7200.0, float(event.get("dwell_s") or 0.0)))
    video_s = max(0.0, min(7200.0, float(event.get("video_s") or 0.0)))
    scroll_pct = max(0.0, min(100.0, float(event.get("scroll_pct") or 0.0)))
    liked = bool(event.get("liked"))
    creator_handle = redact_secrets(str(event.get("creator_handle") or event.get("creator") or "").strip()[:80])
    creator_name = redact_secrets(str(event.get("creator_name") or creator_handle).strip()[:100])
    tags = [str(t).strip().lower()[:48] for t in (event.get("tags") or []) if str(t).strip() and not cfilter.match_text(str(t))[0]][:12]

    store.upsert_visit({
        "space_id": space_id, "url": cu, "platform": plat, "content_type": ct,
        "title": title, "browser_source": str(event.get("browser") or "extension")[:24],
        "dwell_s": dwell_s, "video_s": video_s, "scroll_pct": scroll_pct,
        "bookmarked": liked or ev_type == "manual_save", "tags": tags,
    })
    store.log_pattern(space_id, ev_type, plat, base_domain(cu), ct, dwell_s=dwell_s, video_s=video_s, meta={"liked": liked})

    search_q = redact_secrets(str(event.get("search_query") or "").strip()[:160])
    if not search_q:
        search_q, _ = extract_search_query(raw_url)
    if search_q and not cfilter.match_text(search_q)[0]:
        store.upsert_search(space_id, search_q, engine=plat, domain=base_domain(cu))

    # Creator / Following Graph Capture
    if creator_handle:
        store.upsert_creator({
            "space_id": space_id,
            "handle": creator_handle,
            "display_name": creator_name,
            "platform": plat,
            "profile_url": str(event.get("creator_url") or "")[:512],
            "feed_url": str(event.get("creator_feed_url") or "")[:512],
            "relationship": str(event.get("relationship") or ("subscribed" if plat == "youtube" else "following")),
            "affinity_score": 7.5 if liked else 6.5,
        })

    # Dedicated OTT Streaming Progress / Watchlist Capture (Zero DRM Bypass!)
    ott_id = ""
    if plat in OTT_PLATFORMS or ev_type == "ott_session":
        ott_meta = event.get("ott") if isinstance(event.get("ott"), dict) else {}
        ott_title = redact_secrets(str(ott_meta.get("title") or title).strip()[:180])
        ott_title = re.sub(r"\s*[-|]\s*(?:Netflix|Prime Video|Amazon|Hotstar|Disney\+ Hotstar|JioHotstar|Apple TV\+|SonyLIV).*$", "", ott_title, flags=re.I).strip()
        if ott_title and len(ott_title) >= 2:
            poster_rel = _save_inline_preview(f"ott_{url_hash(cu)[:12]}", str(event.get("poster_data") or ""))
            ott_id = store.upsert_ott_title({
                "space_id": space_id,
                "provider": plat if plat in OTT_PLATFORMS else str(ott_meta.get("provider") or "ott"),
                "external_id": str(ott_meta.get("external_id") or "")[:80],
                "title": ott_title,
                "media_kind": str(ott_meta.get("media_kind") or "series"),
                "season": int(ott_meta.get("season") or 0),
                "episode": int(ott_meta.get("episode") or 0),
                "episode_title": redact_secrets(str(ott_meta.get("episode_title") or "")[:160]),
                "progress_pct": float(ott_meta.get("progress_pct") or 0.0),
                "position_s": float(ott_meta.get("position_s") or 0.0),
                "duration_s": float(ott_meta.get("duration_s") or event.get("duration_s") or 0.0),
                "in_watchlist": bool(ott_meta.get("in_watchlist") or ev_type == "manual_save"),
                "rating_state": 1 if liked else 0,
                "genres": ott_meta.get("genres") or tags[:6],
                "overview": summary,
                "poster_url": str(event.get("poster_url") or "")[:1024],
                "poster_rel": poster_rel,
                "resume_url": cu,
            })

    # Social / YouTube / Open-Web Content Capture
    item_id = ""
    if ev_type in ("media_capture", "manual_save", "social_post", "bookmark") and plat not in OTT_PLATFORMS:
        uh = url_hash(cu)
        thumb_rel = _save_inline_preview(uh[:14], str(event.get("poster_data") or ""))
        embed_u = ""
        thumb_u = str(event.get("poster_url") or "")[:1024]
        if plat == "youtube":
            vid = extract_youtube_id(cu)
            if vid:
                embed_u = f"https://www.youtube-nocookie.com/embed/{vid}"
                if not thumb_u:
                    thumb_u = f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"
        score = min(9.8, 7.2 + (1.3 if liked else 0.0) + min(1.0, video_s / 20.0))
        item_id, _ = store.upsert_item({
            "space_id": space_id,
            "url": cu,
            "platform": plat,
            "content_type": ct,
            "origin_kind": "captured",
            "title": title or cu,
            "summary": summary,
            "creator_handle": creator_handle,
            "creator_name": creator_name,
            "embed_url": embed_u,
            "thumb_url": thumb_u,
            "thumb_rel": thumb_rel,
            "media_urls": event.get("media_urls") or [],
            "tags": tags,
            "duration_s": float(event.get("duration_s") or 0.0),
            "aspect_ratio": float(event.get("aspect_ratio") or 0.0),
            "score": score,
            "like_state": 1 if liked else 0,
            "status": "saved" if ev_type == "manual_save" else "fresh",
        })

    # Self-learn open websites from live browser DOM hints (search template + RSS feeds)
    dom = base_domain(cu)
    if plat == "web" and dom and not cfilter.is_blocked_domain(dom):
        s_tpl = str(event.get("site_search_template") or "").strip()[:300]
        s_rss = [str(u) for u in (event.get("site_rss_urls") or []) if str(u).startswith(("http://", "https://"))][:3]
        store.upsert_learned_site(
            space_id, dom,
            site_kind=ct,
            search_template=s_tpl if (s_tpl and base_domain(s_tpl) == dom) else "",
            rss_urls=s_rss,
            sample_urls=[cu],
            affinity_score=6.8 if liked else 6.0,
        )

    return {"ok": True, "space_id": space_id, "platform": plat, "item_id": item_id, "ott_id": ott_id}
