"""One-Click Official Data Export / Takeout Importers (Netflix CSV, YouTube CSV/JSON, Meta IG/FB JSON, X, LinkedIn CSV, OPML)."""
from __future__ import annotations

import csv
import io
import json
import re
import time
import xml.etree.ElementTree as ET
from typing import Any, Dict, List

from .security import ContentFilter, redact_secrets
from .storage import LoveAllStore


def import_netflix_csv(store: LoveAllStore, csv_text: str, *, space_id: str = "entertainment") -> Dict[str, Any]:
    """Import official Netflix `ViewingActivity.csv` (Title, Date) into OTT Continue Watching & Taste Graph."""
    reader = csv.DictReader(io.StringIO(csv_text))
    imported = 0
    seen_shows: set[str] = set()
    for row in reader:
        raw_t = (row.get("Title") or row.get("title") or "").strip()
        if not raw_t:
            continue
        # Parse "Stranger Things: Season 4: Chapter One" -> show, season, ep_title
        parts = [p.strip() for p in raw_t.split(":")]
        show = parts[0]
        season = 0
        ep_title = ""
        if len(parts) >= 2:
            m = re.search(r"(?:Season|Series|Part|Volume)\s*(\d+)", parts[1], re.I)
            if m:
                season = int(m.group(1))
                ep_title = ": ".join(parts[2:]) if len(parts) > 2 else ""
            else:
                ep_title = ": ".join(parts[1:])
        if show.lower() in seen_shows:
            continue
        seen_shows.add(show.lower())
        store.upsert_ott_title({
            "space_id": space_id,
            "provider": "netflix",
            "title": redact_secrets(show),
            "media_kind": "series" if (season > 0 or ep_title) else "movie",
            "season": season,
            "episode_title": redact_secrets(ep_title),
            "progress_pct": 100.0,
            "in_watchlist": False,
            "resume_url": f"https://www.netflix.com/search?q={show.replace(' ', '%20')}",
        })
        imported += 1
        if imported >= 300:
            break
    return {"ok": True, "format": "netflix_csv", "imported_titles": imported}


def import_youtube_subscriptions_csv(store: LoveAllStore, csv_text: str, *, space_id: str = "personal") -> Dict[str, Any]:
    """Import official Google Takeout YouTube `subscriptions.csv` (Channel Id, Channel Url, Channel Title)."""
    reader = csv.DictReader(io.StringIO(csv_text))
    imported = 0
    for row in reader:
        cid = (row.get("Channel Id") or row.get("channel_id") or "").strip()
        curl = (row.get("Channel Url") or row.get("channel_url") or "").strip()
        ctitle = redact_secrets((row.get("Channel Title") or row.get("channel_title") or "").strip())
        if not ctitle and not cid:
            continue
        feed_u = f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}" if cid.startswith("UC") else ""
        store.upsert_creator({
            "space_id": space_id,
            "handle": ctitle or cid,
            "display_name": ctitle or cid,
            "platform": "youtube",
            "profile_url": curl or (f"https://www.youtube.com/channel/{cid}" if cid else ""),
            "feed_url": feed_u,
            "relationship": "subscribed",
            "affinity_score": 7.5,
        })
        if feed_u:
            store.add_rule(space_id, "feed_url", feed_u, weight=3.0)
        imported += 1
    return {"ok": True, "format": "youtube_subscriptions_csv", "imported_channels": imported}


def import_meta_social_json(store: LoveAllStore, json_text: str, *, platform: str = "instagram", space_id: str = "personal") -> Dict[str, Any]:
    """Import official Meta Instagram/Facebook Takeout JSON (`following.json`, `saved_posts.json`)."""
    data = json.loads(json_text)
    imported = 0
    entries: List[Any] = []
    if isinstance(data, list):
        entries = data
    elif isinstance(data, dict):
        for v in data.values():
            if isinstance(v, list):
                entries.extend(v)
    for ent in entries[:500]:
        if not isinstance(ent, dict):
            continue
        slist = ent.get("string_list_data") or []
        if isinstance(slist, list) and slist and isinstance(slist[0], dict):
            val = redact_secrets(str(slist[0].get("value") or ent.get("title") or "").strip())
            href = str(slist[0].get("href") or "").strip()
            if val:
                store.upsert_creator({
                    "space_id": space_id,
                    "handle": f"@{val.lstrip('@')}" if platform == "instagram" else val,
                    "display_name": val,
                    "platform": platform,
                    "profile_url": href,
                    "relationship": "following",
                    "affinity_score": 7.2,
                })
                imported += 1
    return {"ok": True, "format": f"meta_{platform}_json", "imported_creators": imported}


def import_linkedin_csv(store: LoveAllStore, csv_text: str, *, space_id: str = "work") -> Dict[str, Any]:
    """Import official LinkedIn Data Export CSV (`Connections.csv` / `Follows.csv`) into Work Space."""
    lines = csv_text.splitlines()
    # LinkedIn Connections.csv often has 3 note lines before the actual CSV header.
    start_idx = 0
    for i, ln in enumerate(lines[:10]):
        if "First Name" in ln or "Name" in ln or "Organization" in ln:
            start_idx = i
            break
    reader = csv.DictReader(io.StringIO("\n".join(lines[start_idx:])))
    imported = 0
    for row in reader:
        name = " ".join(filter(None, [row.get("First Name", "").strip(), row.get("Last Name", "").strip()])) or (row.get("Name") or row.get("Organization") or "").strip()
        company = (row.get("Company") or row.get("Position") or "").strip()
        url = (row.get("URL") or "").strip()
        if not name:
            continue
        disp = redact_secrets(f"{name} ({company})" if company else name)
        store.upsert_creator({
            "space_id": space_id,
            "handle": redact_secrets(name),
            "display_name": disp,
            "platform": "linkedin",
            "profile_url": url,
            "relationship": "following",
            "affinity_score": 7.0,
        })
        imported += 1
        if imported >= 400:
            break
    return {"ok": True, "format": "linkedin_csv", "imported_profiles": imported}


def import_opml_feeds(store: LoveAllStore, opml_text: str, *, space_id: str = "personal") -> Dict[str, Any]:
    """Import OPML feed list (Substack, Podcasts, Blogs, Newsletters, YouTube RSS)."""
    root = ET.fromstring(opml_text.encode("utf-8", errors="replace"))
    cfilter = ContentFilter()
    imported = 0
    for outline in root.findall(".//outline"):
        xml_u = (outline.get("xmlUrl") or "").strip()
        title = redact_secrets((outline.get("title") or outline.get("text") or "").strip())
        if xml_u.startswith(("http://", "https://")) and not cfilter.is_blocked_domain(xml_u):
            store.add_rule(space_id, "feed_url", xml_u, weight=2.5)
            if title:
                store.upsert_creator({
                    "space_id": space_id, "handle": title, "display_name": title,
                    "platform": "rss", "feed_url": xml_u, "relationship": "subscribed",
                })
            imported += 1
    return {"ok": True, "format": "opml", "imported_feeds": imported}
