"""Self-Learning, Domain-Agnostic Open-Web Site Explorer for LoveAll."""
from __future__ import annotations

import html
import math
import re
import time
import urllib.parse
from collections import Counter
from typing import Any, Dict, List, Sequence

from .browsers import OTT_PLATFORMS, detect_platform
from .connectors import sync_rss_or_atom_feed
from .security import (
    ContentFilter,
    base_domain,
    canonical_url,
    is_noise_or_ad_url,
    is_non_target_title,
    is_sensitive_url,
    redact_secrets,
    safe_http_fetch,
)
from .storage import LoveAllStore

SKIP_EXPLORER_PLATFORMS = OTT_PLATFORMS | {"youtube", "instagram", "facebook", "x", "linkedin", "reddit", "pinterest"}
UTILITY_DOMAINS = frozenset({
    "google.com", "google.co.in", "bing.com", "duckduckgo.com", "search.brave.com",
    "chatgpt.com", "claude.ai", "gemini.google.com", "perplexity.ai",
})

FORM_RE = re.compile(r"<form\b([^>]*)>([\s\S]*?)</form>", re.I)
INPUT_RE = re.compile(r"<input\b([^>]*)>", re.I)
ATTR_RE = re.compile(r'([a-zA-Z0-9_:-]+)\s*=\s*(?:"([^"]*)"|\'([^\']*)\')')
RSS_RE = re.compile(r'<link\b[^>]+rel=["\'][^"\']*alternate[^"\']*["\'][^>]+type=["\']application/(?:rss|atom)\+xml["\'][^>]+href=["\']([^"\']+)["\']', re.I)
ANCHOR_RE = re.compile(r"<a\b([^>]+)>([\s\S]{0,1400}?)</a>", re.I)
IMG_RE = re.compile(r"<img\b([^>]+)>", re.I)


def _attrs(s: str) -> Dict[str, str]:
    return {k.lower(): html.unescape(v1 if v1 else v2).strip() for k, v1, v2 in ATTR_RE.findall(s or "")}


def _strip(s: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", " ", str(s or ""))).strip()


def extract_open_site_intelligence(html_text: str, page_url: str) -> Dict[str, Any]:
    """Learn native search form, RSS/Atom feeds, and fresh article/media cards from ANY open website."""
    dom = base_domain(page_url)
    search_tpl = ""
    rss_urls: List[str] = []
    cards: List[Dict[str, Any]] = []
    seen_u: set[str] = set()

    for fa_s, fbody in FORM_RE.findall(html_text)[:10]:
        fa = _attrs(fa_s)
        if (fa.get("method") or "get").lower() == "post":
            continue
        act = fa.get("action") or ""
        if re.search(r"login|signin|auth|register", act, re.I):
            continue
        for ia_s in INPUT_RE.findall(fbody):
            ia = _attrs(ia_s)
            tp = (ia.get("type") or "text").lower()
            name = (ia.get("name") or "").strip()
            if name and tp not in ("password", "hidden", "submit", "button", "email") and (tp == "search" or re.search(r"\b(q|s|query|search|k)\b", f"{name} {ia.get('placeholder','')}", re.I)):
                abs_a = urllib.parse.urljoin(page_url, act or "/")
                if base_domain(abs_a) == dom and not is_sensitive_url(abs_a):
                    search_tpl = f"{abs_a}{'&' if '?' in abs_a else '?'}{urllib.parse.quote(name)}={{q}}"
                    break
        if search_tpl:
            break

    for href in RSS_RE.findall(html_text)[:4]:
        abs_r = urllib.parse.urljoin(page_url, html.unescape(href.strip()))
        if abs_r.startswith(("http://", "https://")) and not is_sensitive_url(abs_r):
            rss_urls.append(abs_r)

    page_cu = canonical_url(page_url)
    for aa_s, abody in ANCHOR_RE.findall(html_text)[:320]:
        aa = _attrs(aa_s)
        href = (aa.get("href") or "").strip()
        if not href or href.startswith(("#", "javascript:", "mailto:")):
            continue
        abs_u = urllib.parse.urljoin(page_url, href)
        cu = canonical_url(abs_u)
        if not cu or cu == page_cu or cu in seen_u or base_domain(cu) != dom or is_sensitive_url(cu) or is_noise_or_ad_url(cu):
            continue
        path = urllib.parse.urlparse(cu).path or "/"
        if len(path.strip("/")) < 5:
            continue
        poster = ""
        img_alt = ""
        m_img = IMG_RE.search(abody)
        if m_img:
            ia = _attrs(m_img.group(1))
            for k in ("data-src", "data-original", "src"):
                cand = (ia.get(k) or "").strip()
                if cand and not cand.startswith("data:") and not re.search(r"logo|icon|avatar|sprite|1x1", cand, re.I):
                    poster = urllib.parse.urljoin(page_url, cand)
                    break
            img_alt = ia.get("alt") or ia.get("title") or ""
        title = redact_secrets(" ".join((aa.get("title") or img_alt or _strip(abody)).split())[:200])
        if len(title) < 12 or is_non_target_title(title):
            continue
        seen_u.add(cu)
        cards.append({"url": cu, "title": title, "poster_url": poster})
        if len(cards) >= 25:
            break

    return {"search_template": search_tpl, "rss_urls": list(dict.fromkeys(rss_urls))[:4], "cards": cards}


def sync_learned_sites_from_visits(store: LoveAllStore, space_id: str = "personal") -> Dict[str, Any]:
    """Promote open-web sites from browser_visits into learned_sites for continuous fresh discovery."""
    rules = store.list_rules(space_id)
    cfilter = ContentFilter(extra_domains=[r["value"] for r in rules if r["rule_type"] == "blocked_domain"])
    with store.read_conn() as con:
        rows = [
            dict(r)
            for r in con.execute(
                """
                SELECT domain, COUNT(*) AS urls, SUM(visit_count) AS visits, SUM(dwell_s + video_s) AS eng_s, MAX(canonical_url) AS sample_u
                FROM browser_visits
                WHERE space_id=?
                GROUP BY domain
                ORDER BY (SUM(dwell_s + video_s) + SUM(visit_count)*20) DESC
                LIMIT 50
                """,
                (space_id,),
            ).fetchall()
        ]
    synced = 0
    for r in rows:
        dom = base_domain(r["domain"])
        if not dom or dom in UTILITY_DOMAINS or detect_platform(f"https://{dom}/") in SKIP_EXPLORER_PLATFORMS:
            continue
        if is_sensitive_url(f"https://{dom}/") or is_noise_or_ad_url(f"https://{dom}/") or cfilter.is_blocked_domain(dom):
            continue
        aff = min(9.5, 5.2 + math.log1p(int(r["visits"] or 1)) * 1.1 + math.log1p(float(r["eng_s"] or 0.0) / 60.0) * 1.0)
        store.upsert_learned_site(
            space_id, dom,
            sample_urls=[r["sample_u"]] if r.get("sample_u") else [],
            visit_count=int(r["visits"] or 1),
            dwell_minutes=float(r["eng_s"] or 0.0) / 60.0,
            affinity_score=aff,
        )
        synced += 1
    return {"ok": True, "space_id": space_id, "sites_synced": synced}


def explore_learned_open_sites(store: LoveAllStore, space_id: str = "personal", *, max_sites: int = 5, max_items: int = 12) -> Dict[str, Any]:
    """Visit top learned open websites, sync auto-discovered RSS feeds, and surface fresh related items."""
    sync_learned_sites_from_visits(store, space_id)
    sites = store.list_learned_sites([space_id], space_id=space_id, limit=max_sites)
    added = 0
    rss_added = 0
    explored: List[str] = []

    for s in sites:
        if added >= max_items or not s.get("enabled"):
            break
        dom = s["domain"]
        explored.append(dom)
        # 1. Poll any already-known RSS feeds on this site first (cleanest, fastest!)
        for ru in (s.get("rss_urls") or [])[:2]:
            r_res = sync_rss_or_atom_feed(store, ru, space_id=space_id, max_items=4)
            rss_added += int(r_res.get("added") or 0)
            added += int(r_res.get("added") or 0)

        # 2. Fetch homepage/sample page to auto-discover RSS feeds, search form & fresh visual cards
        seed_u = (s.get("sample_urls") or [f"https://{dom}/"])[0]
        st, body, hdrs, final_u = safe_http_fetch(seed_u, timeout_s=10.0, max_bytes=350_000)
        if st != 200 or not body or "html" not in (hdrs.get("content-type") or "").lower():
            continue
        intel = extract_open_site_intelligence(body.decode("utf-8", errors="replace"), final_u)
        if intel["search_template"] or intel["rss_urls"]:
            store.upsert_learned_site(space_id, dom, search_template=intel["search_template"], rss_urls=intel["rss_urls"])
        for ru in intel["rss_urls"][:1]:
            if ru not in (s.get("rss_urls") or []):
                r_res = sync_rss_or_atom_feed(store, ru, space_id=space_id, max_items=4)
                rss_added += int(r_res.get("added") or 0)
                added += int(r_res.get("added") or 0)
        for card in intel["cards"][:3]:
            if added >= max_items:
                break
            _, is_new = store.upsert_item({
                "space_id": space_id,
                "url": card["url"],
                "platform": "web",
                "content_type": "article",
                "origin_kind": "site_fresh",
                "title": card["title"],
                "summary": f"Fresh pick from {dom}",
                "thumb_url": card["poster_url"],
                "tags": [dom],
                "score": min(9.2, float(s.get("affinity_score") or 6.5)),
            })
            if is_new:
                added += 1

    return {"ok": True, "sites_explored": explored, "added": added, "rss_added": rss_added}
