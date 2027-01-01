"""Pluggable Local AI Layer (Ollama, LM Studio, llama.cpp, OpenAI-compatible BYOK + Zero-AI Behavioral Fallback)."""
from __future__ import annotations

import json
import os
import re
import time
import urllib.request
from collections import Counter
from typing import Any, Dict, List, Optional, Tuple

from .config import portable_file_lock
from .security import redact_secrets
from .storage import LoveAllStore

AUTO_LOCAL_ENDPOINTS: Tuple[Tuple[str, str], ...] = (
    ("ollama", "http://127.0.0.1:11434/v1"),
    ("lmstudio", "http://127.0.0.1:1234/v1"),
    ("llamacpp", "http://127.0.0.1:8080/v1"),
)


def detect_local_ai_provider(store: LoveAllStore) -> Dict[str, Any]:
    """Probe configured or auto-discovered local OpenAI-compatible LLM endpoints (strictly localhost by default)."""
    cfg = store.get_setting("ai_config", {}) or {}
    custom_url = str(cfg.get("base_url") or os.environ.get("LOVEALL_AI_BASE_URL") or "").strip().rstrip("/")
    api_key = str(cfg.get("api_key") or os.environ.get("LOVEALL_AI_API_KEY") or "").strip()
    model = str(cfg.get("model") or os.environ.get("LOVEALL_AI_MODEL") or "").strip()

    candidates: List[Tuple[str, str, str, str]] = []
    if custom_url:
        candidates.append(("custom", custom_url, api_key, model))
    for name, url in AUTO_LOCAL_ENDPOINTS:
        candidates.append((name, url, api_key, model))

    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for name, base_u, key, pref_model in candidates:
        headers = {"Accept": "application/json"}
        if key:
            headers["Authorization"] = f"Bearer {key}"
        try:
            req = urllib.request.Request(f"{base_u}/models", headers=headers, method="GET")
            with opener.open(req, timeout=2.0) as resp:
                if resp.status == 200:
                    data = json.loads(resp.read().decode("utf-8", errors="replace"))
                    models = [str(m.get("id") or "") for m in (data.get("data") or []) if isinstance(m, dict) and m.get("id")]
                    chosen = pref_model or (models[0] if models else "local")
                    return {"available": True, "provider": name, "base_url": base_u, "model": chosen, "api_key": key, "models": models[:8]}
        except Exception:
            continue
    return {"available": False, "provider": "behavioral_only", "base_url": "", "model": "", "api_key": "", "models": []}


def _extract_json(txt: str) -> Optional[Dict[str, Any]]:
    raw = re.sub(r"<think>[\s\S]*?</think>", "", str(txt or ""), flags=re.I).strip()
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.I).strip()
    try:
        o = json.loads(raw)
        if isinstance(o, dict):
            return o
    except ValueError:
        pass
    m = re.search(r"\{[\s\S]*\}", raw)
    if m:
        try:
            o = json.loads(m.group(0))
            if isinstance(o, dict):
                return o
        except ValueError:
            pass
    return None


def call_local_ai_json(store: LoveAllStore, system_prompt: str, user_prompt: str, *, max_tokens: int = 520, timeout_s: float = 45.0) -> Tuple[Optional[Dict[str, Any]], str]:
    info = detect_local_ai_provider(store)
    if not info["available"]:
        return None, "no_local_ai"
    with portable_file_lock("loveall_ai", wait_s=15.0) as ok_lock:
        if not ok_lock:
            return None, "ai_busy"
        body = {
            "model": info["model"],
            "temperature": 0.2,
            "max_tokens": max_tokens,
            "chat_template_kwargs": {"enable_thinking": False},
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        headers = {"Content-Type": "application/json"}
        if info["api_key"]:
            headers["Authorization"] = f"Bearer {info['api_key']}"
        req = urllib.request.Request(f"{info['base_url']}/chat/completions", data=json.dumps(body).encode("utf-8"), headers=headers, method="POST")
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open(req, timeout=timeout_s) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
            msg = ((data.get("choices") or [{}])[0].get("message") or {})
            parsed = _extract_json(str(msg.get("content") or ""))
            return (parsed, f"ok:{info['provider']}") if parsed else (None, "non_json")
        except Exception as exc:
            return None, str(exc)[:100]


def synthesize_space_taste(store: LoveAllStore, space_id: str = "personal", *, use_llm: bool = True) -> Dict[str, Any]:
    """Build grounded behavioral + optional Local AI taste clusters for a specific LoveAll Space."""
    started = time.time()
    det_clusters: List[Dict[str, Any]] = []

    with store.read_conn() as con:
        items = [dict(r) for r in con.execute("SELECT title, platform, domain, creator_handle, tags_json, like_state, score FROM items WHERE space_id=? AND status!='hidden' ORDER BY score DESC LIMIT 120", (space_id,)).fetchall()]
        otts = [dict(r) for r in con.execute("SELECT title, provider, genres_json, progress_pct, in_watchlist FROM ott_titles WHERE space_id=? ORDER BY last_watched_at DESC LIMIT 60", (space_id,)).fetchall()]
        creators = [dict(r) for r in con.execute("SELECT handle, display_name, platform, affinity_score FROM creators WHERE space_id=? AND muted=0 ORDER BY affinity_score DESC LIMIT 30", (space_id,)).fetchall()]
        searches = [dict(r) for r in con.execute("SELECT raw_query, search_count FROM search_history WHERE space_id=? ORDER BY search_count DESC, last_seen DESC LIMIT 25", (space_id,)).fetchall()]

    tag_counts: Counter[str] = Counter()
    plat_counts: Counter[str] = Counter()
    for it in items:
        plat_counts[it["platform"]] += 1
        w = 3 if it["like_state"] > 0 else 1
        for tg in json.loads(it["tags_json"] or "[]"):
            if len(tg) >= 3 and tg not in ("web", "post", "article", "video", "youtube", "instagram"):
                tag_counts[tg] += w

    ott_genres: Counter[str] = Counter()
    for o in otts:
        for g in json.loads(o["genres_json"] or "[]"):
            if len(g) >= 3:
                ott_genres[g] += 2

    if otts:
        top_g = [g for g, _ in ott_genres.most_common(6)] or ["series", "movies", "streaming"]
        provs = list(dict.fromkeys(o["provider"] for o in otts))[:5]
        det_clusters.append({
            "name": "OTT Watchlist & Shows",
            "category": "ott",
            "summary": f"Unified streaming taste across {', '.join(provs)} ({len(otts)} tracked titles).",
            "tags": top_g,
            "preferred_sites": provs,
            "affinity_score": 8.6,
            "origin": "behavioral",
        })

    if creators:
        top_c = [c["display_name"] or c["handle"] for c in creators[:6]]
        det_clusters.append({
            "name": "Followed Creators & Channels",
            "category": "creators",
            "summary": f"Updates from {len(creators)} creators & subscriptions you follow ({', '.join(top_c[:3])}).",
            "tags": [c["handle"].lstrip("@").lower() for c in creators[:6]],
            "preferred_sites": list(dict.fromkeys(c["platform"] for c in creators))[:5],
            "affinity_score": 8.4,
            "origin": "behavioral",
        })

    for tg, cnt in tag_counts.most_common(5):
        det_clusters.append({
            "name": tg.title(),
            "category": "interest",
            "summary": f"Recurring interest detected across {cnt} captured/liked items in this Space.",
            "tags": [tg],
            "preferred_sites": [p for p, _ in plat_counts.most_common(3)],
            "affinity_score": min(9.4, 6.6 + cnt * 0.3),
            "origin": "behavioral",
        })

    store.upsert_taste_clusters(space_id, det_clusters)

    ai_status = "behavioral_only"
    ai_added = 0
    if use_llm and (items or otts or searches or creators):
        dossier = {
            "space": space_id,
            "top_tags": [t for t, _ in tag_counts.most_common(15)],
            "top_creators": [c["display_name"] for c in creators[:12]],
            "ott_titles": [f"{o['title']} ({o['provider']})" for o in otts[:12]],
            "searches": [s["raw_query"] for s in searches[:12]],
            "liked_titles": [it["title"][:70] for it in items if it["like_state"] > 0][:10],
        }
        prompt = (
            "Synthesize 4 concise, distinct personal interest clusters for this user's local Space.\n"
            "Return JSON only: "
            '{"clusters":[{"name":"<2-4 words>","category":"interest|ott|creators|learning|lifestyle","summary":"<1 crisp sentence>","tags":["<3-5 lowercase tags>"],"affinity_score":8.2}]}\n'
            f"DATA:{json.dumps(dossier, ensure_ascii=False, separators=(',', ':'))[:2000]}"
        )
        parsed, ai_status = call_local_ai_json(
            store,
            "You are LoveAll's privacy-first local interest curator. Output valid compact JSON only.",
            prompt,
        )
        if parsed and isinstance(parsed.get("clusters"), list):
            clean = []
            for cl in parsed["clusters"][:6]:
                if isinstance(cl, dict) and cl.get("name") and cl.get("tags"):
                    clean.append({
                        "name": redact_secrets(str(cl["name"])[:70]),
                        "category": str(cl.get("category") or "interest")[:24],
                        "summary": redact_secrets(str(cl.get("summary") or "")[:300]),
                        "tags": [str(t).strip().lower() for t in cl["tags"] if str(t).strip()][:8],
                        "affinity_score": float(cl.get("affinity_score") or 7.8),
                        "origin": "local_ai",
                    })
            ai_added = store.upsert_taste_clusters(space_id, clean)

    return {
        "ok": True,
        "space_id": space_id,
        "ai_status": ai_status,
        "behavioral_clusters": len(det_clusters),
        "ai_clusters_added": ai_added,
        "duration_s": round(time.time() - started, 2),
    }
