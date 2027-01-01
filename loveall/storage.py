"""Unified local SQLite WAL store for LoveAll (Spaces, Social, Creators, OTT Library, Sites & AI Taste)."""
from __future__ import annotations

import contextlib
import datetime as dt
import hashlib
import json
import os
import secrets
import sqlite3
import time
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Sequence, Tuple

from .config import DB_PATH, ensure_private_dir
from .security import base_domain, canonical_url, hash_pin, url_hash, verify_pin

DEFAULT_SPACES: Tuple[Dict[str, Any], ...] = (
    {"space_id": "personal", "name": "Personal", "icon": "✦", "color": "#8b7cff", "description": "Everyday social, reels, creators, and open-web interests", "is_locked": 0},
    {"space_id": "entertainment", "name": "Entertainment & OTT", "icon": "🎬", "color": "#f43f5e", "description": "Netflix, Prime Video, JioHotstar, Apple TV+, SonyLIV & YouTube", "is_locked": 0},
    {"space_id": "work", "name": "Work & Learning", "icon": "💼", "color": "#10b981", "description": "LinkedIn, tech blogs, research, tutorials, and industry leaders", "is_locked": 0},
    {"space_id": "private", "name": "Private Vault", "icon": "🔒", "color": "#f59e0b", "description": "Optional PIN-locked space strictly isolated from other Spaces", "is_locked": 0},
)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS spaces (
    space_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    icon TEXT NOT NULL DEFAULT '✦',
    color TEXT NOT NULL DEFAULT '#8b7cff',
    description TEXT NOT NULL DEFAULT '',
    pin_hash TEXT NOT NULL DEFAULT '',
    is_locked INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    updated_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS creators (
    creator_id TEXT PRIMARY KEY,
    space_id TEXT NOT NULL DEFAULT 'personal',
    handle TEXT NOT NULL,
    display_name TEXT NOT NULL DEFAULT '',
    platform TEXT NOT NULL,
    profile_url TEXT NOT NULL DEFAULT '',
    feed_url TEXT NOT NULL DEFAULT '',
    avatar_url TEXT NOT NULL DEFAULT '',
    relationship TEXT NOT NULL DEFAULT 'following',
    affinity_score REAL NOT NULL DEFAULT 6.0,
    items_count INTEGER NOT NULL DEFAULT 0,
    likes_count INTEGER NOT NULL DEFAULT 0,
    muted INTEGER NOT NULL DEFAULT 0,
    last_seen REAL NOT NULL,
    UNIQUE(space_id, platform, handle)
);
CREATE INDEX IF NOT EXISTS idx_cr_space ON creators(space_id, muted, affinity_score DESC);

CREATE TABLE IF NOT EXISTS items (
    item_id TEXT PRIMARY KEY,
    space_id TEXT NOT NULL DEFAULT 'personal',
    canonical_url TEXT NOT NULL,
    url_hash TEXT NOT NULL,
    domain TEXT NOT NULL,
    platform TEXT NOT NULL DEFAULT 'web',
    content_type TEXT NOT NULL DEFAULT 'web',
    origin_kind TEXT NOT NULL DEFAULT 'captured',
    title TEXT NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    creator_handle TEXT NOT NULL DEFAULT '',
    creator_name TEXT NOT NULL DEFAULT '',
    embed_url TEXT NOT NULL DEFAULT '',
    video_rel TEXT NOT NULL DEFAULT '',
    thumb_url TEXT NOT NULL DEFAULT '',
    thumb_rel TEXT NOT NULL DEFAULT '',
    media_urls_json TEXT NOT NULL DEFAULT '[]',
    tags_json TEXT NOT NULL DEFAULT '[]',
    cluster_id TEXT NOT NULL DEFAULT '',
    cluster_name TEXT NOT NULL DEFAULT '',
    duration_s REAL NOT NULL DEFAULT 0.0,
    aspect_ratio REAL NOT NULL DEFAULT 0.0,
    score REAL NOT NULL DEFAULT 6.5,
    like_state INTEGER NOT NULL DEFAULT 0,
    watch_count INTEGER NOT NULL DEFAULT 0,
    total_watch_s REAL NOT NULL DEFAULT 0.0,
    status TEXT NOT NULL DEFAULT 'fresh',
    published_at REAL NOT NULL DEFAULT 0.0,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    UNIQUE(space_id, canonical_url)
);
CREATE INDEX IF NOT EXISTS idx_items_feed ON items(space_id, status, like_state, score DESC, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_items_plat ON items(space_id, platform, content_type);
CREATE INDEX IF NOT EXISTS idx_items_creator ON items(space_id, creator_handle);

CREATE TABLE IF NOT EXISTS ott_titles (
    ott_id TEXT PRIMARY KEY,
    space_id TEXT NOT NULL DEFAULT 'entertainment',
    provider TEXT NOT NULL,
    external_id TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL,
    media_kind TEXT NOT NULL DEFAULT 'series',
    season INTEGER NOT NULL DEFAULT 0,
    episode INTEGER NOT NULL DEFAULT 0,
    episode_title TEXT NOT NULL DEFAULT '',
    progress_pct REAL NOT NULL DEFAULT 0.0,
    position_s REAL NOT NULL DEFAULT 0.0,
    duration_s REAL NOT NULL DEFAULT 0.0,
    in_watchlist INTEGER NOT NULL DEFAULT 0,
    rating_state INTEGER NOT NULL DEFAULT 0,
    genres_json TEXT NOT NULL DEFAULT '[]',
    overview TEXT NOT NULL DEFAULT '',
    poster_url TEXT NOT NULL DEFAULT '',
    backdrop_url TEXT NOT NULL DEFAULT '',
    poster_rel TEXT NOT NULL DEFAULT '',
    trailer_yt_id TEXT NOT NULL DEFAULT '',
    tmdb_id TEXT NOT NULL DEFAULT '',
    imdb_rating REAL NOT NULL DEFAULT 0.0,
    release_year TEXT NOT NULL DEFAULT '',
    resume_url TEXT NOT NULL DEFAULT '',
    last_watched_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    UNIQUE(space_id, provider, title)
);
CREATE INDEX IF NOT EXISTS idx_ott_space ON ott_titles(space_id, in_watchlist DESC, last_watched_at DESC);

CREATE TABLE IF NOT EXISTS browser_visits (
    visit_key TEXT PRIMARY KEY,
    space_id TEXT NOT NULL DEFAULT 'personal',
    canonical_url TEXT NOT NULL,
    domain TEXT NOT NULL,
    platform TEXT NOT NULL DEFAULT 'web',
    content_type TEXT NOT NULL DEFAULT 'web',
    title TEXT NOT NULL DEFAULT '',
    browser_source TEXT NOT NULL DEFAULT 'extension',
    visit_count INTEGER NOT NULL DEFAULT 1,
    dwell_s REAL NOT NULL DEFAULT 0.0,
    video_s REAL NOT NULL DEFAULT 0.0,
    scroll_pct REAL NOT NULL DEFAULT 0.0,
    bookmarked INTEGER NOT NULL DEFAULT 0,
    tags_json TEXT NOT NULL DEFAULT '[]',
    first_seen REAL NOT NULL,
    last_seen REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_bv_space ON browser_visits(space_id, last_seen DESC);

CREATE TABLE IF NOT EXISTS search_history (
    search_key TEXT PRIMARY KEY,
    space_id TEXT NOT NULL DEFAULT 'personal',
    raw_query TEXT NOT NULL,
    engine TEXT NOT NULL DEFAULT 'web',
    domain TEXT NOT NULL DEFAULT '',
    search_count INTEGER NOT NULL DEFAULT 1,
    last_seen REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sh_space ON search_history(space_id, last_seen DESC);

CREATE TABLE IF NOT EXISTS learned_sites (
    site_key TEXT PRIMARY KEY,
    space_id TEXT NOT NULL DEFAULT 'personal',
    domain TEXT NOT NULL,
    site_kind TEXT NOT NULL DEFAULT 'web',
    search_template TEXT NOT NULL DEFAULT '',
    rss_urls_json TEXT NOT NULL DEFAULT '[]',
    hub_urls_json TEXT NOT NULL DEFAULT '[]',
    sample_urls_json TEXT NOT NULL DEFAULT '[]',
    visit_count INTEGER NOT NULL DEFAULT 0,
    dwell_minutes REAL NOT NULL DEFAULT 0.0,
    affinity_score REAL NOT NULL DEFAULT 5.5,
    items_found INTEGER NOT NULL DEFAULT 0,
    likes_count INTEGER NOT NULL DEFAULT 0,
    dislikes_count INTEGER NOT NULL DEFAULT 0,
    last_crawled_at REAL NOT NULL DEFAULT 0.0,
    consecutive_failures INTEGER NOT NULL DEFAULT 0,
    enabled INTEGER NOT NULL DEFAULT 1,
    pinned INTEGER NOT NULL DEFAULT 0,
    updated_at REAL NOT NULL,
    UNIQUE(space_id, domain)
);
CREATE INDEX IF NOT EXISTS idx_ls_space ON learned_sites(space_id, enabled DESC, pinned DESC, affinity_score DESC);

CREATE TABLE IF NOT EXISTS taste_clusters (
    cluster_id TEXT PRIMARY KEY,
    space_id TEXT NOT NULL DEFAULT 'personal',
    name TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'interest',
    summary TEXT NOT NULL DEFAULT '',
    tags_json TEXT NOT NULL DEFAULT '[]',
    exclude_tags_json TEXT NOT NULL DEFAULT '[]',
    preferred_sites_json TEXT NOT NULL DEFAULT '[]',
    affinity_score REAL NOT NULL DEFAULT 6.0,
    like_count INTEGER NOT NULL DEFAULT 0,
    dislike_count INTEGER NOT NULL DEFAULT 0,
    origin TEXT NOT NULL DEFAULT 'behavioral',
    updated_at REAL NOT NULL,
    UNIQUE(space_id, name)
);
CREATE INDEX IF NOT EXISTS idx_tc_space ON taste_clusters(space_id, affinity_score DESC);

CREATE TABLE IF NOT EXISTS user_rules (
    rule_id TEXT PRIMARY KEY,
    space_id TEXT NOT NULL DEFAULT 'personal',
    rule_type TEXT NOT NULL,
    value TEXT NOT NULL,
    weight REAL NOT NULL DEFAULT 2.0,
    created_at REAL NOT NULL,
    UNIQUE(space_id, rule_type, value)
);

CREATE TABLE IF NOT EXISTS feedback_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    space_id TEXT NOT NULL DEFAULT 'personal',
    item_id TEXT NOT NULL,
    action TEXT NOT NULL,
    watch_s REAL NOT NULL DEFAULT 0.0,
    tags_json TEXT NOT NULL DEFAULT '[]',
    domain TEXT NOT NULL DEFAULT '',
    platform TEXT NOT NULL DEFAULT '',
    creator_handle TEXT NOT NULL DEFAULT '',
    ts REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_fb_space ON feedback_events(space_id, ts DESC);

CREATE TABLE IF NOT EXISTS activity_patterns (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    space_id TEXT NOT NULL DEFAULT 'personal',
    ts REAL NOT NULL,
    local_hour INTEGER NOT NULL DEFAULT 0,
    weekday INTEGER NOT NULL DEFAULT 0,
    event_type TEXT NOT NULL,
    platform TEXT NOT NULL DEFAULT 'web',
    domain TEXT NOT NULL DEFAULT '',
    content_type TEXT NOT NULL DEFAULT 'web',
    dwell_s REAL NOT NULL DEFAULT 0.0,
    video_s REAL NOT NULL DEFAULT 0.0,
    meta_json TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_ap_space ON activity_patterns(space_id, ts DESC);
"""


class LoveAllStore:
    """Thread-safe, Space-isolated local SQLite WAL store."""

    def __init__(self, db_path: Path = DB_PATH) -> None:
        self.db_path = Path(db_path)
        ensure_private_dir(self.db_path.parent)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(str(self.db_path), timeout=15.0, isolation_level=None)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA synchronous=NORMAL")
        con.execute("PRAGMA busy_timeout=15000")
        con.execute("PRAGMA foreign_keys=ON")
        return con

    def _init_db(self) -> None:
        con = self._connect()
        try:
            con.executescript(SCHEMA_SQL)
            now = time.time()
            con.execute("BEGIN IMMEDIATE")
            for sp in DEFAULT_SPACES:
                con.execute(
                    """
                    INSERT OR IGNORE INTO spaces (space_id, name, icon, color, description, pin_hash, is_locked, created_at)
                    VALUES (?, ?, ?, ?, ?, '', ?, ?)
                    """,
                    (sp["space_id"], sp["name"], sp["icon"], sp["color"], sp["description"], sp["is_locked"], now),
                )
            # Generate persistent pairing token for WebExtension <-> localhost handshake
            existing_pair = con.execute("SELECT value_json FROM app_settings WHERE key='extension_pairing_token'").fetchone()
            if not existing_pair:
                tok = f"LA-{secrets.token_hex(3).upper()}-{secrets.token_hex(3).upper()}"
                con.execute(
                    "INSERT INTO app_settings (key, value_json, updated_at) VALUES ('extension_pairing_token', ?, ?)",
                    (json.dumps(tok), now),
                )
            con.execute("COMMIT")
        finally:
            con.close()
        if os.name == "posix":
            try:
                os.chmod(self.db_path, 0o600)
            except OSError:
                pass

    @contextlib.contextmanager
    def read_conn(self) -> Iterator[sqlite3.Connection]:
        con = self._connect()
        try:
            yield con
        finally:
            con.close()

    @contextlib.contextmanager
    def write_tx(self) -> Iterator[sqlite3.Connection]:
        con = self._connect()
        try:
            con.execute("BEGIN IMMEDIATE")
            yield con
            con.execute("COMMIT")
        except Exception:
            try:
                con.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
        finally:
            con.close()

    # --- Settings & Pairing ---

    def get_setting(self, key: str, default: Any = None) -> Any:
        with self.read_conn() as con:
            r = con.execute("SELECT value_json FROM app_settings WHERE key=?", (key,)).fetchone()
            return json.loads(r["value_json"]) if r else default

    def set_setting(self, key: str, value: Any) -> None:
        with self.write_tx() as con:
            con.execute(
                "INSERT OR REPLACE INTO app_settings (key, value_json, updated_at) VALUES (?, ?, ?)",
                (key, json.dumps(value, ensure_ascii=False), time.time()),
            )

    def get_pairing_token(self) -> str:
        return str(self.get_setting("extension_pairing_token", ""))

    def rotate_pairing_token(self) -> str:
        tok = f"LA-{secrets.token_hex(3).upper()}-{secrets.token_hex(3).upper()}"
        self.set_setting("extension_pairing_token", tok)
        return tok

    # --- Spaces & PIN Locking ---

    def list_spaces(self) -> List[Dict[str, Any]]:
        with self.read_conn() as con:
            rows = con.execute("SELECT space_id, name, icon, color, description, pin_hash != '' AS has_pin, is_locked FROM spaces ORDER BY created_at ASC").fetchall()
        return [
            {
                "space_id": r["space_id"],
                "name": r["name"],
                "icon": r["icon"],
                "color": r["color"],
                "description": r["description"],
                "has_pin": bool(r["has_pin"]),
                "is_locked": bool(r["is_locked"]),
            }
            for r in rows
        ]

    def set_space_pin(self, space_id: str, pin: str) -> bool:
        clean = str(pin or "").strip()
        with self.write_tx() as con:
            if not clean:
                cur = con.execute("UPDATE spaces SET pin_hash='', is_locked=0 WHERE space_id=?", (space_id,))
            else:
                cur = con.execute("UPDATE spaces SET pin_hash=?, is_locked=1 WHERE space_id=?", (hash_pin(clean), space_id))
            return cur.rowcount > 0

    def verify_space_pin(self, space_id: str, pin: str) -> bool:
        with self.read_conn() as con:
            r = con.execute("SELECT pin_hash FROM spaces WHERE space_id=?", (space_id,)).fetchone()
            if not r or not r["pin_hash"]:
                return True
            return verify_pin(pin, r["pin_hash"])

    def is_space_locked(self, space_id: str) -> bool:
        with self.read_conn() as con:
            r = con.execute("SELECT is_locked, pin_hash FROM spaces WHERE space_id=?", (space_id,)).fetchone()
            return bool(r and r["is_locked"] and r["pin_hash"])

    # --- Creators, Followers & Subscriptions ---

    def upsert_creator(self, data: Dict[str, Any]) -> str:
        space_id = str(data.get("space_id") or "personal")
        platform = str(data.get("platform") or "web").lower()[:24]
        handle = str(data.get("handle") or "").strip()[:80]
        if not handle:
            return ""
        cid = f"cr_{hashlib.sha1(f'{space_id}:{platform}:{handle.lower()}'.encode()).hexdigest()[:12]}"
        now = time.time()
        with self.write_tx() as con:
            con.execute(
                """
                INSERT INTO creators
                  (creator_id, space_id, handle, display_name, platform, profile_url, feed_url, avatar_url,
                   relationship, affinity_score, items_count, likes_count, muted, last_seen)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 0, 0, ?)
                ON CONFLICT(space_id, platform, handle) DO UPDATE SET
                  display_name = CASE WHEN length(excluded.display_name) > 0 THEN excluded.display_name ELSE creators.display_name END,
                  profile_url = CASE WHEN length(excluded.profile_url) > 0 THEN excluded.profile_url ELSE creators.profile_url END,
                  feed_url = CASE WHEN length(excluded.feed_url) > 0 THEN excluded.feed_url ELSE creators.feed_url END,
                  avatar_url = CASE WHEN length(excluded.avatar_url) > 0 THEN excluded.avatar_url ELSE creators.avatar_url END,
                  relationship = CASE WHEN excluded.relationship IN ('subscribed','following') THEN excluded.relationship ELSE creators.relationship END,
                  items_count = creators.items_count + 1,
                  affinity_score = MIN(10.0, creators.affinity_score + 0.15),
                  last_seen = excluded.last_seen
                """,
                (
                    cid, space_id, handle,
                    str(data.get("display_name") or handle)[:100],
                    platform,
                    str(data.get("profile_url") or "")[:512],
                    str(data.get("feed_url") or "")[:512],
                    str(data.get("avatar_url") or "")[:512],
                    str(data.get("relationship") or "following")[:24],
                    float(data.get("affinity_score") or 6.5),
                    now,
                ),
            )
        return cid

    def list_creators(self, space_id: str = "", platform: str = "", limit: int = 80) -> List[Dict[str, Any]]:
        where, params = ["muted = 0"], []
        if space_id and space_id != "all":
            where.append("space_id = ?")
            params.append(space_id)
        if platform:
            where.append("platform = ?")
            params.append(platform)
        with self.read_conn() as con:
            rows = con.execute(
                f"SELECT * FROM creators WHERE {' AND '.join(where)} ORDER BY affinity_score DESC, items_count DESC, last_seen DESC LIMIT ?",
                params + [max(1, min(200, limit))],
            ).fetchall()
        return [dict(r) for r in rows]

    # --- Unified Items (Social, Reels/Shorts, Videos, Articles, Galleries) ---

    def upsert_item(self, item: Dict[str, Any]) -> Tuple[str, bool]:
        space_id = str(item.get("space_id") or "personal")
        cu = canonical_url(str(item.get("url") or item.get("canonical_url") or ""))
        if not cu:
            raise ValueError("Invalid URL")
        uh = url_hash(cu)
        iid = str(item.get("item_id") or f"it_{hashlib.sha1(f'{space_id}:{uh}'.encode()).hexdigest()[:14]}")
        now = time.time()
        tags = list(dict.fromkeys(str(t).strip().lower()[:48] for t in (item.get("tags") or []) if str(t).strip()))[:14]
        murls = [str(u).strip() for u in (item.get("media_urls") or []) if str(u).strip().startswith(("http://", "https://"))][:8]
        with self.write_tx() as con:
            ex = con.execute("SELECT item_id, tags_json, score, like_state, status FROM items WHERE space_id=? AND canonical_url=?", (space_id, cu)).fetchone()
            if ex:
                merged_tags = list(dict.fromkeys(json.loads(ex["tags_json"] or "[]") + tags))[:14]
                con.execute(
                    """
                    UPDATE items SET
                      title = CASE WHEN length(?) > length(title) THEN ? ELSE title END,
                      summary = CASE WHEN length(?) > 0 THEN ? ELSE summary END,
                      creator_handle = CASE WHEN length(?) > 0 THEN ? ELSE creator_handle END,
                      creator_name = CASE WHEN length(?) > 0 THEN ? ELSE creator_name END,
                      embed_url = CASE WHEN length(?) > 0 THEN ? ELSE embed_url END,
                      video_rel = CASE WHEN length(?) > 0 THEN ? ELSE video_rel END,
                      thumb_url = CASE WHEN length(?) > 0 THEN ? ELSE thumb_url END,
                      thumb_rel = CASE WHEN length(?) > 0 THEN ? ELSE thumb_rel END,
                      tags_json = ?,
                      score = MAX(score, ?),
                      duration_s = CASE WHEN ? > 0 THEN ? ELSE duration_s END,
                      aspect_ratio = CASE WHEN ? > 0 THEN ? ELSE aspect_ratio END,
                      updated_at = ?
                    WHERE item_id = ?
                    """,
                    (
                        str(item.get("title") or "")[:240], str(item.get("title") or "")[:240],
                        str(item.get("summary") or "")[:500], str(item.get("summary") or "")[:500],
                        str(item.get("creator_handle") or "")[:80], str(item.get("creator_handle") or "")[:80],
                        str(item.get("creator_name") or "")[:100], str(item.get("creator_name") or "")[:100],
                        str(item.get("embed_url") or "")[:512], str(item.get("embed_url") or "")[:512],
                        str(item.get("video_rel") or "")[:256], str(item.get("video_rel") or "")[:256],
                        str(item.get("thumb_url") or "")[:1024], str(item.get("thumb_url") or "")[:1024],
                        str(item.get("thumb_rel") or "")[:256], str(item.get("thumb_rel") or "")[:256],
                        json.dumps(merged_tags, ensure_ascii=False),
                        round(float(item.get("score") or 6.5), 2),
                        float(item.get("duration_s") or 0.0), float(item.get("duration_s") or 0.0),
                        float(item.get("aspect_ratio") or 0.0), float(item.get("aspect_ratio") or 0.0),
                        now, ex["item_id"],
                    ),
                )
                return str(ex["item_id"]), False
            con.execute(
                """
                INSERT INTO items
                  (item_id, space_id, canonical_url, url_hash, domain, platform, content_type, origin_kind,
                   title, summary, creator_handle, creator_name, embed_url, video_rel, thumb_url, thumb_rel,
                   media_urls_json, tags_json, cluster_id, cluster_name, duration_s, aspect_ratio, score,
                   like_state, watch_count, total_watch_s, status, published_at, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0.0, ?, ?, ?, ?)
                """,
                (
                    iid, space_id, cu, uh, base_domain(cu),
                    str(item.get("platform") or "web")[:24],
                    str(item.get("content_type") or "web")[:24],
                    str(item.get("origin_kind") or "captured")[:24],
                    str(item.get("title") or cu)[:240],
                    str(item.get("summary") or "")[:500],
                    str(item.get("creator_handle") or "")[:80],
                    str(item.get("creator_name") or "")[:100],
                    str(item.get("embed_url") or "")[:512],
                    str(item.get("video_rel") or "")[:256],
                    str(item.get("thumb_url") or "")[:1024],
                    str(item.get("thumb_rel") or "")[:256],
                    json.dumps(murls, ensure_ascii=False),
                    json.dumps(tags, ensure_ascii=False),
                    str(item.get("cluster_id") or "")[:32],
                    str(item.get("cluster_name") or "")[:90],
                    round(float(item.get("duration_s") or 0.0), 2),
                    round(float(item.get("aspect_ratio") or 0.0), 3),
                    round(float(item.get("score") or 6.5), 2),
                    int(item.get("like_state") or 0),
                    str(item.get("status") or "fresh")[:16],
                    float(item.get("published_at") or now),
                    now, now,
                ),
            )
            return iid, True

    def _hydrate_item(self, r: sqlite3.Row) -> Dict[str, Any]:
        d = dict(r)
        d["media_urls"] = json.loads(d.pop("media_urls_json", "[]") or "[]")
        d["tags"] = json.loads(d.pop("tags_json", "[]") or "[]")
        return d

    def get_item(self, item_id: str) -> Optional[Dict[str, Any]]:
        with self.read_conn() as con:
            r = con.execute("SELECT * FROM items WHERE item_id=?", (item_id,)).fetchone()
            return self._hydrate_item(r) if r else None

    def query_items(
        self,
        *,
        allowed_spaces: Sequence[str],
        space_id: str = "",
        platform: str = "",
        content_type: str = "",
        origin_kind: str = "",
        domain: str = "",
        creator: str = "",
        cluster_id: str = "",
        tag: str = "",
        query: str = "",
        saved_only: bool = False,
        reels_only: bool = False,
        sort: str = "smart",
        offset: int = 0,
        limit: int = 30,
    ) -> Tuple[List[Dict[str, Any]], int]:
        spaces = [space_id] if (space_id and space_id != "all" and space_id in allowed_spaces) else list(allowed_spaces)
        if not spaces:
            return [], 0
        ph = ",".join("?" * len(spaces))
        where: List[str] = [f"space_id IN ({ph})", "status != 'hidden'", "like_state >= 0"]
        params: List[Any] = list(spaces)
        if saved_only:
            where.append("(status = 'saved' OR like_state > 0)")
        if reels_only:
            where.append("(content_type IN ('reel','short','video','trailer') OR video_rel != '' OR embed_url != '')")
        if platform:
            where.append("platform = ?")
            params.append(platform)
        if content_type:
            where.append("content_type = ?")
            params.append(content_type)
        if origin_kind:
            where.append("origin_kind = ?")
            params.append(origin_kind)
        if domain:
            where.append("domain = ?")
            params.append(base_domain(domain))
        if creator:
            where.append("LOWER(creator_handle) = ?")
            params.append(creator.lower())
        if cluster_id:
            where.append("cluster_id = ?")
            params.append(cluster_id)
        if tag:
            lk = f"%{tag.lower()}%"
            where.append("(LOWER(tags_json) LIKE ? OR LOWER(title) LIKE ?)")
            params.extend([lk, lk])
        if query:
            lk = f"%{query.lower()}%"
            where.append("(LOWER(title) LIKE ? OR LOWER(summary) LIKE ? OR LOWER(domain) LIKE ? OR LOWER(creator_handle) LIKE ? OR LOWER(tags_json) LIKE ?)")
            params.extend([lk, lk, lk, lk, lk])

        order_sql = {
            "newest": "published_at DESC, created_at DESC",
            "top": "score DESC, like_state DESC, created_at DESC",
            "reels": "(CASE WHEN video_rel != '' OR embed_url != '' THEN 3 WHEN thumb_rel != '' OR thumb_url != '' THEN 1 ELSE 0 END) DESC, (score + like_state * 1.5) DESC, created_at DESC",
            "smart": "(score + like_state * 1.5) DESC, published_at DESC, created_at DESC",
        }.get(sort, "(score + like_state * 1.5) DESC, created_at DESC")

        w_sql = " AND ".join(where)
        with self.read_conn() as con:
            total = con.execute(f"SELECT COUNT(*) FROM items WHERE {w_sql}", params).fetchone()[0]
            rows = con.execute(
                f"SELECT * FROM items WHERE {w_sql} ORDER BY {order_sql} LIMIT ? OFFSET ?",
                params + [max(1, min(100, limit)), max(0, offset)],
            ).fetchall()
        return [self._hydrate_item(r) for r in rows], int(total or 0)

    def record_feedback(self, item_id: str, action: str, watch_s: float = 0.0) -> Optional[Dict[str, Any]]:
        item = self.get_item(item_id)
        if not item:
            return None
        now = time.time()
        new_status = item["status"]
        new_like = int(item["like_state"])
        if action == "like":
            new_like = 1
        elif action == "unlike":
            new_like = 0
        elif action == "save":
            new_status = "saved"
            new_like = max(new_like, 1)
        elif action == "fresh":
            new_status = "fresh"
        elif action == "dislike":
            new_like = -1
            new_status = "hidden"
        elif action == "hide":
            new_status = "hidden"

        with self.write_tx() as con:
            con.execute(
                """
                UPDATE items SET
                  status=?, like_state=?,
                  watch_count = watch_count + CASE WHEN ? IN ('watch','replay') THEN 1 ELSE 0 END,
                  total_watch_s = total_watch_s + ?,
                  score = MIN(10.0, MAX(1.0, score + CASE WHEN ? IN ('like','save') THEN 0.8 WHEN ? = 'replay' THEN 0.4 WHEN ? = 'dislike' THEN -2.0 ELSE 0 END)),
                  updated_at=?
                WHERE item_id=?
                """,
                (new_status, new_like, action, max(0.0, watch_s), action, action, action, now, item_id),
            )
            con.execute(
                """
                INSERT INTO feedback_events (space_id, item_id, action, watch_s, tags_json, domain, platform, creator_handle, ts)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    item["space_id"], item_id, action[:16], max(0.0, watch_s),
                    json.dumps(item["tags"], ensure_ascii=False),
                    item["domain"], item["platform"], item["creator_handle"], now,
                ),
            )
            if item["creator_handle"] and action in ("like", "save", "dislike"):
                delta = 0.6 if action in ("like", "save") else -1.0
                con.execute(
                    "UPDATE creators SET affinity_score = MIN(10.0, MAX(0.5, affinity_score + ?)), likes_count = likes_count + ? WHERE space_id=? AND LOWER(handle)=?",
                    (delta, 1 if delta > 0 else 0, item["space_id"], item["creator_handle"].lower()),
                )
            if item["domain"] and action in ("like", "save", "dislike"):
                delta = 0.4 if action in ("like", "save") else -0.6
                con.execute(
                    "UPDATE learned_sites SET affinity_score = MIN(10.0, MAX(0.5, affinity_score + ?)), likes_count = likes_count + ?, dislikes_count = dislikes_count + ? WHERE space_id=? AND domain=?",
                    (delta, 1 if delta > 0 else 0, 1 if delta < 0 else 0, item["space_id"], item["domain"]),
                )
        return self.get_item(item_id)

    # --- OTT Streaming Library (Netflix, Prime Video, JioHotstar, Apple TV+, SonyLIV) ---

    def upsert_ott_title(self, data: Dict[str, Any]) -> str:
        space_id = str(data.get("space_id") or "entertainment")
        provider = str(data.get("provider") or "ott").lower()[:32]
        title = " ".join(str(data.get("title") or "").split()).strip()[:180]
        if not title:
            raise ValueError("OTT title required")
        oid = f"ott_{hashlib.sha1(f'{space_id}:{provider}:{title.lower()}'.encode()).hexdigest()[:12]}"
        now = time.time()
        genres = list(dict.fromkeys(str(g).strip().lower()[:36] for g in (data.get("genres") or []) if str(g).strip()))[:8]
        with self.write_tx() as con:
            con.execute(
                """
                INSERT INTO ott_titles
                  (ott_id, space_id, provider, external_id, title, media_kind, season, episode, episode_title,
                   progress_pct, position_s, duration_s, in_watchlist, rating_state, genres_json, overview,
                   poster_url, backdrop_url, poster_rel, trailer_yt_id, tmdb_id, imdb_rating, release_year,
                   resume_url, last_watched_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(space_id, provider, title) DO UPDATE SET
                  external_id = CASE WHEN length(excluded.external_id) > 0 THEN excluded.external_id ELSE ott_titles.external_id END,
                  season = CASE WHEN excluded.season > 0 THEN excluded.season ELSE ott_titles.season END,
                  episode = CASE WHEN excluded.episode > 0 THEN excluded.episode ELSE ott_titles.episode END,
                  episode_title = CASE WHEN length(excluded.episode_title) > 0 THEN excluded.episode_title ELSE ott_titles.episode_title END,
                  progress_pct = CASE WHEN excluded.progress_pct > 0 THEN excluded.progress_pct ELSE ott_titles.progress_pct END,
                  position_s = CASE WHEN excluded.position_s > 0 THEN excluded.position_s ELSE ott_titles.position_s END,
                  duration_s = CASE WHEN excluded.duration_s > 0 THEN excluded.duration_s ELSE ott_titles.duration_s END,
                  in_watchlist = CASE WHEN excluded.in_watchlist > 0 THEN 1 ELSE ott_titles.in_watchlist END,
                  rating_state = CASE WHEN excluded.rating_state != 0 THEN excluded.rating_state ELSE ott_titles.rating_state END,
                  genres_json = CASE WHEN excluded.genres_json != '[]' THEN excluded.genres_json ELSE ott_titles.genres_json END,
                  overview = CASE WHEN length(excluded.overview) > 0 THEN excluded.overview ELSE ott_titles.overview END,
                  poster_url = CASE WHEN length(excluded.poster_url) > 0 THEN excluded.poster_url ELSE ott_titles.poster_url END,
                  backdrop_url = CASE WHEN length(excluded.backdrop_url) > 0 THEN excluded.backdrop_url ELSE ott_titles.backdrop_url END,
                  poster_rel = CASE WHEN length(excluded.poster_rel) > 0 THEN excluded.poster_rel ELSE ott_titles.poster_rel END,
                  trailer_yt_id = CASE WHEN length(excluded.trailer_yt_id) > 0 THEN excluded.trailer_yt_id ELSE ott_titles.trailer_yt_id END,
                  tmdb_id = CASE WHEN length(excluded.tmdb_id) > 0 THEN excluded.tmdb_id ELSE ott_titles.tmdb_id END,
                  imdb_rating = CASE WHEN excluded.imdb_rating > 0 THEN excluded.imdb_rating ELSE ott_titles.imdb_rating END,
                  release_year = CASE WHEN length(excluded.release_year) > 0 THEN excluded.release_year ELSE ott_titles.release_year END,
                  resume_url = CASE WHEN length(excluded.resume_url) > 0 THEN excluded.resume_url ELSE ott_titles.resume_url END,
                  last_watched_at = MAX(ott_titles.last_watched_at, excluded.last_watched_at),
                  updated_at = excluded.updated_at
                """,
                (
                    oid, space_id, provider,
                    str(data.get("external_id") or "")[:80],
                    title,
                    str(data.get("media_kind") or "series")[:24],
                    int(data.get("season") or 0),
                    int(data.get("episode") or 0),
                    str(data.get("episode_title") or "")[:160],
                    round(max(0.0, min(100.0, float(data.get("progress_pct") or 0.0))), 1),
                    round(max(0.0, float(data.get("position_s") or 0.0)), 1),
                    round(max(0.0, float(data.get("duration_s") or 0.0)), 1),
                    1 if data.get("in_watchlist") else 0,
                    int(data.get("rating_state") or 0),
                    json.dumps(genres, ensure_ascii=False),
                    str(data.get("overview") or "")[:500],
                    str(data.get("poster_url") or "")[:1024],
                    str(data.get("backdrop_url") or "")[:1024],
                    str(data.get("poster_rel") or "")[:256],
                    str(data.get("trailer_yt_id") or "")[:24],
                    str(data.get("tmdb_id") or "")[:32],
                    round(float(data.get("imdb_rating") or 0.0), 1),
                    str(data.get("release_year") or "")[:8],
                    str(data.get("resume_url") or "")[:1024],
                    float(data.get("last_watched_at") or now),
                    now,
                ),
            )
        return oid

    def list_ott_titles(
        self,
        *,
        allowed_spaces: Sequence[str],
        space_id: str = "",
        provider: str = "",
        watchlist_only: bool = False,
        continue_only: bool = False,
        query: str = "",
        limit: int = 60,
    ) -> List[Dict[str, Any]]:
        spaces = [space_id] if (space_id and space_id != "all" and space_id in allowed_spaces) else list(allowed_spaces)
        if not spaces:
            return []
        ph = ",".join("?" * len(spaces))
        where, params = [f"space_id IN ({ph})"], list(spaces)
        if provider:
            where.append("provider = ?")
            params.append(provider.lower())
        if watchlist_only:
            where.append("in_watchlist = 1")
        if continue_only:
            where.append("progress_pct > 1.0 AND progress_pct < 95.0")
        if query:
            lk = f"%{query.lower()}%"
            where.append("(LOWER(title) LIKE ? OR LOWER(genres_json) LIKE ? OR LOWER(overview) LIKE ?)")
            params.extend([lk, lk, lk])
        with self.read_conn() as con:
            rows = con.execute(
                f"SELECT * FROM ott_titles WHERE {' AND '.join(where)} ORDER BY last_watched_at DESC LIMIT ?",
                params + [max(1, min(200, limit))],
            ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["genres"] = json.loads(d.pop("genres_json", "[]") or "[]")
            d["in_watchlist"] = bool(d["in_watchlist"])
            out.append(d)
        return out

    def update_ott_action(self, ott_id: str, action: str) -> bool:
        with self.write_tx() as con:
            if action == "watchlist_add":
                cur = con.execute("UPDATE ott_titles SET in_watchlist=1, updated_at=? WHERE ott_id=?", (time.time(), ott_id))
            elif action == "watchlist_remove":
                cur = con.execute("UPDATE ott_titles SET in_watchlist=0, updated_at=? WHERE ott_id=?", (time.time(), ott_id))
            elif action == "like":
                cur = con.execute("UPDATE ott_titles SET rating_state=1, updated_at=? WHERE ott_id=?", (time.time(), ott_id))
            elif action == "dislike":
                cur = con.execute("UPDATE ott_titles SET rating_state=-1, updated_at=? WHERE ott_id=?", (time.time(), ott_id))
            elif action == "finished":
                cur = con.execute("UPDATE ott_titles SET progress_pct=100.0, updated_at=? WHERE ott_id=?", (time.time(), ott_id))
            else:
                return False
            return cur.rowcount > 0

    # --- Visits, Searches, Learned Sites, Clusters, Rules & Patterns ---

    def upsert_visit(self, v: Dict[str, Any]) -> None:
        space_id = str(v.get("space_id") or "personal")
        cu = canonical_url(str(v.get("url") or v.get("canonical_url") or ""))
        if not cu:
            return
        vk = f"{space_id}:{url_hash(cu)}"
        now = time.time()
        tags = list(dict.fromkeys(str(t).strip().lower()[:48] for t in (v.get("tags") or []) if str(t).strip()))[:12]
        with self.write_tx() as con:
            con.execute(
                """
                INSERT INTO browser_visits
                  (visit_key, space_id, canonical_url, domain, platform, content_type, title, browser_source,
                   visit_count, dwell_s, video_s, scroll_pct, bookmarked, tags_json, first_seen, last_seen)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(visit_key) DO UPDATE SET
                  title = CASE WHEN length(excluded.title) > 0 THEN excluded.title ELSE browser_visits.title END,
                  visit_count = MAX(browser_visits.visit_count, excluded.visit_count) + CASE WHEN excluded.browser_source='extension' THEN 1 ELSE 0 END,
                  dwell_s = browser_visits.dwell_s + excluded.dwell_s,
                  video_s = browser_visits.video_s + excluded.video_s,
                  scroll_pct = MAX(browser_visits.scroll_pct, excluded.scroll_pct),
                  bookmarked = MAX(browser_visits.bookmarked, excluded.bookmarked),
                  last_seen = MAX(browser_visits.last_seen, excluded.last_seen)
                """,
                (
                    vk, space_id, cu, base_domain(cu),
                    str(v.get("platform") or "web")[:24],
                    str(v.get("content_type") or "web")[:24],
                    str(v.get("title") or "")[:240],
                    str(v.get("browser_source") or "extension")[:24],
                    max(1, int(v.get("visit_count") or 1)),
                    max(0.0, float(v.get("dwell_s") or 0.0)),
                    max(0.0, float(v.get("video_s") or 0.0)),
                    max(0.0, min(100.0, float(v.get("scroll_pct") or 0.0))),
                    1 if v.get("bookmarked") else 0,
                    json.dumps(tags, ensure_ascii=False),
                    float(v.get("first_seen") or now),
                    float(v.get("last_seen") or now),
                ),
            )

    def upsert_search(self, space_id: str, query: str, engine: str = "web", domain: str = "", count: int = 1, ts: Optional[float] = None) -> None:
        q = " ".join(str(query or "").split()).strip()[:160]
        if len(q) < 2:
            return
        sk = f"{space_id}:{q.lower()}"
        now = ts or time.time()
        with self.write_tx() as con:
            con.execute(
                """
                INSERT INTO search_history (search_key, space_id, raw_query, engine, domain, search_count, last_seen)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(search_key) DO UPDATE SET
                  search_count = MAX(search_history.search_count, excluded.search_count) + 1,
                  last_seen = MAX(search_history.last_seen, excluded.last_seen)
                """,
                (sk, space_id, q, engine[:24], base_domain(domain), max(1, count), now),
            )

    def upsert_learned_site(self, space_id: str, domain: str, **kw: Any) -> None:
        dom = base_domain(domain)
        if not dom:
            return
        sk = f"{space_id}:{dom}"
        now = time.time()
        rss = list(dict.fromkeys(str(u) for u in (kw.get("rss_urls") or []) if str(u).startswith(("http://", "https://"))))[:6]
        hubs = list(dict.fromkeys(str(u) for u in (kw.get("hub_urls") or []) if str(u).startswith(("http://", "https://"))))[:12]
        samples = list(dict.fromkeys(str(u) for u in (kw.get("sample_urls") or []) if str(u).startswith(("http://", "https://"))))[:12]
        with self.write_tx() as con:
            ex = con.execute("SELECT * FROM learned_sites WHERE site_key=?", (sk,)).fetchone()
            if ex:
                o = dict(ex)
                m_rss = list(dict.fromkeys(json.loads(o["rss_urls_json"] or "[]") + rss))[:6]
                m_hub = list(dict.fromkeys(json.loads(o["hub_urls_json"] or "[]") + hubs))[:12]
                m_smp = list(dict.fromkeys(samples + json.loads(o["sample_urls_json"] or "[]")))[:12]
                con.execute(
                    """
                    UPDATE learned_sites SET
                      site_kind = CASE WHEN ? != 'web' THEN ? ELSE site_kind END,
                      search_template = CASE WHEN length(?) > 0 THEN ? ELSE search_template END,
                      rss_urls_json=?, hub_urls_json=?, sample_urls_json=?,
                      visit_count = MAX(visit_count, ?),
                      dwell_minutes = MAX(dwell_minutes, ?),
                      affinity_score = MIN(10.0, MAX(0.5, ?)),
                      updated_at=?
                    WHERE site_key=?
                    """,
                    (
                        str(kw.get("site_kind") or "web"), str(kw.get("site_kind") or "web"),
                        str(kw.get("search_template") or "")[:300], str(kw.get("search_template") or "")[:300],
                        json.dumps(m_rss), json.dumps(m_hub), json.dumps(m_smp),
                        int(kw.get("visit_count") or o["visit_count"]),
                        round(float(kw.get("dwell_minutes") or o["dwell_minutes"]), 1),
                        float(kw.get("affinity_score") or o["affinity_score"]),
                        now, sk,
                    ),
                )
            else:
                con.execute(
                    """
                    INSERT INTO learned_sites
                      (site_key, space_id, domain, site_kind, search_template, rss_urls_json, hub_urls_json,
                       sample_urls_json, visit_count, dwell_minutes, affinity_score, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        sk, space_id, dom, str(kw.get("site_kind") or "web")[:24],
                        str(kw.get("search_template") or "")[:300],
                        json.dumps(rss), json.dumps(hubs), json.dumps(samples),
                        int(kw.get("visit_count") or 1),
                        round(float(kw.get("dwell_minutes") or 0.0), 1),
                        round(float(kw.get("affinity_score") or 6.0), 2),
                        now,
                    ),
                )

    def list_learned_sites(self, allowed_spaces: Sequence[str], space_id: str = "", limit: int = 40) -> List[Dict[str, Any]]:
        spaces = [space_id] if (space_id and space_id != "all" and space_id in allowed_spaces) else list(allowed_spaces)
        if not spaces:
            return []
        ph = ",".join("?" * len(spaces))
        with self.read_conn() as con:
            rows = con.execute(
                f"SELECT * FROM learned_sites WHERE space_id IN ({ph}) ORDER BY pinned DESC, affinity_score DESC, dwell_minutes DESC LIMIT ?",
                list(spaces) + [max(1, min(100, limit))],
            ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["rss_urls"] = json.loads(d.pop("rss_urls_json", "[]") or "[]")
            d["hub_urls"] = json.loads(d.pop("hub_urls_json", "[]") or "[]")
            d["sample_urls"] = json.loads(d.pop("sample_urls_json", "[]") or "[]")
            d["enabled"] = bool(d["enabled"])
            d["pinned"] = bool(d["pinned"])
            out.append(d)
        return out

    def upsert_taste_clusters(self, space_id: str, clusters: Sequence[Dict[str, Any]]) -> int:
        now = time.time()
        n = 0
        with self.write_tx() as con:
            for cl in clusters:
                nm = " ".join(str(cl.get("name") or "").split()).strip()[:80]
                if len(nm) < 2:
                    continue
                cid = f"cl_{hashlib.sha1(f'{space_id}:{nm.lower()}'.encode()).hexdigest()[:12]}"
                con.execute(
                    """
                    INSERT INTO taste_clusters
                      (cluster_id, space_id, name, category, summary, tags_json, exclude_tags_json,
                       preferred_sites_json, affinity_score, origin, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(space_id, name) DO UPDATE SET
                      category=excluded.category,
                      summary=CASE WHEN length(excluded.summary)>0 THEN excluded.summary ELSE taste_clusters.summary END,
                      tags_json=excluded.tags_json,
                      affinity_score=excluded.affinity_score,
                      origin=excluded.origin,
                      updated_at=excluded.updated_at
                    """,
                    (
                        cid, space_id, nm,
                        str(cl.get("category") or "interest")[:24],
                        str(cl.get("summary") or "")[:320],
                        json.dumps(list(cl.get("tags") or [])[:10], ensure_ascii=False),
                        json.dumps(list(cl.get("exclude_tags") or [])[:8], ensure_ascii=False),
                        json.dumps(list(cl.get("preferred_sites") or [])[:8], ensure_ascii=False),
                        round(float(cl.get("affinity_score") or 6.5), 2),
                        str(cl.get("origin") or "behavioral")[:24],
                        now,
                    ),
                )
                n += 1
        return n

    def list_taste_clusters(self, allowed_spaces: Sequence[str], space_id: str = "", limit: int = 24) -> List[Dict[str, Any]]:
        spaces = [space_id] if (space_id and space_id != "all" and space_id in allowed_spaces) else list(allowed_spaces)
        if not spaces:
            return []
        ph = ",".join("?" * len(spaces))
        with self.read_conn() as con:
            rows = con.execute(
                f"SELECT * FROM taste_clusters WHERE space_id IN ({ph}) ORDER BY affinity_score DESC, updated_at DESC LIMIT ?",
                list(spaces) + [max(1, min(80, limit))],
            ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["tags"] = json.loads(d.pop("tags_json", "[]") or "[]")
            d["exclude_tags"] = json.loads(d.pop("exclude_tags_json", "[]") or "[]")
            d["preferred_sites"] = json.loads(d.pop("preferred_sites_json", "[]") or "[]")
            out.append(d)
        return out

    def add_rule(self, space_id: str, rule_type: str, value: str, weight: float = 2.0) -> str:
        val = " ".join(str(value or "").split()).strip()
        if rule_type in ("blocked_domain", "preferred_domain"):
            val = base_domain(val)
        elif rule_type in ("blocked_tag", "keyword"):
            val = val.lower()
        if not val:
            raise ValueError("Empty rule value")
        rid = hashlib.sha1(f"{space_id}:{rule_type}:{val.lower()}".encode()).hexdigest()[:16]
        with self.write_tx() as con:
            con.execute(
                "INSERT OR REPLACE INTO user_rules (rule_id, space_id, rule_type, value, weight, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (rid, space_id, rule_type, val, float(weight), time.time()),
            )
        return rid

    def list_rules(self, space_id: str = "personal", rule_type: str = "") -> List[Dict[str, Any]]:
        with self.read_conn() as con:
            if rule_type:
                rows = con.execute("SELECT * FROM user_rules WHERE space_id=? AND rule_type=? ORDER BY weight DESC", (space_id, rule_type)).fetchall()
            else:
                rows = con.execute("SELECT * FROM user_rules WHERE space_id=? ORDER BY rule_type, weight DESC", (space_id,)).fetchall()
        return [dict(r) for r in rows]

    def remove_rule(self, rule_id: str) -> bool:
        with self.write_tx() as con:
            return con.execute("DELETE FROM user_rules WHERE rule_id=?", (rule_id,)).rowcount > 0

    def log_pattern(self, space_id: str, event_type: str, platform: str, domain: str, content_type: str, dwell_s: float = 0.0, video_s: float = 0.0, meta: Optional[Dict[str, Any]] = None) -> None:
        now = time.time()
        local_dt = dt.datetime.fromtimestamp(now).astimezone()
        with self.write_tx() as con:
            con.execute(
                """
                INSERT INTO activity_patterns (space_id, ts, local_hour, weekday, event_type, platform, domain, content_type, dwell_s, video_s, meta_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (space_id, now, local_dt.hour, local_dt.weekday(), event_type[:24], platform[:24], base_domain(domain), content_type[:24], max(0.0, dwell_s), max(0.0, video_s), json.dumps(meta or {})[:600]),
            )

    def get_stats(self, allowed_spaces: Sequence[str], space_id: str = "") -> Dict[str, Any]:
        spaces = [space_id] if (space_id and space_id != "all" and space_id in allowed_spaces) else list(allowed_spaces)
        if not spaces:
            return {"items_total": 0, "ott_total": 0, "creators_total": 0, "sites_total": 0, "clusters_total": 0}
        ph = ",".join("?" * len(spaces))
        with self.read_conn() as con:
            it = con.execute(
                f"""
                SELECT COUNT(*),
                       SUM(CASE WHEN like_state>0 OR status='saved' THEN 1 ELSE 0 END),
                       SUM(CASE WHEN content_type IN ('reel','short','video','trailer') OR video_rel!='' OR embed_url!='' THEN 1 ELSE 0 END)
                FROM items WHERE space_id IN ({ph}) AND status!='hidden' AND like_state>=0
                """,
                spaces,
            ).fetchone()
            ott = con.execute(
                f"SELECT COUNT(*), SUM(CASE WHEN progress_pct>1 AND progress_pct<95 THEN 1 ELSE 0 END), SUM(in_watchlist) FROM ott_titles WHERE space_id IN ({ph})",
                spaces,
            ).fetchone()
            cr = con.execute(f"SELECT COUNT(*) FROM creators WHERE space_id IN ({ph}) AND muted=0", spaces).fetchone()[0]
            st = con.execute(f"SELECT COUNT(*) FROM learned_sites WHERE space_id IN ({ph}) AND enabled=1", spaces).fetchone()[0]
            cl = con.execute(f"SELECT COUNT(*) FROM taste_clusters WHERE space_id IN ({ph})", spaces).fetchone()[0]
            vs = con.execute(f"SELECT COUNT(*), COALESCE(SUM(dwell_s),0) FROM browser_visits WHERE space_id IN ({ph})", spaces).fetchone()
            plats = dict(con.execute(f"SELECT platform, COUNT(*) FROM items WHERE space_id IN ({ph}) AND status!='hidden' GROUP BY platform", spaces).fetchall())
            ott_provs = dict(con.execute(f"SELECT provider, COUNT(*) FROM ott_titles WHERE space_id IN ({ph}) GROUP BY provider", spaces).fetchall())
        return {
            "items_total": int(it[0] or 0),
            "items_saved": int(it[1] or 0),
            "items_reels": int(it[2] or 0),
            "ott_total": int(ott[0] or 0),
            "ott_continue": int(ott[1] or 0),
            "ott_watchlist": int(ott[2] or 0),
            "creators_total": int(cr or 0),
            "sites_total": int(st or 0),
            "clusters_total": int(cl or 0),
            "visits_total": int(vs[0] or 0),
            "dwell_minutes": round(float(vs[1] or 0.0) / 60.0, 1),
            "platforms": plats,
            "ott_providers": ott_provs,
        }
