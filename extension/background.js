// LoveAll Cross-Browser Companion Service Worker (Chrome, Brave, Edge, Firefox, Opera, Vivaldi, Arc, Eighty)
const DEFAULT_CFG = {
  endpoint: "http://127.0.0.1:8788",
  pairingToken: "",
  activeSpace: "auto",
  muteByDefault: false,
  enabled: true
};

const SENSITIVE_HOST_RE = /(?:^|\.)(?:localhost|127\.0\.0\.1|accounts\.google\.com|mail\.google\.com|drive\.google\.com|outlook\.live\.com|login\.microsoftonline\.com|proton\.me|icloud\.com|bitwarden\.com|1password\.com|hdfcbank|icicibank|sbi\.co\.in|chase\.com|paypal\.com|stripe\.com|whatsapp\.com|telegram\.org|signal\.org|slack\.com|teams\.microsoft\.com|messenger\.com|discord\.com)(?:$|:)|^(?:login|signin|auth|sso|oauth|banking|netbanking|wallet|checkout|billing)\./i;

let cfg = Object.assign({}, DEFAULT_CFG);

async function loadCfg() {
  try {
    const stored = await chrome.storage.local.get(Object.keys(DEFAULT_CFG));
    cfg = Object.assign({}, DEFAULT_CFG, stored || {});
  } catch (_) {}
}
loadCfg();

chrome.storage.onChanged.addListener((changes) => {
  for (const [k, v] of Object.entries(changes)) cfg[k] = v.newValue;
  if (changes.muteByDefault && changes.muteByDefault.newValue === true) muteAllTabs();
});

function isSafeUrl(rawUrl) {
  if (!rawUrl) return false;
  try {
    const u = new URL(rawUrl);
    if (u.protocol !== "http:" && u.protocol !== "https:") return false;
    const h = (u.hostname || "").toLowerCase();
    if (!h || SENSITIVE_HOST_RE.test(h) || /^(10\.|127\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)/.test(h)) return false;
    const p = (u.pathname || "").toLowerCase();
    if (/instagram\.com$/.test(h) && /^\/(?:direct|accounts|emails|challenge)\b/.test(p)) return false;
    if (/facebook\.com$/.test(h) && /^\/(?:messages|settings|privacy|login)\b/.test(p)) return false;
    if (/(?:x|twitter)\.com$/.test(h) && /^\/(?:messages|settings|account)\b/.test(p)) return false;
    if (/linkedin\.com$/.test(h) && /^\/(?:messaging|psettings|mypreferences)\b/.test(p)) return false;
    if (/reddit\.com$/.test(h) && /^\/(?:chat|message|settings|prefs)\b/.test(p)) return false;
    if (/netflix\.com$/.test(h) && /^\/(?:youraccount|login|billing)\b/.test(p)) return false;
    return true;
  } catch (_) { return false; }
}

// Optional Mute-All-Tabs-By-Default mode (respects explicit manual unmute)
function muteTabIfEnabled(tab) {
  if (!cfg.muteByDefault || !tab || typeof tab.id !== "number") return;
  const mi = tab.mutedInfo || {};
  if (mi.reason === "user" && mi.muted === false) return;
  if (!mi.muted) chrome.tabs.update(tab.id, { muted: true }).catch(() => {});
}

function muteAllTabs() {
  if (!cfg.muteByDefault) return;
  chrome.tabs.query({}, (tabs) => { (tabs || []).forEach(muteTabIfEnabled); });
}

chrome.tabs.onCreated.addListener((tab) => muteTabIfEnabled(tab));
chrome.tabs.onUpdated.addListener((_id, info, tab) => {
  if (info.audible === true || info.status === "loading") muteTabIfEnabled(tab);
});

async function postToLoveAll(payload) {
  if (!cfg.enabled || !cfg.pairingToken) return;
  const targetUrl = payload.page_url || payload.url || "";
  if (!isSafeUrl(targetUrl)) return;
  if (cfg.activeSpace && cfg.activeSpace !== "auto" && !payload.space_id) {
    payload.space_id = cfg.activeSpace;
  }
  try {
    await fetch(`${cfg.endpoint.replace(/\/$/, "")}/api/extension/ingest`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-LoveAll-Pairing": cfg.pairingToken
      },
      body: JSON.stringify(payload)
    });
  } catch (_) {
    // Local LoveAll server offline — silently ignore without slowing browsing.
  }
}

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (!msg) return;
  if (msg.cmd === "manual_clip_active_tab") {
    chrome.tabs.query({ active: true, currentWindow: true }, (tabs) => {
      const t = tabs && tabs[0];
      if (t && t.id) chrome.tabs.sendMessage(t.id, { cmd: "trigger_manual_save" }).catch(() => {});
    });
    sendResponse({ ok: true });
    return;
  }
  if (!sender || !sender.tab || !sender.tab.url) return;
  const pageUrl = (typeof msg.page_url === "string" && isSafeUrl(msg.page_url)) ? msg.page_url : sender.tab.url;
  const payload = Object.assign({ url: pageUrl, page_url: pageUrl, title: sender.tab.title || "" }, msg);

  // CORS-safe visible-tab JPEG thumbnail fallback when active page's <canvas> was cross-origin tainted
  if ((payload.event_type === "media_capture" || payload.event_type === "ott_session" || payload.event_type === "manual_save") && !payload.poster_data && sender.tab.active && isSafeUrl(pageUrl)) {
    try {
      chrome.tabs.captureVisibleTab(sender.tab.windowId, { format: "jpeg", quality: 52 }, (dataUrl) => {
        if (!chrome.runtime.lastError && typeof dataUrl === "string" && dataUrl.startsWith("data:image/jpeg;base64,") && dataUrl.length <= 260000) {
          payload.poster_data = dataUrl;
        }
        postToLoveAll(payload);
      });
      return;
    } catch (_) {}
  }
  postToLoveAll(payload);
});
