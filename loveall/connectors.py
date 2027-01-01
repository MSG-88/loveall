"""Official Zero-Quota Connectors: YouTube Channel RSS, Reddit/Substack/Web RSS & TMDB/OMDb Public OTT Enrichment."""
from __future__ import annotations

import email.utils
import html
import json
import re
import time
import urllib.parse
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional, Tuple

from .browsers import detect_platform, extract_youtube_id
from .security import ContentFilter, base_domain, canonical_url, redact_secrets, safe_http_fetch
from .storage import LoveAllStore

YT_CHANNEL_ID_RE = re.compile(r'"(?:channelId|externalId)":"(UC[A-Za-z0-9_-]{22})"')


def resolve_youtube_channel_feed(channel_input: str) -> Optional[Tuple[str, str]]:
    """Resolve a YouTube channel ID (UC...), @handle, or URL into its official zero-quota Atom feed URL."""
    raw = str(channel_input or "").strip()
    if not raw:
        return None
    if re.fullmatch(r"UC[A-Za-z0-9_-]{22}", raw):
        return f"https://www.youtube.com/feeds/videos.xml?channel_id={raw}", raw
    if "feeds/videos.xml?channel_id=" in raw:
        m = re.search(r"channel_id=(UC[A-Za-z0-9_-]{22})", raw)
        if m:
            return raw, m.group(1)
    url = raw if raw.startswith(("http://", "https://")) else f"https://www.youtube.com/{raw if raw.startswith('@') else '@' + raw}"
    st, body, _, _ = safe_http_fetch(url, timeout_s=10.0, max_bytes=350_000)
    if st == 200 and body:
        m = YT_CHANNEL_ID_RE.search(body.decode("utf-8", errors="replace"))
        if m:
            cid = m.group(1)
            return f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}", cid
    return None


def _parse_pub_ts(raw_date: str) -> float:
    if not raw_date:
        return time.time()
    try:
        dt = email.utils.parsedate_to_datetime(raw_date)
        return dt.timestamp()
    except Exception:
        pass
    try:
        import datetime as _dt
        return _dt.datetime.fromisoformat(raw_date.replace("Z", "+00:00")).timestamp()
    except Exception:
        return time.time()


def sync_rss_or_atom_feed(
    store: LoveAllStore,
    feed_url: str,
    *,
    space_id: str = "personal",
    max_items: int = 12,
    platform_hint: str = "",
) -> Dict[str, Any]:
    """Fetch any official RSS/Atom feed (YouTube Channel, Substack, Reddit .rss, Podcast, Blog, News)."""
    st, body, _, final_u = safe_http_fetch(feed_url, timeout_s=14.0, max_bytes=900_000)
    if st != 200 or not body:
        return {"ok": False, "feed_url": feed_url, "status": st, "added": 0}

    rules = store.list_rules(space_id)
    cfilter = ContentFilter(
        extra_tags=[r["value"] for r in rules if r["rule_type"] == "blocked_tag"],
        extra_domains=[r["value"] for r in rules if r["rule_type"] == "blocked_domain"],
    )

    try:
        root = ET.fromstring(body)
    except ET.ParseError as exc:
        return {"ok": False, "feed_url": feed_url, "error": f"xml:{exc}", "added": 0}

    ns = {
        "atom": "http://www.w3.org/2005/Atom",
        "yt": "http://www.youtube.com/xml/schemas/2015",
        "media": "http://search.yahoo.com/mrss/",
    }

    added = 0
    feed_title = ""
    t_el = root.find("channel/title") or root.find("atom:title", ns) or root.find("title")
    if t_el is not None and t_el.text:
        feed_title = redact_secrets(t_el.text.strip()[:100])

    # Handle both RSS <item> and Atom <entry> (including YouTube Channel Atom feeds!)
    entries = list(root.findall(".//item"))[:max_items] or list(root.findall("atom:entry", ns))[:max_items] or list(root.findall(".//entry"))[:max_items]
    for ent in entries:
        title_el = ent.find("title") or ent.find("atom:title", ns)
        title = redact_secrets(html.unescape((title_el.text or "").strip())) if title_el is not None else ""

        link = ""
        l_el = ent.find("link") or ent.find("atom:link", ns)
        if l_el is not None:
            link = (l_el.get("href") or l_el.text or "").strip()
        if not link or not title:
            continue
        if cfilter.is_blocked_domain(link) or cfilter.match_text(title)[0]:
            continue

        plat = platform_hint or detect_platform(link)
        vid = extract_youtube_id(link)
        embed_u = f"https://www.youtube-nocookie.com/embed/{vid}" if vid else ""

        thumb = ""
        m_thumb = ent.find("media:group/media:thumbnail", ns) or ent.find("media:thumbnail", ns) or ent.find("enclosure")
        if m_thumb is not None:
            thumb = (m_thumb.get("url") or "").strip()
        if not thumb and vid:
            thumb = f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"

        desc_el = ent.find("media:group/media:description", ns) or ent.find("description") or ent.find("atom:summary", ns) or ent.find("summary")
        summary = redact_secrets(re.sub(r"<[^>]+>", " ", html.unescape(desc_el.text or "")).strip()[:360]) if desc_el is not None else ""

        pub_el = ent.find("pubDate") or ent.find("atom:published", ns) or ent.find("published") or ent.find("atom:updated", ns)
        pub_ts = _parse_pub_ts(pub_el.text.strip()) if (pub_el is not None and pub_el.text) else time.time()

        auth_el = ent.find("author/name") or ent.find("atom:author/atom:name", ns) or ent.find("author")
        creator = redact_secrets((auth_el.text or "").strip()[:80]) if (auth_el is not None and auth_el.text) else feed_title

        ct = "short" if "/shorts/" in link.lower() else ("video" if vid else ("community" if plat == "reddit" else "article"))
        _, is_new = store.upsert_item({
            "space_id": space_id,
            "url": link,
            "platform": plat,
            "content_type": ct,
            "origin_kind": "subscription",
            "title": title,
            "summary": summary,
            "creator_handle": creator,
            "creator_name": creator,
            "embed_url": embed_u,
            "thumb_url": thumb,
            "tags": [plat, ct] + ([creator.lower()] if creator else []),
            "score": 7.6,
            "published_at": pub_ts,
        })
        if creator:
            store.upsert_creator({
                "space_id": space_id, "handle": creator, "display_name": creator,
                "platform": plat, "feed_url": final_u, "relationship": "subscribed",
            })
        if is_new:
            added += 1

    return {"ok": True, "feed_url": final_u, "feed_title": feed_title, "added": added}


def enrich_ott_with_tmdb(store: LoveAllStore, ott_row: Dict[str, Any], tmdb_api_key: str) -> Dict[str, Any]:
    """Enrich an OTT title (Netflix, Prime, Hotstar, Apple TV+) using official TMDB public API + YouTube trailer."""
    if not tmdb_api_key:
        return {"ok": False, "reason": "no_tmdb_key"}
    title = str(ott_row.get("title") or "").strip()
    if not title:
        return {"ok": False, "reason": "empty_title"}
    q = urllib.parse.quote_plus(title)
    u = f"https://api.themoviedb.org/3/search/multi?api_key={urllib.parse.quote(tmdb_api_key)}&query={q}&include_adult=false"
    st, body, _, _ = safe_http_fetch(u, timeout_s=10.0, max_bytes=200_000)
    if st != 200 or not body:
        return {"ok": False, "reason": f"tmdb_http_{st}"}
    try:
        data = json.loads(body.decode("utf-8", errors="replace"))
        results = [r for r in (data.get("results") or []) if r.get("media_type") in ("movie", "tv")]
        if not results:
            return {"ok": False, "reason": "no_match"}
        best = results[0]
        mtype = best["media_type"]
        tid = str(best["id"])
        poster = f"https://image.tmdb.org/t/p/w500{best['poster_path']}" if best.get("poster_path") else ""
        backdrop = f"https://image.tmdb.org/t/p/w780{best['backdrop_path']}" if best.get("backdrop_path") else ""
        year = str(best.get("release_date") or best.get("first_air_date") or "")[:4]
        rating = float(best.get("vote_average") or 0.0)
        overview = redact_secrets(str(best.get("overview") or "")[:460])

        # Fetch official YouTube trailer ID from TMDB /videos
        trailer_yt = ""
        v_url = f"https://api.themoviedb.org/3/{mtype}/{tid}/videos?api_key={urllib.parse.quote(tmdb_api_key)}"
        st2, body2, _, _ = safe_http_fetch(v_url, timeout_s=10.0, max_bytes=150_000)
        if st2 == 200 and body2:
            vdata = json.loads(body2.decode("utf-8", errors="replace"))
            for vr in (vdata.get("results") or []):
                if vr.get("site") == "YouTube" and vr.get("key"):
                    trailer_yt = str(vr["key"])
                    if vr.get("type") == "Trailer":
                        break

        store.upsert_ott_title({
            "space_id": ott_row.get("space_id") or "entertainment",
            "provider": ott_row.get("provider") or "ott",
            "title": title,
            "media_kind": "movie" if mtype == "movie" else "series",
            "tmdb_id": tid,
            "poster_url": poster,
            "backdrop_url": backdrop,
            "imdb_rating": rating,
            "release_year": year,
            "overview": overview,
            "trailer_yt_id": trailer_yt,
        })
        return {"ok": True, "tmdb_id": tid, "trailer_yt_id": trailer_yt}
    except Exception as exc:
        return {"ok": False, "reason": str(exc)[:120]}
