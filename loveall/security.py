"""Central fail-closed security, SSRF, Sensitive-Site/DM Shield, secret redaction & Space PIN auth."""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import os
import re
import secrets
import socket
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

# Sensitive domains NEVER observed, captured, or crawled (banking, email, password vaults, private messengers, auth).
SENSITIVE_DOMAIN_RE = re.compile(
    r"(?:^|\.)(?:"
    r"localhost|local|lan|internal|home\.arpa|"
    r"accounts\.google\.com|mail\.google\.com|drive\.google\.com|docs\.google\.com|myaccount\.google\.com|"
    r"outlook\.live\.com|outlook\.office\.com|login\.microsoftonline\.com|login\.live\.com|"
    r"proton\.me|protonmail\.com|tutanota\.com|icloud\.com|appleid\.apple\.com|"
    r"bitwarden\.com|1password\.com|lastpass\.com|dashlane\.com|keepass|"
    r"okta\.com|auth0\.com|duosecurity\.com|"
    r"console\.aws\.amazon\.com|console\.cloud\.google\.com|portal\.azure\.com|"
    r"hdfcbank|icicibank|sbi\.co\.in|onlinesbi|axisbank|kotak|yesbank|indusind|idfcfirstbank|"
    r"chase\.com|bankofamerica|wellsfargo|citibank|americanexpress|paypal\.com|stripe\.com|"
    r"zerodha|kite\.zerodha|groww|upstox|coinbase|binance|kraken|robinhood|"
    r"incometax\.gov\.in|uidai\.gov\.in|digilocker\.gov\.in|irctc\.co\.in|"
    r"whatsapp\.com|web\.whatsapp\.com|web\.telegram\.org|signal\.org|slack\.com|teams\.microsoft\.com|"
    r"messenger\.com|discord\.com"
    r")(?:$|:)|"
    r"^(?:login|signin|sign-in|auth|sso|oauth|id|banking|netbanking|wallet|pay|checkout|billing)\.",
    re.IGNORECASE,
)

# Private DMs, account settings, billing, and auth paths blocked across social & OTT platforms.
SENSITIVE_PATH_RE = re.compile(
    r"(?i)^/(?:"
    r"login|signin|sign-in|signup|sign-up|logout|oauth|auth|sso|checkout|billing|payment|"
    r"account/security|settings/security|password|reset-password|2fa|mfa|youraccount|account"
    r")(?:/|$)"
)

SOCIAL_PRIVATE_PATHS: Dict[str, re.Pattern[str]] = {
    "instagram.com": re.compile(r"(?i)^/(?:direct|accounts|emails|challenge|session|your_activity)(?:/|$)"),
    "facebook.com": re.compile(r"(?i)^/(?:messages|settings|privacy|login|checkpoint|security|recover)(?:/|$)"),
    "x.com": re.compile(r"(?i)^/(?:messages|settings|i/flow/login|account)(?:/|$)"),
    "twitter.com": re.compile(r"(?i)^/(?:messages|settings|i/flow/login|account)(?:/|$)"),
    "linkedin.com": re.compile(r"(?i)^/(?:messaging|mypreferences|psettings|checkpoint|uas/login|sales)(?:/|$)"),
    "reddit.com": re.compile(r"(?i)^/(?:chat|message|messages|settings|prefs|login|register)(?:/|$)"),
    "netflix.com": re.compile(r"(?i)^/(?:YourAccount|login|signup|password|billing|ProfilesGate)(?:/|$)"),
    "primevideo.com": re.compile(r"(?i)^/(?:ap/signin|gp/buy|settings|mystuff/settings)(?:/|$)"),
    "hotstar.com": re.compile(r"(?i)^/(?:in/)?(?:mypage/settings|paywall|subscribe|login)(?:/|$)"),
}

NOISE_OR_AD_DOMAIN_RE = re.compile(
    r"(?i)(?:^|\.)(?:"
    r"doubleclick\.net|googlesyndication\.com|googleadservices\.com|taboola\.com|outbrain\.com|"
    r"popads\.net|propellerads\.com|adsterra\.com|bing\.com/ck/|go\.microsoft\.com"
    r")(?:$|:)"
)

NON_TARGET_TITLE_RE = re.compile(
    r"(?i)(?:403\s+forbidden|404\s+not\s+found|access\s+denied|just\s+a\s+moment|"
    r"verify\s+you\s+are\s+human|checking\s+your\s+browser|new\s+tab|about:blank|loveall\s+—)"
)

SENSITIVE_QUERY_KEYS = frozenset({
    "token", "access_token", "id_token", "refresh_token", "auth", "jwt", "bearer", "key",
    "api_key", "apikey", "secret", "password", "passwd", "pwd", "session", "session_id",
    "sid", "csrf", "xsrf", "sig", "signature", "code", "state", "nonce", "email", "phone",
    "fbclid", "gclid", "msockid", "igshid", "igsh", "si", "ref_src", "trackingid",
})

SECRET_REDACT_PATTERNS: Tuple[Tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?i)\b(?:otp|pin|passcode|verification\s+code|security\s+code|login\s+code)\b[^\n]{0,20}?\b\d{4,8}\b"), "[REDACTED_OTP]"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"), "[REDACTED_JWT]"),
    (re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"), "[REDACTED_AWS_KEY]"),
    (re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr|github_pat)_[A-Za-z0-9_]{20,}\b"), "[REDACTED_GH_TOKEN]"),
    (re.compile(r"\b(?:sk|pk)_(?:live|test)_[A-Za-z0-9]{16,}\b"), "[REDACTED_API_KEY]"),
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "[REDACTED_EMAIL]"),
)

# Immutable hard legal safety floor across ALL Spaces.
IMMUTABLE_SAFETY_TAGS: Tuple[str, ...] = (
    "csam", "cp", "child abuse", "underage", "nonconsensual", "non-consensual",
    "snuff", "necrophilia", "bestiality", "zoophilia", "gore", "torture",
)

SAFE_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/134.0.0.0 Safari/537.36"
)


def base_domain(url_or_host: str) -> str:
    raw = str(url_or_host or "").strip()
    if not raw:
        return ""
    host = (urllib.parse.urlparse(raw).hostname or "").lower() if "://" in raw else raw.split("/")[0].split(":")[0].lower()
    for prefix in ("www.", "m.", "mobile."):
        if host.startswith(prefix) and len(host) > len(prefix) + 3:
            host = host[len(prefix):]
    return host


def is_sensitive_url(url: str) -> bool:
    raw = str(url or "").strip()
    if not raw:
        return True
    try:
        p = urllib.parse.urlparse(raw)
    except ValueError:
        return True
    if p.scheme.lower() not in ("http", "https"):
        return True
    host = (p.hostname or "").strip().lower()
    if not host or SENSITIVE_DOMAIN_RE.search(host):
        return True
    path = (p.path or "/").strip()
    if SENSITIVE_PATH_RE.search(path):
        return True
    dom = base_domain(raw)
    for target_dom, pat in SOCIAL_PRIVATE_PATHS.items():
        if dom == target_dom or dom.endswith("." + target_dom):
            if pat.search(path):
                return True
    try:
        ip = ipaddress.ip_address(host.strip("[]"))
        if not ip.is_global:
            return True
    except ValueError:
        pass
    return False


def is_noise_or_ad_url(url: str) -> bool:
    dom = base_domain(url)
    return not dom or bool(NOISE_OR_AD_DOMAIN_RE.search(dom) or NOISE_OR_AD_DOMAIN_RE.search(url))


def is_non_target_title(title: str) -> bool:
    return bool(title and NON_TARGET_TITLE_RE.search(str(title)))


def strip_url_secrets(url: str) -> str:
    raw = str(url or "").strip()
    if not raw:
        return ""
    try:
        p = urllib.parse.urlparse(raw)
    except ValueError:
        return ""
    if p.scheme.lower() not in ("http", "https") or not p.hostname:
        return ""
    netloc = f"[{p.hostname}]" if ":" in p.hostname else p.hostname
    if p.port and not ((p.scheme == "http" and p.port == 80) or (p.scheme == "https" and p.port == 443)):
        netloc = f"{netloc}:{p.port}"
    kept = []
    if p.query:
        for k, v in urllib.parse.parse_qsl(p.query, keep_blank_values=False):
            kl = k.lower().strip()
            if kl in SENSITIVE_QUERY_KEYS or kl.startswith("utm_"):
                continue
            if len(v) > 120 and re.fullmatch(r"[A-Za-z0-9._~+/=-]+", v):
                continue
            kept.append((k, v))
    return urllib.parse.urlunparse((p.scheme.lower(), netloc.lower(), p.path or "/", "", urllib.parse.urlencode(kept, doseq=True), ""))


def canonical_url(url: str) -> str:
    u = strip_url_secrets(url)
    if not u:
        return ""
    p = urllib.parse.urlparse(u)
    dom = base_domain(u)
    netloc = f"[{dom}]" if ":" in dom else dom
    if p.port and not ((p.scheme == "http" and p.port == 80) or (p.scheme == "https" and p.port == 443)):
        netloc = f"{netloc}:{p.port}"
    path = p.path.rstrip("/") or "/"
    return urllib.parse.urlunparse((p.scheme, netloc, path, "", p.query, ""))


def url_hash(url: str) -> str:
    return hashlib.sha256((canonical_url(url) or str(url or "")).encode("utf-8", errors="ignore")).hexdigest()[:24]


def redact_secrets(text: str) -> str:
    out = str(text or "")
    for pat, repl in SECRET_REDACT_PATTERNS:
        out = pat.sub(repl, out)
    return out


def sanitize_slug(text: str, max_len: int = 48) -> str:
    s = re.sub(r"[^A-Za-z0-9_-]+", "-", str(text or "").strip().lower()).strip("-_")
    return (s[:max_len].strip("-_")) or "item"


def safe_child_path(parent: Path, *parts: str) -> Path:
    parent_res = parent.resolve()
    cleaned = []
    for part in parts:
        p = str(part or "").replace("\\", "/").strip("/")
        if not p or p in (".", "..") or "/" in p:
            raise ValueError(f"Unsafe path segment: {part!r}")
        cleaned.append(p)
    target = parent_res.joinpath(*cleaned).resolve()
    if parent_res != target and parent_res not in target.parents:
        raise ValueError(f"Path traversal blocked: {target}")
    return target


def validate_public_http_url(url: str, resolve_dns: bool = True) -> Tuple[bool, str]:
    raw = str(url or "").strip()
    if not raw or len(raw) > 2048:
        return False, "empty_or_overlong"
    try:
        p = urllib.parse.urlparse(raw)
    except ValueError:
        return False, "malformed"
    if p.scheme.lower() not in ("http", "https"):
        return False, f"scheme:{p.scheme}"
    if p.username or p.password:
        return False, "userinfo"
    host = (p.hostname or "").strip().lower()
    if not host or SENSITIVE_DOMAIN_RE.search(host):
        return False, "sensitive_domain"
    try:
        ip = ipaddress.ip_address(host.strip("[]"))
        if not ip.is_global:
            return False, f"non_public_ip:{ip}"
        return True, "ok"
    except ValueError:
        pass
    if resolve_dns:
        try:
            infos = socket.getaddrinfo(host, p.port or (443 if p.scheme == "https" else 80), type=socket.SOCK_STREAM)
        except OSError as exc:
            return False, f"dns:{exc}"
        for info in infos:
            try:
                ip = ipaddress.ip_address(info[4][0].split("%")[0])
            except ValueError:
                return False, "bad_ip"
            if not ip.is_global:
                return False, f"ssrf:{ip}"
    return True, "ok"


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    max_redirections = 5

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        ok, reason = validate_public_http_url(newurl, resolve_dns=True)
        if not ok:
            raise urllib.error.URLError(f"Redirect blocked ({reason})")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _safe_opener() -> urllib.request.OpenerDirector:
    op = urllib.request.OpenerDirector()
    for h in (
        urllib.request.ProxyHandler({}),
        urllib.request.UnknownHandler(),
        urllib.request.HTTPHandler(),
        urllib.request.HTTPSHandler(),
        urllib.request.HTTPDefaultErrorHandler(),
        _SafeRedirectHandler(),
        urllib.request.HTTPErrorProcessor(),
    ):
        op.add_handler(h)
    return op


def safe_http_fetch(
    url: str,
    *,
    timeout_s: float = 12.0,
    max_bytes: int = 1_500_000,
    headers: Optional[Dict[str, str]] = None,
) -> Tuple[int, bytes, Dict[str, str], str]:
    ok, reason = validate_public_http_url(url, resolve_dns=True)
    if not ok:
        return 0, b"", {"x-block-reason": reason}, url
    req_h = {
        "User-Agent": SAFE_USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml,application/json;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
    }
    if headers:
        req_h.update(headers)
    req = urllib.request.Request(url, headers=req_h, method="GET")
    try:
        with _safe_opener().open(req, timeout=timeout_s) as resp:
            final_u = resp.geturl() or url
            if not validate_public_http_url(final_u, resolve_dns=False)[0]:
                return 0, b"", {"x-block-reason": "unsafe_final"}, final_u
            chunks, tot = [], 0
            while tot < max_bytes:
                c = resp.read(min(65536, max_bytes - tot))
                if not c:
                    break
                chunks.append(c)
                tot += len(c)
            return int(getattr(resp, "status", 200)), b"".join(chunks), {k.lower(): v for k, v in resp.headers.items()}, final_u
    except urllib.error.HTTPError as he:
        return int(he.code), b"", {k.lower(): v for k, v in (he.headers.items() if he.headers else [])}, url
    except Exception as exc:
        return 0, b"", {"x-error": str(exc)[:160]}, url


# --- Space PIN Hashing (PBKDF2-HMAC-SHA256) ---

def hash_pin(pin: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt, 120_000)
    return f"pbkdf2_sha256$120000${salt.hex()}${dk.hex()}"


def verify_pin(pin: str, stored: str) -> bool:
    if not stored or "$" not in stored:
        return False
    try:
        alg, iters_s, salt_hex, dk_hex = stored.split("$", 3)
        if alg != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), bytes.fromhex(salt_hex), int(iters_s))
        return hmac.compare_digest(dk.hex(), dk_hex)
    except Exception:
        return False


class ContentFilter:
    """Fail-closed per-space blocklist enforcing immutable legal safety floor + user blocks."""

    def __init__(self, extra_tags: Iterable[str] = (), extra_domains: Iterable[str] = ()) -> None:
        merged = list(dict.fromkeys([t.lower() for t in IMMUTABLE_SAFETY_TAGS] + [str(x).strip().lower() for x in extra_tags if len(str(x).strip()) >= 2]))
        self._domains = {base_domain(d) for d in extra_domains if base_domain(d)}
        alts = [re.escape(t).replace(r"\ ", r"[\s_-]+") for t in sorted(merged, key=len, reverse=True)]
        self._re = re.compile(r"(?i)(?<![a-z0-9])(?:" + "|".join(alts) + r")(?![a-z0-9])") if alts else None

    def is_blocked_domain(self, url_or_dom: str) -> bool:
        d = base_domain(url_or_dom)
        return not d or d in self._domains or any(d.endswith("." + b) for b in self._domains)

    def match_text(self, text: str) -> Tuple[bool, str]:
        if not text:
            return False, ""
        if self._re is None:
            return True, "uninitialized"
        m = self._re.search(str(text))
        return (True, m.group(0).lower()) if m else (False, "")
