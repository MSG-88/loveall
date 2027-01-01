"""Cross-platform OS-native paths, atomic file I/O, and portable lockfile primitives (Linux/macOS/Windows)."""
from __future__ import annotations

import contextlib
import datetime as dt
import json
import os
import platform
import tempfile
import time
from pathlib import Path
from typing import Any, Iterator, Optional

APP_NAME = "LoveAll"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = int(os.environ.get("LOVEALL_PORT", "8788") or "8788")
DEFAULT_CACHE_QUOTA_GB = float(os.environ.get("LOVEALL_CACHE_QUOTA_GB", "2.0") or "2.0")


def get_app_data_dir() -> Path:
    """Resolve OS-standard local user data directory (override via LOVEALL_DATA_DIR)."""
    override = os.environ.get("LOVEALL_DATA_DIR", "").strip()
    if override:
        return Path(override).expanduser().resolve()
    sys_name = platform.system().lower()
    home = Path.home()
    if sys_name == "darwin":
        return home / "Library" / "Application Support" / APP_NAME
    if sys_name == "windows":
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA") or str(home / "AppData" / "Local")
        return Path(base) / APP_NAME
    xdg = os.environ.get("XDG_DATA_HOME", "").strip()
    return (Path(xdg).expanduser() if xdg else home / ".local" / "share") / "loveall"


DATA_DIR = get_app_data_dir()
DB_PATH = DATA_DIR / "loveall.db"
MEDIA_DIR = DATA_DIR / "media"
LOCKS_DIR = DATA_DIR / "locks"
SETTINGS_PATH = DATA_DIR / "settings.json"
PACKAGE_DIR = Path(__file__).resolve().parent
WEB_DIR = PACKAGE_DIR / "web"


def read_web_asset(name: str) -> Optional[bytes]:
    """Read bundled web assets seamlessly across source dir, .pyz zipapp, wheel, and PyInstaller .exe/.app."""
    clean = str(name or "").strip().lstrip("/")
    if not clean or "/" in clean or "\\" in clean or clean in (".", ".."):
        return None
    import sys
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        p = Path(meipass) / "loveall" / "web" / clean
        if p.is_file():
            return p.read_bytes()
    local_p = WEB_DIR / clean
    if local_p.is_file():
        return local_p.read_bytes()
    try:
        import importlib.resources as ilr
        return ilr.files("loveall.web").joinpath(clean).read_bytes()
    except Exception:
        return None


def ensure_private_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    if os.name == "posix":
        try:
            os.chmod(path, 0o700)
        except OSError:
            pass
    return path


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).astimezone().isoformat(timespec="seconds")


def write_bytes_atomic(path: Path, data: bytes, mode: int = 0o600) -> Path:
    ensure_private_dir(path.parent)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp")
    tmp_path = Path(tmp_name)
    closed = False
    replaced = False
    try:
        if os.name == "posix":
            os.fchmod(fd, mode)
        view = memoryview(data)
        total = 0
        while total < len(view):
            w = os.write(fd, view[total:])
            if w <= 0:
                raise OSError("short write")
            total += w
        os.fsync(fd)
        os.close(fd)
        closed = True
        os.replace(tmp_path, path)
        replaced = True
        return path
    finally:
        if not closed:
            try:
                os.close(fd)
            except OSError:
                pass
        if not replaced:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass


def write_text_atomic(path: Path, text: str, mode: int = 0o600) -> Path:
    return write_bytes_atomic(path, text.encode("utf-8"), mode=mode)


def save_json_atomic(path: Path, payload: Any, mode: int = 0o600) -> Path:
    return write_text_atomic(path, json.dumps(payload, indent=2, ensure_ascii=False) + "\n", mode=mode)


def load_json_safe(path: Path, default: Any = None) -> Any:
    try:
        if path.is_file():
            return json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, ValueError):
        pass
    return default


@contextlib.contextmanager
def portable_file_lock(lock_name: str, wait_s: float = 10.0) -> Iterator[bool]:
    """Cross-platform advisory lock (fcntl on POSIX, msvcrt on Windows, atomic-create fallback)."""
    ensure_private_dir(LOCKS_DIR)
    lock_path = LOCKS_DIR / f"{lock_name}.lock"
    fh = open(lock_path, "a+b")
    acquired = False
    deadline = time.monotonic() + max(0.1, wait_s)
    try:
        while True:
            try:
                if os.name == "posix":
                    import fcntl  # local import only on POSIX
                    fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                elif os.name == "nt":
                    import msvcrt  # local import only on Windows
                    msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                acquired = True
                break
            except (BlockingIOError, OSError):
                if time.monotonic() >= deadline:
                    break
                time.sleep(0.15)
        yield acquired
    finally:
        if acquired:
            try:
                if os.name == "posix":
                    import fcntl
                    fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
                elif os.name == "nt":
                    import msvcrt
                    fh.seek(0)
                    msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
            except OSError:
                pass
        fh.close()
