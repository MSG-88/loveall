"""Space-aware Insights, Creator Graph Summary, Circadian Rhythm & Unified Discovery Orchestrator."""
from __future__ import annotations

import json
import time
from collections import Counter
from typing import Any, Dict, List, Sequence

from .connectors import sync_rss_or_atom_feed
from .local_ai import detect_local_ai_provider, synthesize_space_taste
from .site_explorer import explore_learned_open_sites, sync_learned_sites_from_visits
from .storage import LoveAllStore


def build_space_insights(store: LoveAllStore, allowed_spaces: Sequence[str], space_id: str = "") -> Dict[str, Any]:
    spaces = [space_id] if (space_id and space_id != "all" and space_id in allowed_spaces) else list(allowed_spaces)
    if not spaces:
        return {"taste_clusters": [], "creators": [], "learned_sites": [], "liked_tags": [], "disliked_tags": [], "ai_provider": detect_local_ai_provider(store)}
    ph = ",".join("?" * len(spaces))
    liked_c: Counter[str] = Counter()
    disliked_c: Counter[str] = Counter()
    hour_c: Counter[int] = Counter()
    with store.read_conn() as con:
        for r in con.execute(f"SELECT action, tags_json FROM feedback_events WHERE space_id IN ({ph}) ORDER BY ts DESC LIMIT 200", spaces):
            for tg in json.loads(r["tags_json"] or "[]"):
                if r["action"] in ("like", "save", "replay"):
                    liked_c[tg] += 1
                elif r["action"] in ("dislike", "hide"):
                    disliked_c[tg] += 1
        for r in con.execute(f"SELECT local_hour, COUNT(*) AS n FROM activity_patterns WHERE space_id IN ({ph}) GROUP BY local_hour", spaces):
            hour_c[int(r["local_hour"])] += int(r["n"])
        recent_searches = [dict(r) for r in con.execute(f"SELECT raw_query, engine, search_count FROM search_history WHERE space_id IN ({ph}) ORDER BY last_seen DESC LIMIT 18", spaces).fetchall()]

    target_sp = space_id if (space_id and space_id != "all" and space_id in allowed_spaces) else spaces[0]
    return {
        "taste_clusters": store.list_taste_clusters(allowed_spaces, space_id=space_id, limit=24),
        "creators": store.list_creators(space_id=space_id if space_id in allowed_spaces else "", limit=50),
        "learned_sites": store.list_learned_sites(allowed_spaces, space_id=space_id, limit=30),
        "liked_tags": [{"tag": t, "count": c} for t, c in liked_c.most_common(12)],
        "disliked_tags": [{"tag": t, "count": c} for t, c in disliked_c.most_common(10)],
        "recent_searches": recent_searches,
        "peak_hours": [h for h, _ in hour_c.most_common(4)],
        "rules": store.list_rules(target_sp),
        "ai_provider": detect_local_ai_provider(store),
    }


def run_space_refresh_cycle(store: LoveAllStore, space_id: str = "personal", *, use_llm: bool = True) -> Dict[str, Any]:
    """Refresh subscriptions/RSS feeds, explore learned open sites, and update taste intelligence for a Space."""
    started = time.time()
    feed_added = 0
    # 1. Sync user-subscribed YouTube/RSS/Substack/Reddit feeds
    feed_rules = store.list_rules(space_id, "feed_url")
    creators = store.list_creators(space_id=space_id, limit=40)
    feed_urls = list(dict.fromkeys([r["value"] for r in feed_rules] + [c["feed_url"] for c in creators if c.get("feed_url")]))
    for fu in feed_urls[:12]:
        res = sync_rss_or_atom_feed(store, fu, space_id=space_id, max_items=6)
        feed_added += int(res.get("added") or 0)

    # 2. Explore self-learned open websites from browsing history
    site_res = explore_learned_open_sites(store, space_id=space_id, max_sites=5, max_items=10)

    # 3. Synthesize updated taste clusters (behavioral + optional local AI)
    taste_res = synthesize_space_taste(store, space_id=space_id, use_llm=use_llm)

    return {
        "ok": True,
        "space_id": space_id,
        "feeds_polled": min(len(feed_urls), 12),
        "feed_items_added": feed_added,
        "open_sites": site_res,
        "taste": taste_res,
        "duration_s": round(time.time() - started, 2),
    }
