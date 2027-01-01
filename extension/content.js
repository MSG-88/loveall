// LoveAll Universal Cross-Browser Passive Observer
// Supports: YouTube, Instagram, Facebook, X/Twitter, LinkedIn, Reddit, Pinterest,
// OTT Streaming (Netflix, Prime Video, JioHotstar, Apple TV+, SonyLIV) & Any Open Website.
// Strictly read-only, zero DRM/login bypass, zero password/DM capture.
(() => {
  if (window.top !== window) return;
  const host = (location.hostname || "").toLowerCase();
  if (!host || /^(localhost|127\.|10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)/.test(host)) return;

  const isYT = /(?:^|\.)youtube\.com$/.test(host);
  const isIG = /(?:^|\.)instagram\.com$/.test(host);
  const isFB = /(?:^|\.)facebook\.com$/.test(host);
  const isX = /(?:^|\.)(?:x|twitter)\.com$/.test(host);
  const isLI = /(?:^|\.)linkedin\.com$/.test(host);
  const isRD = /(?:^|\.)reddit\.com$/.test(host);
  const isNetflix = /(?:^|\.)netflix\.com$/.test(host);
  const isPrime = /(?:^|\.)primevideo\.com$/.test(host) || (/amazon\./.test(host) && /\/gp\/video|\/dp\//.test(location.pathname));
  const isHotstar = /(?:^|\.)hotstar\.com$/.test(host);
  const isAppleTV = /(?:^|\.)tv\.apple\.com$/.test(host);
  const isSonyLIV = /(?:^|\.)sonyliv\.com$/.test(host);
  const isOTT = isNetflix || isPrime || isHotstar || isAppleTV || isSonyLIV;

  const sentKeys = new Map();
  let lastUrl = location.href;
  let dwellSec = 0;

  function clean(s, max = 220) {
    return String(s || "").replace(/\s+/g, " ").trim().slice(0, max);
  }
  function isHttp(u) { return typeof u === "string" && /^https?:\/\//i.test(u.trim()); }
  function dedup(key, ms = 40000) {
    const now = Date.now();
    if (now - (sentKeys.get(key) || 0) < ms) return false;
    sentKeys.set(key, now);
    return true;
  }
  function send(msg) {
    try { chrome.runtime.sendMessage(msg); } catch (_) {}
  }
  function og(prop) {
    const el = document.querySelector(`meta[property="${prop}"], meta[name="${prop}"]`);
    return el ? clean(el.content, 360) : "";
  }
  function activeVideo() {
    let best = null, bestA = 0;
    for (const v of document.querySelectorAll("video")) {
      const r = v.getBoundingClientRect();
      const a = r.width * r.height;
      if (a > bestA && a > 12000 && v.readyState >= 1) { bestA = a; best = v; }
    }
    return best;
  }

  // --- OTT Streaming Metadata & Progress Observer (Zero DRM interaction!) ---
  function captureOTT(reason = "watch", inWatchlist = false) {
    if (!isOTT) return;
    const provider = isNetflix ? "netflix" : (isPrime ? "prime_video" : (isHotstar ? "jiohotstar" : (isAppleTV ? "apple_tv" : "sonyliv")));
    const v = activeVideo();
    let title = clean(document.title.replace(/\s*[-|]\s*(?:Netflix|Prime Video|Amazon|Hotstar|Disney\+ Hotstar|JioHotstar|Apple TV\+|SonyLIV).*$/i, ""), 160);
    let season = 0, episode = 0, epTitle = "";

    // Extract active player title / SxEx metadata from public DOM labels when visible
    const titleSelectors = [
      '[data-uia="video-title"]', 'h1', '.atvwebplayersdk-title-text', '.atvwebplayersdk-subtitle-text',
      '[data-testid="title"]', '.watch-title'
    ];
    for (const sel of titleSelectors) {
      const n = document.querySelector(sel);
      if (n && clean(n.textContent, 140).length >= 2) {
        const txt = clean(n.textContent, 140);
        const mSE = txt.match(/S(?:eason)?\s*(\d+)\s*[:·•-]?\s*E(?:p(?:isode)?)?\s*(\d+)/i);
        if (mSE) { season = Number(mSE[1]); episode = Number(mSE[2]); epTitle = txt; }
        else if (!title || title.length < 3 || /^(netflix|prime video|hotstar|jiohotstar|home)$/i.test(title)) { title = txt; }
      }
    }
    if (!title || /^(netflix|prime video|hotstar|jiohotstar|apple tv\+|sonyliv|home|browse)$/i.test(title)) return;

    const pos = (v && isFinite(v.currentTime)) ? Math.round(v.currentTime) : 0;
    const dur = (v && isFinite(v.duration) && v.duration > 30) ? Math.round(v.duration) : 0;
    const pct = dur > 0 ? Math.min(100, Math.round((pos / dur) * 1000) / 10) : 0;

    if (!inWatchlist && !dedup(`ott:${provider}:${title}:${Math.floor(pct / 5)}`, 35000)) return;
    send({
      event_type: "ott_session",
      platform: provider,
      content_type: "ott",
      page_url: location.href,
      title,
      summary: og("og:description") || og("description"),
      poster_url: isHttp(og("og:image")) ? og("og:image") : "",
      ott: {
        provider,
        title,
        media_kind: (season > 0 || episode > 0) ? "series" : "movie",
        season,
        episode,
        episode_title: epTitle,
        progress_pct: pct,
        position_s: pos,
        duration_s: dur,
        in_watchlist: Boolean(inWatchlist)
      },
      reason
    });
  }

  // --- Social & Open-Web Unified Capture ---
  function capturePage(reason = "watch", liked = false) {
    if (isOTT) { captureOTT(reason, liked); return; }
    const v = activeVideo();
    let platform = "web", contentType = "article", creator = "", creatorUrl = "", title = clean(document.title, 220), summary = og("og:description") || og("description"), poster = isHttp(og("og:image")) ? og("og:image") : "";
    const tags = [];

    if (isYT) {
      platform = "youtube";
      contentType = location.pathname.startsWith("/shorts/") ? "short" : "video";
      title = clean(title.replace(/\s*-\s*YouTube$/, ""), 220);
      const ch = document.querySelector("#owner #channel-name a, ytd-channel-name a");
      if (ch) { creator = clean(ch.textContent, 80); creatorUrl = ch.href || ""; }
    } else if (isIG) {
      platform = "instagram";
      contentType = /\/reels?\//.test(location.pathname) ? "reel" : "post";
      const a = document.querySelector('article a[href^="/"], main a[href^="/"]');
      if (a) {
        const m = (a.getAttribute("href") || "").match(/^\/([a-zA-Z0-9._]{2,32})\/?$/);
        if (m && !/^(explore|reels|reel|p|direct|accounts)$/i.test(m[1])) { creator = "@" + m[1]; creatorUrl = a.href; }
      }
    } else if (isX) {
      platform = "x";
      contentType = v ? "video" : "post";
      const m = location.pathname.match(/^\/([A-Za-z0-9_]{1,20})\/status\//);
      if (m) { creator = "@" + m[1]; creatorUrl = `${location.origin}/${m[1]}`; }
      const tw = document.querySelector('article [data-testid="tweetText"]');
      if (tw) { summary = clean(tw.textContent, 340); if (!title || title === "X") title = summary.slice(0, 120); }
    } else if (isLI) {
      platform = "linkedin";
      contentType = "post";
      const a = document.querySelector(".update-components-actor__name, .feed-shared-actor__name");
      if (a) creator = clean(a.textContent, 80);
    } else if (isFB) {
      platform = "facebook";
      contentType = /\/(?:reel|watch)/.test(location.pathname) ? "reel" : "post";
    } else if (isRD) {
      platform = "reddit";
      contentType = v ? "reel" : "community";
      const m = location.pathname.match(/^\/r\/([A-Za-z0-9_]{2,28})/);
      if (m) { creator = "r/" + m[1]; tags.push("r/" + m[1].toLowerCase()); }
    }

    // Auto-discover open-web site search form & RSS feeds
    let siteSearchTpl = "";
    const siteRss = [];
    if (platform === "web") {
      document.querySelectorAll('link[rel*="alternate"][type*="xml"]').forEach((lk) => {
        if (isHttp(lk.href) && siteRss.length < 3) siteRss.push(lk.href);
      });
      for (const f of Array.from(document.querySelectorAll("form")).slice(0, 6)) {
        if ((f.getAttribute("method") || "get").toLowerCase() === "post") continue;
        const inp = f.querySelector('input[type="search"], input[name="q"], input[name="s"], input[name="query"]');
        if (inp && inp.name) {
          try {
            const act = new URL(f.getAttribute("action") || "/", location.origin).href;
            siteSearchTpl = `${act}${act.includes("?") ? "&" : "?"}${encodeURIComponent(inp.name)}={q}`;
            break;
          } catch (_) {}
        }
      }
    }

    const evType = reason === "manual_save" ? "manual_save" : "media_capture";
    if (!liked && reason !== "manual_save" && !dedup(`${platform}:${location.href}`, 45000)) return;
    send({
      event_type: evType,
      platform,
      content_type: contentType,
      page_url: location.href,
      title,
      summary,
      creator_handle: creator,
      creator_name: creator,
      creator_url: creatorUrl,
      poster_url: poster,
      tags,
      dwell_s: dwellSec,
      video_s: (v && !v.paused) ? dwellSec : 0,
      duration_s: (v && isFinite(v.duration)) ? Math.round(v.duration) : 0,
      liked: Boolean(liked),
      site_search_template: siteSearchTpl,
      site_rss_urls: siteRss,
      reason
    });
  }

  // Lightweight 3s passive heartbeat
  setInterval(() => {
    if (document.hidden) return;
    if (location.href !== lastUrl) { lastUrl = location.href; dwellSec = 0; }
    dwellSec += 3;
    if (isOTT && (dwellSec === 6 || dwellSec % 30 === 0)) captureOTT("watch", false);
    else if (!isOTT && dwellSec === 6) capturePage("dwell", false);
  }, 3000);

  // Passive Like / Watchlist / Save click detection
  document.addEventListener("click", (ev) => {
    const btn = ev.target && ev.target.closest ? ev.target.closest('button, [role="button"]') : null;
    if (!btn) return;
    const lbl = `${btn.getAttribute("aria-label") || ""} ${btn.textContent || ""}`.toLowerCase();
    if (isOTT && /\b(my list|watchlist|add to list)\b/.test(lbl)) setTimeout(() => captureOTT("watchlist", true), 300);
    else if (!isOTT && /\b(like|upvote|bookmark|save|subscribe)\b/.test(lbl)) setTimeout(() => capturePage("owner_like", true), 300);
  }, true);

  // Universal Alt+S instant save toast
  function triggerManualSave() {
    capturePage("manual_save", true);
    const b = document.createElement("div");
    b.textContent = "♥ Saved to LoveAll";
    b.style.cssText = "position:fixed;bottom:18px;right:18px;z-index:2147483647;background:#111420ee;color:#fff;border:1px solid #f43f5e;padding:9px 15px;border-radius:12px;font:600 13px Inter,system-ui,sans-serif;box-shadow:0 10px 26px rgba(0,0,0,0.5);";
    document.body.appendChild(b);
    setTimeout(() => b.remove(), 1700);
  }
  document.addEventListener("keydown", (ev) => {
    if (ev.altKey && !ev.ctrlKey && !ev.metaKey && (ev.key === "s" || ev.key === "S")) {
      ev.preventDefault();
      triggerManualSave();
    }
  }, true);
  chrome.runtime.onMessage.addListener((msg) => {
    if (msg && msg.cmd === "trigger_manual_save") triggerManualSave();
  });
})();
