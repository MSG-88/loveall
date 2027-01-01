const DEFAULTS = { endpoint: "http://127.0.0.1:8788", pairingToken: "", activeSpace: "auto", muteByDefault: false };

async function init() {
  const s = Object.assign({}, DEFAULTS, await chrome.storage.local.get(Object.keys(DEFAULTS)));
  document.getElementById("pairingToken").value = s.pairingToken || "";
  document.getElementById("activeSpace").value = s.activeSpace || "auto";
  document.getElementById("muteByDefault").checked = Boolean(s.muteByDefault);

  document.getElementById("btnSave").addEventListener("click", async () => {
    const tok = document.getElementById("pairingToken").value.trim();
    const sp = document.getElementById("activeSpace").value;
    const mute = document.getElementById("muteByDefault").checked;
    await chrome.storage.local.set({ pairingToken: tok, activeSpace: sp, muteByDefault: mute });
    const st = document.getElementById("status");
    try {
      const r = await fetch(`${s.endpoint}/api/extension/ping`, { headers: { "X-LoveAll-Pairing": tok } });
      st.style.color = r.ok ? "#10b981" : "#f43f5e";
      st.textContent = r.ok ? "✓ Connected to local LoveAll!" : "✕ Invalid pairing code or LoveAll offline";
    } catch (_) {
      st.style.color = "#f59e0b";
      st.textContent = "Saved! Start LoveAll locally on :8788";
    }
  });

  document.getElementById("btnClip").addEventListener("click", () => {
    chrome.runtime.sendMessage({ cmd: "manual_clip_active_tab" });
    document.getElementById("status").textContent = "♥ Saved current tab to LoveAll!";
  });

  document.getElementById("btnOpen").addEventListener("click", () => {
    chrome.tabs.create({ url: `${s.endpoint}/` });
  });
}
init();
