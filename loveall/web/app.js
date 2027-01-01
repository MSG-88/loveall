(() => {
  const TOKEN = (document.querySelector('meta[name="loveall-token"]') || {}).content || "";

  const state = {
    tab: "home",        // home | reels | ott | creators | taste | connect
    spaceId: "all",     // all | personal | entertainment | work | private
    platform: "",
    ottProvider: "",
    creator: "",
    domain: "",
    tag: "",
    query: "",
    boot: null,
    pendingUnlockSpace: ""
  };

  let toastTimer = null;
  function el(tag, attrs = {}, text = "") {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (k === "class") n.className = v;
      else if (k.startsWith("data-")) n.setAttribute(k, String(v));
      else if (k in n) n[k] = v;
      else n.setAttribute(k, String(v));
    }
    if (text) n.textContent = text;
    return n;
  }

  function safeUrl(u) {
    try {
      const p = new URL(String(u || ""));
      return (p.protocol === "http:" || p.protocol === "https:") ? p.href : "#";
    } catch (_) { return "#"; }
  }

  function toast(msg) {
    const t = document.getElementById("toast");
    t.textContent = msg;
    t.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => t.classList.remove("show"), 3200);
  }

  async function api(path, opts = {}) {
    const headers = Object.assign({ "X-LoveAll-Token": TOKEN }, opts.headers || {});
    const req = Object.assign({}, opts, { headers, credentials: "same-origin" });
    if (req.body && typeof req.body === "object") {
      headers["Content-Type"] = "application/json";
      req.body = JSON.stringify(req.body);
    }
    const resp = await fetch(path, req);
    const data = await resp.json().catch(() => ({ ok: false, error: "bad_json" }));
    if (!resp.ok) throw new Error(data.error || `HTTP ${resp.status}`);
    return data;
  }

  function provLabel(p) {
    return ({
      netflix: "Netflix",
      prime_video: "Prime Video",
      jiohotstar: "JioHotstar",
      apple_tv: "Apple TV+",
      sonyliv: "SonyLIV",
      crunchyroll: "Crunchyroll",
      youtube: "YouTube",
      instagram: "Instagram",
      facebook: "Facebook",
      x: "X / Twitter",
      linkedin: "LinkedIn",
      reddit: "Reddit",
      pinterest: "Pinterest",
      substack: "Substack",
      rss: "RSS Feed",
      web: "Open Web"
    })[p] || p || "Web";
  }

  function openEmbedPlayer(title, embedUrl) {
    const modal = document.getElementById("playerModal");
    document.getElementById("playerTitle").textContent = title || "Player";
    const body = document.getElementById("playerBody");
    body.textContent = "";
    const iframe = el("iframe", {
      src: embedUrl,
      allow: "accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture",
      allowFullscreen: true
    });
    body.appendChild(iframe);
    modal.classList.add("show");
  }

  function closeEmbedPlayer() {
    document.getElementById("playerModal").classList.remove("show");
    document.getElementById("playerBody").textContent = "";
  }

  function renderSpacesBar() {
    const bar = document.getElementById("spacesBar");
    bar.textContent = "";
    const allBtn = el("button", { class: "space-pill" + (state.spaceId === "all" ? " active" : "") }, "♥ All Spaces");
    allBtn.addEventListener("click", () => { state.spaceId = "all"; loadAll(); });
    bar.appendChild(allBtn);

    for (const sp of ((state.boot || {}).spaces || [])) {
      const locked = sp.is_locked && !sp.unlocked;
      const b = el("button", {
        class: "space-pill" + (state.spaceId === sp.space_id ? " active" : ""),
        title: sp.description || sp.name
      }, `${locked ? "🔒" : sp.icon} ${sp.name}`);
      b.addEventListener("click", () => {
        if (locked) {
          state.pendingUnlockSpace = sp.space_id;
          document.getElementById("pinTitle").textContent = `Unlock ${sp.name}`;
          document.getElementById("pinInput").value = "";
          document.getElementById("pinModal").classList.add("show");
          document.getElementById("pinInput").focus();
          return;
        }
        state.spaceId = sp.space_id;
        loadAll();
      });
      bar.appendChild(b);
    }
  }

  function updateChrome() {
    const st = (state.boot || {}).stats || {};
    const setT = (id, v) => { const n = document.getElementById(id); if (n) n.textContent = String(v); };
    setT("bHome", st.items_total || 0);
    setT("bReels", st.items_reels || 0);
    setT("bOtt", st.ott_total || 0);
    setT("bCreators", st.creators_total || 0);
    setT("bTaste", st.clusters_total || 0);

    const ai = (state.boot || {}).ai_provider || {};
    const aiPill = document.getElementById("aiStatusPill");
    if (aiPill) aiPill.textContent = ai.available ? `Local AI: ${ai.provider} (${ai.model.slice(0, 18)})` : "Local AI: Behavioral Mode";

    document.querySelectorAll(".nav-btn").forEach((b) => b.classList.toggle("active", b.dataset.tab === state.tab));
    document.querySelectorAll(".pill[data-platform]").forEach((b) => b.classList.toggle("active", (b.dataset.platform || "") === state.platform));
    document.querySelectorAll(".pill[data-ott]").forEach((b) => b.classList.toggle("active", (b.dataset.ott || "") === state.ottProvider));

    const fb = document.getElementById("filterBar");
    fb.textContent = "";
    const active = [];
    if (state.platform) active.push([`Platform: ${provLabel(state.platform)}`, () => { state.platform = ""; }]);
    if (state.ottProvider) active.push([`OTT: ${provLabel(state.ottProvider)}`, () => { state.ottProvider = ""; }]);
    if (state.creator) active.push([`Creator: ${state.creator}`, () => { state.creator = ""; }]);
    if (state.domain) active.push([`Site: ${state.domain}`, () => { state.domain = ""; }]);
    if (state.tag) active.push([`Tag: #${state.tag}`, () => { state.tag = ""; }]);
    if (state.query) active.push([`Search: "${state.query}"`, () => { state.query = ""; document.getElementById("searchBox").value = ""; }]);
    if (active.length) {
      fb.classList.add("show");
      for (const [lbl, clr] of active) {
        const ch = el("span", { class: "chip" }, `${lbl} ×`);
        ch.addEventListener("click", () => { clr(); renderCurrentView(); });
        fb.appendChild(ch);
      }
    } else {
      fb.classList.remove("show");
    }
  }

  function renderOttCard(o) {
    const c = el("div", { class: "ott-card" });
    const poster = el("div", { class: "ott-poster" });
    if (o.poster_rel) poster.appendChild(el("img", { src: `/media/${encodeURI(o.poster_rel)}`, alt: o.title }));
    else if (o.poster_url) poster.appendChild(el("img", { src: o.poster_url, alt: o.title }));
    else poster.appendChild(el("span", { style: "font-size:1.6rem;" }, "🎬"));
    poster.appendChild(el("span", { class: `prov-tag ${o.provider}` }, provLabel(o.provider)));
    c.appendChild(poster);

    if (o.progress_pct > 0) {
      const pb = el("div", { class: "prog-bar" });
      const pf = el("div", { class: "prog-fill" });
      pf.style.width = `${Math.min(100, Math.round(o.progress_pct))}%`;
      pb.appendChild(pf);
      c.appendChild(pb);
    }

    const b = el("div", { class: "ott-body" });
    b.appendChild(el("div", { class: "ott-title" }, o.title));
    const subParts = [];
    if (o.season > 0) subParts.push(`S${o.season}${o.episode > 0 ? `E${o.episode}` : ""}`);
    if (o.episode_title) subParts.push(o.episode_title.slice(0, 34));
    if (o.progress_pct > 0 && o.progress_pct < 98) subParts.push(`${Math.round(o.progress_pct)}% watched`);
    if (o.imdb_rating > 0) subParts.push(`★ ${o.imdb_rating}`);
    if (o.release_year) subParts.push(o.release_year);
    b.appendChild(el("div", { class: "ott-sub" }, subParts.join(" · ") || o.media_kind));

    const acts = el("div", { class: "ott-acts" });
    if (o.resume_url) {
      acts.appendChild(el("a", { class: "btn primary sm", href: safeUrl(o.resume_url), target: "_blank", rel: "noopener noreferrer" }, o.progress_pct > 1 && o.progress_pct < 95 ? "▶ Resume" : "▶ Watch"));
    }
    if (o.trailer_yt_id) {
      const bTr = el("button", { class: "sm" }, "🎞 Trailer");
      bTr.addEventListener("click", () => openEmbedPlayer(`${o.title} — Official Trailer`, `https://www.youtube-nocookie.com/embed/${o.trailer_yt_id}?autoplay=1`));
      acts.appendChild(bTr);
    }
    const bWl = el("button", { class: "sm" + (o.in_watchlist ? " good" : "") }, o.in_watchlist ? "✓ Listed" : "+ List");
    bWl.addEventListener("click", async () => {
      await api("/api/ott/action", { method: "POST", body: { ott_id: o.ott_id, action: o.in_watchlist ? "watchlist_remove" : "watchlist_add" } });
      toast(o.in_watchlist ? "Removed from watchlist" : "Added to unified watchlist");
      renderCurrentView();
    });
    acts.appendChild(bWl);
    b.appendChild(acts);
    c.appendChild(b);
    return c;
  }

  function renderItemCard(it) {
    const c = el("article", { class: "card" });
    const media = el("div", { class: "card-media" });
    if (it.thumb_rel) media.appendChild(el("img", { src: `/media/${encodeURI(it.thumb_rel)}`, loading: "lazy", alt: it.title }));
    else if (it.thumb_url) media.appendChild(el("img", { src: it.thumb_url, loading: "lazy", alt: it.title }));
    else media.appendChild(el("div", { style: "color:var(--muted);font-size:0.85rem;padding:12px;text-align:center;" }, provLabel(it.platform)));
    media.appendChild(el("span", { class: "plat-badge" }, `${provLabel(it.platform)} · ${it.content_type}`));
    media.appendChild(el("span", { class: "score-badge" }, `★ ${Number(it.score || 6.5).toFixed(1)}`));
    if (it.embed_url) media.appendChild(el("span", { class: "play-badge" }, "▶ Play Inline"));
    media.addEventListener("click", () => {
      if (it.embed_url) openEmbedPlayer(it.title, `${it.embed_url}?autoplay=1`);
      else window.open(safeUrl(it.canonical_url), "_blank", "noopener,noreferrer");
    });
    c.appendChild(media);

    const body = el("div", { class: "card-body" });
    body.appendChild(el("a", { class: "card-title", href: safeUrl(it.canonical_url), target: "_blank", rel: "noopener noreferrer" }, it.title));
    const meta = el("div", { class: "card-meta" });
    if (it.creator_name || it.creator_handle) {
      const cr = el("span", { style: "color:var(--indigo);font-weight:600;cursor:pointer;" }, it.creator_name || it.creator_handle);
      cr.addEventListener("click", () => { state.creator = it.creator_handle; renderCurrentView(); });
      meta.appendChild(cr);
    }
    meta.appendChild(el("span", {}, it.domain));
    meta.appendChild(el("span", {}, `· ${it.space_id}`));
    body.appendChild(meta);
    if (it.summary) body.appendChild(el("div", { class: "card-sum" }, it.summary));

    const chips = el("div", { class: "chips" });
    for (const tg of (it.tags || []).slice(0, 5)) {
      const ch = el("span", { class: "chip" }, `#${tg}`);
      ch.addEventListener("click", () => { state.tag = tg; renderCurrentView(); });
      chips.appendChild(ch);
    }
    body.appendChild(chips);

    const acts = el("div", { class: "card-acts" });
    const bLike = el("button", { class: "sm" + (it.like_state > 0 ? " rose" : "") }, it.like_state > 0 ? "♥ Liked" : "♥ Like");
    bLike.addEventListener("click", async () => {
      const next = it.like_state > 0 ? "unlike" : "like";
      const r = await api("/api/item/feedback", { method: "POST", body: { item_id: it.item_id, action: next } });
      it.like_state = r.like_state;
      bLike.classList.toggle("rose", it.like_state > 0);
      bLike.textContent = it.like_state > 0 ? "♥ Liked" : "♥ Like";
      toast(it.like_state > 0 ? "Liked ♥ — Taste engine boosted" : "Like removed");
    });
    const bDis = el("button", { class: "sm rose", title: "Dislike & hide" }, "👎");
    bDis.addEventListener("click", async () => {
      await api("/api/item/feedback", { method: "POST", body: { item_id: it.item_id, action: "dislike" } });
      c.remove();
      toast("Hidden — future feed adjusted away");
    });
    const bSave = el("button", { class: "sm" + (it.status === "saved" ? " good" : "") }, it.status === "saved" ? "★ Saved" : "★ Save");
    bSave.addEventListener("click", async () => {
      const act = it.status === "saved" ? "fresh" : "save";
      await api("/api/item/feedback", { method: "POST", body: { item_id: it.item_id, action: act } });
      it.status = act === "save" ? "saved" : "fresh";
      bSave.classList.toggle("good", it.status === "saved");
      bSave.textContent = it.status === "saved" ? "★ Saved" : "★ Save";
    });
    const bOpen = el("a", { class: "btn sm", href: safeUrl(it.canonical_url), target: "_blank", rel: "noopener noreferrer" }, "↗ Open");
    [bLike, bDis, bSave, bOpen].forEach((n) => acts.appendChild(n));
    body.appendChild(acts);
    c.appendChild(body);
    return c;
  }

  function feedQueryParams(extra = {}) {
    const p = new URLSearchParams(Object.assign({ space_id: state.spaceId, limit: "36" }, extra));
    if (state.platform) p.set("platform", state.platform);
    if (state.creator) p.set("creator", state.creator);
    if (state.domain) p.set("domain", state.domain);
    if (state.tag) p.set("tag", state.tag);
    if (state.query) p.set("q", state.query);
    return p.toString();
  }

  async function renderHome() {
    const root = document.getElementById("viewRoot");
    root.className = "view-root";
    root.textContent = "";

    const [ottRes, feedRes] = await Promise.all([
      api(`/api/ott?space_id=${encodeURIComponent(state.spaceId)}&provider=${encodeURIComponent(state.ottProvider)}&q=${encodeURIComponent(state.query)}`),
      api(`/api/feed?${feedQueryParams({ sort: "smart" })}`)
    ]);

    const otts = ottRes.titles || [];
    if (otts.length) {
      const sh = el("div", { class: "section-head" });
      sh.appendChild(el("h2", {}, "🎬 Continue Watching & OTT Shelf (Netflix · Prime · Hotstar · Apple TV+)"));
      const bAll = el("button", { class: "sm" }, "Open OTT Hub →");
      bAll.addEventListener("click", () => { state.tab = "ott"; renderCurrentView(); });
      sh.appendChild(bAll);
      root.appendChild(sh);
      const shelf = el("div", { class: "ott-shelf" });
      for (const o of otts.slice(0, 10)) shelf.appendChild(renderOttCard(o));
      root.appendChild(shelf);
    }

    const fh = el("div", { class: "section-head" });
    fh.appendChild(el("h2", {}, "✦ Unified Interest Feed (Social · YouTube · Creators · Open Web)"));
    root.appendChild(fh);

    const items = feedRes.items || [];
    if (!items.length) {
      const emp = el("div", { class: "empty" });
      emp.appendChild(el("h3", {}, "Welcome to LoveAll — Your Single Local View"));
      emp.appendChild(el("p", {}, "Connect any browser, pair the LoveAll extension, add YouTube channels/RSS feeds, or drop a Netflix/YouTube/Meta/LinkedIn Takeout export to populate everything in one place."));
      const btn = el("button", { class: "primary" }, "⚡ Open Connect & Import Wizard");
      btn.addEventListener("click", () => { state.tab = "connect"; renderCurrentView(); });
      emp.appendChild(btn);
      root.appendChild(emp);
      return;
    }
    const grid = el("div", { class: "grid" });
    for (const it of items) grid.appendChild(renderItemCard(it));
    root.appendChild(grid);
  }

  async function renderReels() {
    const root = document.getElementById("viewRoot");
    root.className = "view-root reels-mode";
    root.textContent = "";
    const res = await api(`/api/feed?${feedQueryParams({ reels_only: "1", sort: "reels" })}`);
    const items = res.items || [];
    if (!items.length) {
      root.className = "view-root";
      root.appendChild(el("div", { class: "empty" }, "No Reels, YouTube Shorts, or videos captured in this Space yet. Connect YouTube channels or browse Reels with the LoveAll extension."));
      return;
    }
    const track = el("div", { class: "reels-track" });
    for (const it of items) {
      const slide = el("section", { class: "reel-slide" });
      const card = el("div", { class: "reel-card" + (it.content_type === "video" ? " wide" : "") });
      const stage = el("div", { class: "reel-stage" });
      if (it.embed_url) {
        stage.appendChild(el("iframe", { src: it.embed_url, allow: "accelerometer; clipboard-write; encrypted-media; gyroscope; picture-in-picture", allowFullscreen: true }));
      } else if (it.thumb_rel) {
        stage.appendChild(el("img", { src: `/media/${encodeURI(it.thumb_rel)}`, alt: it.title }));
      } else if (it.thumb_url) {
        stage.appendChild(el("img", { src: it.thumb_url, alt: it.title }));
      } else {
        stage.appendChild(el("div", { style: "color:var(--muted);" }, provLabel(it.platform)));
      }
      card.appendChild(stage);
      const foot = el("div", { class: "reel-foot" });
      foot.appendChild(el("div", { style: "font-size:0.74rem;color:var(--indigo);font-weight:700;" }, `${provLabel(it.platform)} · ${it.creator_name || it.domain}`));
      foot.appendChild(el("div", { style: "font-weight:700;margin-top:4px;" }, it.title));
      card.appendChild(foot);
      slide.appendChild(card);

      const rail = el("div", { class: "reel-rail" });
      const bL = el("button", { class: "rail-btn" + (it.like_state > 0 ? " liked" : ""), title: "Like" }, "♥");
      bL.addEventListener("click", async () => {
        const r = await api("/api/item/feedback", { method: "POST", body: { item_id: it.item_id, action: it.like_state > 0 ? "unlike" : "like" } });
        it.like_state = r.like_state;
        bL.classList.toggle("liked", it.like_state > 0);
      });
      const bD = el("button", { class: "rail-btn", title: "Dislike" }, "👎");
      bD.addEventListener("click", async () => {
        await api("/api/item/feedback", { method: "POST", body: { item_id: it.item_id, action: "dislike" } });
        slide.remove();
      });
      const bO = el("a", { class: "btn rail-btn", href: safeUrl(it.canonical_url), target: "_blank", rel: "noopener noreferrer", title: "Open Original" }, "↗");
      [bL, bD, bO].forEach((b) => rail.appendChild(b));
      slide.appendChild(rail);
      track.appendChild(slide);
    }
    root.appendChild(track);
  }

  async function renderOtt() {
    const root = document.getElementById("viewRoot");
    root.className = "view-root";
    root.textContent = "";
    const res = await api(`/api/ott?space_id=${encodeURIComponent(state.spaceId)}&provider=${encodeURIComponent(state.ottProvider)}&q=${encodeURIComponent(state.query)}`);
    const titles = res.titles || [];

    const head = el("div", { class: "section-head" });
    head.appendChild(el("h2", {}, "🎬 Unified OTT Streaming Hub (Netflix · Prime Video · JioHotstar · Apple TV+ · SonyLIV)"));
    root.appendChild(head);

    // Quick Add OTT Show/Movie Form
    const addPanel = el("div", { class: "panel", style: "margin-bottom:16px;" });
    const form = el("form", { style: "display:flex;gap:8px;flex-wrap:wrap;" });
    const fProv = el("select");
    for (const [v, l] of [["netflix", "Netflix"], ["prime_video", "Prime Video"], ["jiohotstar", "JioHotstar"], ["apple_tv", "Apple TV+"], ["sonyliv", "SonyLIV"]]) {
      fProv.appendChild(el("option", { value: v }, l));
    }
    const fTitle = el("input", { type: "text", placeholder: "Add show or movie title to unified Watchlist…", style: "flex:1;min-width:220px;", required: true });
    const fUrl = el("input", { type: "text", placeholder: "Direct watch URL (optional)", style: "flex:1;min-width:180px;" });
    const fSub = el("button", { type: "submit", class: "primary" }, "+ Add to Watchlist");
    [fProv, fTitle, fUrl, fSub].forEach((x) => form.appendChild(x));
    form.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      await api("/api/ott/add", { method: "POST", body: { provider: fProv.value, title: fTitle.value.trim(), resume_url: fUrl.value.trim(), in_watchlist: true, space_id: state.spaceId === "all" ? "entertainment" : state.spaceId } });
      toast(`Added "${fTitle.value.trim()}" to OTT Hub`);
      fTitle.value = "";
      fUrl.value = "";
      await loadAll();
    });
    addPanel.appendChild(form);
    root.appendChild(addPanel);

    if (!titles.length) {
      root.appendChild(el("div", { class: "empty" }, "No OTT titles tracked yet. Watch Netflix, Prime Video, or JioHotstar with the LoveAll extension, import Netflix ViewingActivity.csv, or add a title above."));
      return;
    }
    const grid = el("div", { class: "grid" });
    for (const o of titles) grid.appendChild(renderOttCard(o));
    root.appendChild(grid);
  }

  async function renderCreators() {
    const root = document.getElementById("viewRoot");
    root.className = "view-root";
    root.textContent = "";
    const res = await api(`/api/creators?space_id=${encodeURIComponent(state.spaceId)}&platform=${encodeURIComponent(state.platform)}`);
    const creators = res.creators || [];
    root.appendChild(el("div", { class: "section-head" })).appendChild(el("h2", {}, `👥 Unified Creators, Followers & Subscriptions (${creators.length})`));
    if (!creators.length) {
      root.appendChild(el("div", { class: "empty" }, "No creators captured yet. Connect a YouTube channel, import subscriptions/followers, or browse Instagram/X/LinkedIn with the LoveAll extension."));
      return;
    }
    const grid = el("div", { class: "panel-grid" });
    for (const cr of creators) {
      const p = el("div", { class: "panel" });
      p.appendChild(el("div", { style: "display:flex;justify-content:space-between;align-items:center;" }, "")).appendChild(el("strong", {}, cr.display_name || cr.handle));
      p.appendChild(el("div", { style: "font-size:0.76rem;color:var(--muted);" }, `${provLabel(cr.platform)} · ${cr.relationship} · ${cr.items_count} items · ★ ${Number(cr.affinity_score || 6).toFixed(1)}`));
      const row = el("div", { style: "display:flex;gap:6px;flex-wrap:wrap;" });
      const bView = el("button", { class: "primary sm" }, "View Posts");
      bView.addEventListener("click", () => { state.creator = cr.handle; state.tab = "home"; renderCurrentView(); });
      row.appendChild(bView);
      if (cr.profile_url) row.appendChild(el("a", { class: "btn sm", href: safeUrl(cr.profile_url), target: "_blank", rel: "noopener noreferrer" }, "↗ Profile"));
      p.appendChild(row);
      grid.appendChild(p);
    }
    root.appendChild(grid);
  }

  async function renderTaste() {
    const root = document.getElementById("viewRoot");
    root.className = "view-root";
    root.textContent = "";
    const ins = await api(`/api/insights?space_id=${encodeURIComponent(state.spaceId)}`);
    root.appendChild(el("div", { class: "section-head" })).appendChild(el("h2", {}, "◈ Taste Intelligence & Auto-Learned Open Websites"));

    const pg = el("div", { class: "panel-grid" });
    for (const cl of (ins.taste_clusters || [])) {
      const p = el("div", { class: "panel" });
      p.appendChild(el("h3", {}, `${cl.name} (${cl.category})`));
      p.appendChild(el("div", { class: "card-sum" }, cl.summary || ""));
      const ch = el("div", { class: "chips" });
      for (const tg of (cl.tags || [])) {
        const s = el("span", { class: "chip" }, `#${tg}`);
        s.addEventListener("click", () => { state.tag = tg; state.tab = "home"; renderCurrentView(); });
        ch.appendChild(s);
      }
      p.appendChild(ch);
      pg.appendChild(p);
    }
    const sitesP = el("div", { class: "panel" });
    sitesP.appendChild(el("h3", {}, `Auto-Learned Open Sites (${(ins.learned_sites || []).length})`));
    for (const s of (ins.learned_sites || []).slice(0, 12)) {
      const r = el("div", { class: "row" });
      r.appendChild(el("span", {}, `${s.domain}${s.search_template ? " (search learned)" : ""}`));
      const b = el("button", { class: "sm" }, "Filter");
      b.addEventListener("click", () => { state.domain = s.domain; state.tab = "home"; renderCurrentView(); });
      r.appendChild(b);
      sitesP.appendChild(r);
    }
    pg.appendChild(sitesP);
    root.appendChild(pg);
  }

  function renderConnect() {
    const root = document.getElementById("viewRoot");
    root.className = "view-root";
    root.textContent = "";
    const boot = state.boot || {};
    const pg = el("div", { class: "panel-grid" });

    // 1. Cross-Browser Extension Pairing Code
    const pExt = el("div", { class: "panel" });
    pExt.appendChild(el("h3", {}, "1. Pair Universal Browser Extension (Any Browser)"));
    pExt.appendChild(el("div", { style: "font-size:0.8rem;color:var(--muted);" }, "Load the LoveAll WebExtension in Chrome, Brave, Edge, Firefox, Opera, Vivaldi, Arc, or Eighty and paste this pairing code:"));
    const cb = el("div", { class: "code-box" });
    cb.appendChild(el("span", {}, boot.pairing_token || ""));
    const bCopy = el("button", { class: "sm primary" }, "Copy");
    bCopy.addEventListener("click", () => { navigator.clipboard?.writeText(boot.pairing_token || ""); toast("Pairing code copied!"); });
    cb.appendChild(bCopy);
    pExt.appendChild(cb);
    pg.appendChild(pExt);

    // 2. Auto-Detected Local Browsers
    const pBr = el("div", { class: "panel" });
    pBr.appendChild(el("h3", {}, "2. Sync Any Installed Local Browser"));
    const browsers = boot.browsers || [];
    if (!browsers.length) pBr.appendChild(el("div", { style: "color:var(--muted);font-size:0.82rem;" }, "No local browser history databases auto-detected. Use the WebExtension above."));
    for (const br of browsers) {
      const r = el("div", { class: "row" });
      r.appendChild(el("span", {}, `${br.browser.toUpperCase()} (${br.engine})`));
      const bS = el("button", { class: "sm primary" }, "Sync 30d");
      bS.addEventListener("click", async () => {
        bS.disabled = true;
        const res = await api("/api/connect/browser-sync", { method: "POST", body: { browser: br.browser, days: 30 } });
        const s0 = (res.synced || [{}])[0];
        toast(`Synced ${br.browser}: ${s0.visits || 0} visits, ${s0.items || 0} YT items, ${s0.ott_titles || 0} OTT titles`);
        await loadAll();
      });
      r.appendChild(bS);
      pBr.appendChild(r);
    }
    pg.appendChild(pBr);

    // 3. Connect YouTube Channel or Any RSS/Substack/Reddit Feed
    const pFeed = el("div", { class: "panel" });
    pFeed.appendChild(el("h3", {}, "3. Connect YouTube Channels & RSS / Substack / Reddit"));
    const ytForm = el("form", { style: "display:flex;gap:6px;" });
    const ytInp = el("input", { type: "text", placeholder: "@mkbhd or YouTube channel URL / UC...", style: "flex:1;", required: true });
    ytForm.appendChild(ytInp);
    ytForm.appendChild(el("button", { type: "submit", class: "primary sm" }, "+ YouTube"));
    ytForm.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      try {
        const r = await api("/api/connect/youtube", { method: "POST", body: { channel: ytInp.value.trim(), space_id: state.spaceId === "all" ? "personal" : state.spaceId } });
        toast(`Connected YouTube (${r.feed_title || r.channel_id}): ${r.added} videos added`);
        ytInp.value = "";
        await loadAll();
      } catch (e) { toast(`Error: ${e.message}`); }
    });
    const rssForm = el("form", { style: "display:flex;gap:6px;" });
    const rssInp = el("input", { type: "text", placeholder: "RSS / Atom / Substack / Reddit .rss URL…", style: "flex:1;", required: true });
    rssForm.appendChild(rssInp);
    rssForm.appendChild(el("button", { type: "submit", class: "sm" }, "+ Feed"));
    rssForm.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      try {
        const r = await api("/api/connect/feed", { method: "POST", body: { feed_url: rssInp.value.trim(), space_id: state.spaceId === "all" ? "personal" : state.spaceId } });
        toast(`Connected feed (${r.feed_title || "RSS"}): ${r.added} items added`);
        rssInp.value = "";
        await loadAll();
      } catch (e) { toast(`Error: ${e.message}`); }
    });
    pFeed.appendChild(ytForm);
    pFeed.appendChild(rssForm);
    pg.appendChild(pFeed);

    // 4. Official Takeout / Data Export Importer
    const pImp = el("div", { class: "panel" });
    pImp.appendChild(el("h3", {}, "4. Import Official Data Exports (100% Local)"));
    const impForm = el("form", { style: "display:flex;flex-direction:column;gap:8px;" });
    const impFmt = el("select");
    for (const [v, l] of [
      ["netflix_csv", "Netflix ViewingActivity.csv"],
      ["youtube_csv", "YouTube Takeout subscriptions.csv"],
      ["instagram_json", "Instagram following.json / saved_posts.json"],
      ["facebook_json", "Facebook following.json"],
      ["linkedin_csv", "LinkedIn Connections.csv / Follows.csv"],
      ["opml", "OPML RSS / Podcast Subscriptions"]
    ]) impFmt.appendChild(el("option", { value: v }, l));
    const impFile = el("input", { type: "file", accept: ".csv,.json,.opml,.xml,.txt" });
    const impBtn = el("button", { type: "submit", class: "primary sm" }, "📥 Import File Locally");
    [impFmt, impFile, impBtn].forEach((x) => impForm.appendChild(x));
    impForm.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const f = impFile.files && impFile.files[0];
      if (!f) { toast("Select a file first"); return; }
      const content = await f.text();
      const r = await api("/api/import", { method: "POST", body: { format: impFmt.value, content } });
      toast(`Imported cleanly: ${JSON.stringify(r)}`);
      await loadAll();
    });
    pImp.appendChild(impForm);
    pg.appendChild(pImp);

    // 5. Optional TMDB Key (OTT Posters & Trailers) & Private Space PIN
    const pSec = el("div", { class: "panel" });
    pSec.appendChild(el("h3", {}, "5. OTT Enrichment (TMDB) & Private Vault PIN"));
    const tmdbForm = el("form", { style: "display:flex;gap:6px;" });
    const tmdbInp = el("input", { type: "password", placeholder: boot.has_tmdb_key ? "TMDB API Key saved (enter new to update)" : "Optional free TMDB API key (posters & trailers)", style: "flex:1;" });
    tmdbForm.appendChild(tmdbInp);
    tmdbForm.appendChild(el("button", { type: "submit", class: "sm" }, "Save Key"));
    tmdbForm.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      await api("/api/settings", { method: "POST", body: { tmdb_api_key: tmdbInp.value.trim() } });
      toast("TMDB key saved locally");
      tmdbInp.value = "";
    });
    const pinF = el("form", { style: "display:flex;gap:6px;" });
    const pinNew = el("input", { type: "password", placeholder: "Set PIN for Private Vault (blank clears)", style: "flex:1;" });
    pinF.appendChild(pinNew);
    pinF.appendChild(el("button", { type: "submit", class: "sm rose" }, "Set PIN"));
    pinF.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      await api("/api/spaces/pin", { method: "POST", body: { space_id: "private", pin: pinNew.value.trim() } });
      toast(pinNew.value.trim() ? "Private Vault PIN enabled 🔒" : "Private Vault PIN cleared");
      pinNew.value = "";
      await loadAll();
    });
    pSec.appendChild(tmdbForm);
    pSec.appendChild(pinF);
    pg.appendChild(pSec);

    root.appendChild(pg);
  }

  async function renderCurrentView() {
    updateChrome();
    if (state.tab === "home") await renderHome();
    else if (state.tab === "reels") await renderReels();
    else if (state.tab === "ott") await renderOtt();
    else if (state.tab === "creators") await renderCreators();
    else if (state.tab === "taste") await renderTaste();
    else if (state.tab === "connect") renderConnect();
  }

  async function loadAll() {
    state.boot = await api(`/api/bootstrap?space_id=${encodeURIComponent(state.spaceId)}`);
    renderSpacesBar();
    await renderCurrentView();
  }

  document.querySelectorAll(".nav-btn").forEach((b) => b.addEventListener("click", () => { state.tab = b.dataset.tab; renderCurrentView(); }));
  document.querySelectorAll(".pill[data-platform]").forEach((b) => b.addEventListener("click", () => {
    state.platform = (state.platform === b.dataset.platform) ? "" : (b.dataset.platform || "");
    if (!["home", "reels", "creators"].includes(state.tab)) state.tab = "home";
    renderCurrentView();
  }));
  document.querySelectorAll(".pill[data-ott]").forEach((b) => b.addEventListener("click", () => {
    state.ottProvider = (state.ottProvider === b.dataset.ott) ? "" : (b.dataset.ott || "");
    state.tab = "ott";
    renderCurrentView();
  }));
  document.getElementById("searchBox").addEventListener("keydown", (ev) => {
    if (ev.key === "Enter") { state.query = ev.target.value.trim(); renderCurrentView(); }
  });
  document.getElementById("btnRefresh").addEventListener("click", async () => {
    toast("Refreshing subscriptions, learned sites & local taste intelligence…");
    const targetSp = state.spaceId === "all" ? "personal" : state.spaceId;
    const r = await api("/api/refresh", { method: "POST", body: { space_id: targetSp, use_llm: true } });
    toast(`Refreshed! +${(r.feed_items_added || 0) + ((r.open_sites || {}).added || 0)} new items`);
    await loadAll();
  });
  document.getElementById("playerClose").addEventListener("click", closeEmbedPlayer);
  document.getElementById("playerModal").addEventListener("click", (ev) => { if (ev.target.id === "playerModal") closeEmbedPlayer(); });
  document.getElementById("pinClose").addEventListener("click", () => document.getElementById("pinModal").classList.remove("show"));
  document.getElementById("pinForm").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    try {
      await api("/api/spaces/unlock", { method: "POST", body: { space_id: state.pendingUnlockSpace, pin: document.getElementById("pinInput").value } });
      document.getElementById("pinModal").classList.remove("show");
      state.spaceId = state.pendingUnlockSpace;
      toast("Space unlocked");
      await loadAll();
    } catch (e) { toast(`Unlock failed: ${e.message}`); }
  });

  loadAll().catch((e) => toast(`Init error: ${e.message}`));
})();
