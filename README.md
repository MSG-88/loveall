<div align="center">

<img src="./assets/banner.svg" alt="LoveAll — Everything You Love, One Local View" width="100%" />

<br />

[![Build Installers](https://github.com/MSG-88/loveall/actions/workflows/build-installers.yml/badge.svg)](https://github.com/MSG-88/loveall/actions/workflows/build-installers.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-f43f5e.svg)](./LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-8b7cff.svg)](https://www.python.org/)
[![Zero Cloud Tracking](https://img.shields.io/badge/Privacy-100%25%20Local--First-10b981.svg)](#privacy--security-architecture)
[![Platforms](https://img.shields.io/badge/Platforms-Linux%20%C2%B7%20Windows%20%C2%B7%20macOS%20%C2%B7%20Android-252c45.svg)](#tiny-installers--downloads)

**Stop jumping between 10 different apps.**
**LoveAll** connects to **any browser you already use**, learns your real interests locally, and brings **YouTube, Instagram, Facebook, X/Twitter, LinkedIn, Reddit, Pinterest, Open Web / RSS, and OTT platforms (Netflix, Prime Video, JioHotstar, Apple TV+, SonyLIV)** together into **one calm, intelligent, single-view portal**—with zero cloud tracking.

[Tiny Installers](#-tiny-installers--downloads) · [Features](#-key-capabilities) · [Architecture](#-architecture) · [Quick Start](#-quick-start) · [Browser Extension](#-browser-extension-any-browser) · [OTT & Social Support](#-supported-platforms--compliance)

</div>

---

## Why LoveAll?

Modern attention is fragmented across social feeds, video channels, newsletters, bookmarks, and streaming apps—each fighting to trap you in its own algorithm. **LoveAll** flips the model:

- **One Single View**: Browse your **Continue Watching OTT shelf** (Netflix, Prime Video, JioHotstar, Apple TV+, SonyLIV) right alongside **YouTube videos & Shorts**, **Instagram/X/Facebook/LinkedIn highlights**, **followed creators**, and **fresh articles from open websites you actually visit**.
- **Works With Any Browser**: Keep Chrome, Brave, Edge, Firefox, Safari, Opera, Vivaldi, Arc, Zen, Floorp, or Eighty. LoveAll adapts to your browser via a tiny universal WebExtension + read-only local history/bookmark sync.
- **100% Local-First & Private**: Everything lives in a local SQLite WAL database on your own machine (`127.0.0.1:8788`). No third-party cloud accounts, no telemetry, no ad SDKs.
- **Strict Context Isolation (Spaces)**: Keep **Personal**, **Entertainment & OTT**, **Work & Learning** (LinkedIn, tech blogs, research), and an optional **PIN-Locked Private Vault** completely separated.
- **Ultra-Tiny Footprint**: Zero heavy framework bloat—pure Python stdlib local engine (`~60 KB` `.pyz` / `~68 KB` `.deb`), tiny native Windows `.exe`/`.msi`, macOS `.dmg`, Linux `.AppImage`, and `~2 MB` Android `.apk` with native Share Sheet capture.

---

## ✨ Key Capabilities

<table>
  <tr>
    <td width="50%" valign="top">
      <h3>🎬 Unified OTT &amp; Continue Watching Hub</h3>
      Track watch progress, exact season/episode, unified Watchlist, and ratings across <b>Netflix</b>, <b>Amazon Prime Video</b>, <b>JioHotstar</b>, <b>Apple TV+</b>, and <b>SonyLIV</b>. Enrich automatically with optional free <b>TMDB</b> posters, ratings &amp; official YouTube trailers, and jump back in with 1-click resume links.
    </td>
    <td width="50%" valign="top">
      <h3>▶ Unified Stream + Reels &amp; Shorts Deck</h3>
      Switch seamlessly between a calm Unified Home grid and a vertical snap-scroll <b>Reels &amp; Shorts Deck</b> featuring official inline <code>youtube-nocookie.com</code> playback, trailer previews, and instant <b>Like / Dislike / Save</b> reinforcement that continuously sharpens your feed.
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <h3>👥 Unified Creators, Followers &amp; Subscriptions</h3>
      Every creator, YouTube channel, newsletter, subreddit, and LinkedIn voice you follow—collected passively as you browse or bootstrapped in seconds via 1-click official <b>Takeout Importers</b> (Netflix CSV, YouTube CSV, Meta IG/FB JSON, LinkedIn CSV, OPML).
    </td>
    <td width="50%" valign="top">
      <h3>🌐 Self-Learning Open-Web Explorer</h3>
      Never limited to big platforms. LoveAll automatically learns open websites, blogs, Substacks, and forums from your browsing history—discovering their native search forms, RSS/Atom feeds, and fresh related content automatically.
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <h3>🧠 Pluggable Local AI (Zero-GPU Ready)</h3>
      Auto-discovers local OpenAI-compatible AI servers—<b>Ollama</b> (<code>:11434</code>), <b>LM Studio</b> (<code>:1234</code>), or <b>llama.cpp</b> (<code>:8080</code>)—to synthesize personal taste clusters. Runs smoothly with a fast deterministic behavioral engine even with no GPU installed.
    </td>
    <td width="50%" valign="top">
      <h3>🔒 Multi-Space Isolation &amp; Sensitive-Site Shield</h3>
      Built-in <code>PBKDF2-HMAC-SHA256</code> PIN locking for sensitive Spaces plus a fail-closed shield that <b>never</b> captures banking, email, password vaults, IG DMs, FB Messenger, X DMs, LinkedIn Messaging, Reddit Chat, or account/billing pages.
    </td>
  </tr>
</table>

---

## 🏗 Architecture

```mermaid
flowchart LR
    subgraph Sources["Any Browser · Social · OTT · Open Web"]
        EXT["Universal WebExtension\n(Chrome · Brave · Edge · Firefox · Safari · Arc · Opera)"]
        BR["Local Browser Sync\n(Chromium · Gecko · Safari SQLite)"]
        RSS["Zero-Quota Feeds &amp; APIs\n(YouTube Atom · RSS · Substack · TMDB)"]
        IMP["Official Data Importers\n(Netflix · YouTube · Meta · LinkedIn · OPML)"]
        MOB["Android App Share Sheet\n(Share from Any Mobile App → LoveAll)"]
    end

    subgraph Engine["LoveAll Local Core (127.0.0.1:8788)"]
        SHIELD["Sensitive-Site &amp; DM Shield\nSSRF Guard · Secret Redactor"]
        DB[("SQLite WAL Store\nSpaces · Items · OTT · Creators · Sites")]
        AI["Pluggable Local AI\nOllama · LM Studio · llama.cpp · Behavioral"]
        EXP["Self-Learning Site Explorer\nSearch Forms · RSS · Fresh Picks"]
    end

    subgraph Portal["Single-View Portal (PWA / Desktop / Mobile)"]
        UI["Unified Home · Reels &amp; Shorts · OTT Hub\nCreators Graph · Taste &amp; Sites · Spaces"]
    end

    EXT -->|"Pairing Code (Localhost)"| SHIELD
    BR --> SHIELD
    RSS --> SHIELD
    IMP --> SHIELD
    MOB -->|"Offline Local / Optional LAN"| SHIELD
    SHIELD --> DB
    DB <--> AI
    DB <--> EXP
    DB --> UI
```

---

## 📦 Tiny Installers & Downloads

Download ready-to-install binaries directly from [**LoveAll v1.0.0 Releases**](https://github.com/MSG-88/loveall/releases/tag/v1.0.0) (built automatically via [`.github/workflows/build-installers.yml`](./.github/workflows/build-installers.yml)):

| Platform | Package | Verified Size | Install / Run |
|---|---|---:|---|
| **Android (APK)** | [`LoveAll-1.0.0.apk`](https://github.com/MSG-88/loveall/releases/download/v1.0.0/LoveAll-1.0.0.apk) | **608 KB** | Install APK; tap **Share → LoveAll** inside Instagram, YouTube, Netflix, Prime, JioHotstar, X, or LinkedIn |
| **Android Play Bundle** | [`LoveAll-1.0.0.aab`](https://github.com/MSG-88/loveall/releases/download/v1.0.0/LoveAll-1.0.0.aab) | **959 KB** | Play Store `.aab` release bundle |
| **Debian / Ubuntu / Linux** | [`loveall_1.0.0_all.deb`](https://github.com/MSG-88/loveall/releases/download/v1.0.0/loveall_1.0.0_all.deb) | **69 KB** | `sudo apt install ./loveall_1.0.0_all.deb` then launch **LoveAll** from your app menu |
| **Linux Portable** | [`LoveAll-1.0.0-x86_64.AppImage`](https://github.com/MSG-88/loveall/releases/download/v1.0.0/LoveAll-1.0.0-x86_64.AppImage) | **25 MB** | `chmod +x LoveAll-*.AppImage && ./LoveAll-*.AppImage` |
| **Windows Installer (MSI)** | [`LoveAll-1.0.0.msi`](https://github.com/MSG-88/loveall/releases/download/v1.0.0/LoveAll-1.0.0.msi) | **9.8 MB** | Double-click native WiX v4 MSI installer |
| **Windows Setup (EXE)** | [`LoveAll-Setup-1.0.0.exe`](https://github.com/MSG-88/loveall/releases/download/v1.0.0/LoveAll-Setup-1.0.0.exe) | **9.9 MB** | Double-click NSIS setup (or [`LoveAll-Portable-1.0.0.exe`](https://github.com/MSG-88/loveall/releases/download/v1.0.0/LoveAll-Portable-1.0.0.exe)) |
| **macOS** | [`LoveAll-1.0.0.dmg`](https://github.com/MSG-88/loveall/releases/download/v1.0.0/LoveAll-1.0.0.dmg) | **8.9 MB** | Open `.dmg` and drag **LoveAll.app** to Applications |
| **Universal Single-File** | [`loveall-1.0.0.pyz`](https://github.com/MSG-88/loveall/releases/download/v1.0.0/loveall-1.0.0.pyz) | **61 KB** | `python3 loveall-1.0.0.pyz` (Linux, macOS, or Windows with Python 3.10+) |
| **Browser Extensions** | [`chromium.zip`](https://github.com/MSG-88/loveall/releases/download/v1.0.0/loveall-extension-chromium-1.0.0.zip) · [`firefox.xpi`](https://github.com/MSG-88/loveall/releases/download/v1.0.0/loveall-extension-firefox-1.0.0.xpi) | **8.6 KB** | Chrome, Brave, Edge, Opera, Vivaldi, Arc, Eighty & Firefox |

---

## 🚀 Quick Start

### Run from Source (Zero Third-Party Dependencies)
```bash
git clone https://github.com/MSG-88/loveall.git
cd loveall
python3 -m loveall.cli serve
```
Open **`http://127.0.0.1:8788/`** in any browser.

### Build Local Packages (`.deb`, `.pyz`, Portable Bundle & Extensions)
```bash
python3 packaging/build_local.py
ls -lh dist/
```

### Run Full Automated E2E Test Suite
```bash
PYTHONPATH=. python3 tests/test_loveall_e2e.py
```

---

## 🧩 Browser Extension (Any Browser)

LoveAll connects to your browser using a **1-line local Pairing Code** (`LA-XXXXXX-XXXXXX`)—no complex OS Native Messaging registry scripts required:

1. Open **LoveAll** (`http://127.0.0.1:8788/`) → **Connect & Import** → click **Copy** next to your Pairing Code.
2. Load [`extension/`](./extension/) in your browser:
   - **Chrome / Brave / Edge / Opera / Vivaldi / Arc / Eighty**: open `chrome://extensions` → enable **Developer mode** → **Load unpacked** → select `extension/`.
   - **Firefox / Zen / Floorp**: open `about:debugging#/runtime/this-firefox` → **Load Temporary Add-on** → select `extension/manifest.json`.
3. Click the **LoveAll Companion** toolbar icon, paste your Pairing Code, pick your default Space (`Auto-Route` recommended), optionally enable **Mute all tabs by default**, and click **Pair & Save**.
4. Press **`Alt + S`** on any page, reel, post, or OTT title anytime for instant saving.

---

## 🌍 Supported Platforms & Compliance

> **Legal & Privacy Commitment**: LoveAll **never** bypasses logins, CAPTCHAs, paywalls, or Widevine/FairPlay DRM. All integrations rely exclusively on official public APIs/RSS feeds, user-initiated data exports, and passive local observation of pages you actively view in your own browser.

| Category | Platforms | How LoveAll Integrates |
|---|---|---|
| **Any Browser** | Chrome, Brave, Edge, Firefox, Safari, Opera, Vivaldi, Arc, Zen, Floorp, Eighty | Universal MV3/Firefox WebExtension + read-only local SQLite history & bookmark adapters |
| **Video & Creators** | YouTube (Videos + Shorts) | Zero-quota official YouTube Channel Atom RSS (`feeds/videos.xml`), inline `youtube-nocookie.com` embeds, Google Takeout `subscriptions.csv` |
| **Social Feeds** | Instagram, Facebook, X/Twitter, LinkedIn, Reddit, Pinterest | Passive local browser observer (with CORS-safe visible preview thumbnails) + 1-click official Takeout importers (Meta JSON, LinkedIn CSV) |
| **OTT Streaming** | Netflix, Amazon Prime Video, JioHotstar, Apple TV+, SonyLIV | Passive watch-progress, episode & My-List observer + Netflix `ViewingActivity.csv` importer + optional TMDB catalog & official YouTube trailers + 1-click deep-link resume |
| **Open Web & Feeds** | Any blog, Substack, news site, forum, RSS/Atom, OPML | Self-learning site explorer (search forms, RSS discovery, fresh related links) + OPML importer |

---

## 🛡 Privacy & Security Architecture

- **Loopback-Only Binding**: Binds strictly to `127.0.0.1` with Host DNS-rebinding rejection (`403`), per-boot CSRF tokens (`X-LoveAll-Token`), `HttpOnly; SameSite=Strict` cookies, and strict Content-Security-Policy.
- **Sensitive-Site & DM Shield**: Automatically ignores banking, email, password managers, OAuth/login pages, Instagram DMs, Facebook Messenger, X DMs, LinkedIn Messaging, Reddit Chat, and OTT account/billing routes.
- **Secret Redaction & SSRF Guards**: Strips auth/tracking query parameters (`token`, `utm_*`, `fbclid`, `gclid`), redacts OTPs/emails/JWTs/API keys from snippets, and blocks loopback/private-IP/non-HTTP redirects on all outbound feed fetches.
- **Space PIN Lock**: Protect any Space (such as *Private Vault*) with a `PBKDF2-HMAC-SHA256` (120,000 iterations) PIN; locked Spaces are strictly excluded from all feed, search, OTT, and creator endpoints until unlocked.

---

## 📄 License

Released under the [MIT License](./LICENSE).
