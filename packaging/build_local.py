#!/usr/bin/env python3
"""Build tiny, verified local installables for LoveAll:
  1. dist/loveall-<ver>.pyz                (~45 KB single-file cross-platform executable zipapp)
  2. dist/loveall_<ver>_all.deb            (~50 KB native Debian/Ubuntu/Eternity .deb package)
  3. dist/loveall-extension-chromium.zip   (~10 KB Chromium/Brave/Edge/Opera/Vivaldi/Arc/Eighty extension)
  4. dist/loveall-extension-firefox.xpi    (~10 KB Firefox/Zen/Floorp signed-ready extension bundle)
  5. dist/loveall-portable-<ver>.tar.gz    (~60 KB Linux/macOS/Windows portable launcher bundle)
"""
from __future__ import annotations

import hashlib
import os
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import zipapp
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
VERSION = "1.0.0"


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def build_zipapp() -> Path:
    """Create tiny ~45 KB self-contained Python zipapp executable (Linux/macOS/Windows)."""
    out = DIST / f"loveall-{VERSION}.pyz"
    with tempfile.TemporaryDirectory(prefix="loveall-pyz-") as td:
        stage = Path(td)
        shutil.copytree(
            ROOT / "loveall",
            stage / "loveall",
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo"),
        )
        (stage / "__main__.py").write_text(
            "import sys\n"
            "from loveall.launcher import launch_desktop\n"
            "from loveall.cli import main as cli_main\n"
            "if len(sys.argv) > 1 and sys.argv[1] in ('serve','browsers','sync','refresh','status','-h','--help'):\n"
            "    raise SystemExit(cli_main())\n"
            "raise SystemExit(launch_desktop())\n",
            encoding="utf-8",
        )
        zipapp.create_archive(
            stage,
            target=out,
            interpreter="/usr/bin/env python3",
            compressed=True,
        )
    os.chmod(out, 0o755)
    return out


def build_extensions() -> tuple[Path, Path]:
    """Package Cross-Browser WebExtension as .zip (Chromium family) and .xpi (Firefox family)."""
    ext_dir = ROOT / "extension"
    chrome_zip = DIST / f"loveall-extension-chromium-{VERSION}.zip"
    ff_xpi = DIST / f"loveall-extension-firefox-{VERSION}.xpi"
    for target in (chrome_zip, ff_xpi):
        with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
            for p in sorted(ext_dir.rglob("*")):
                if p.is_file():
                    zf.write(p, arcname=p.relative_to(ext_dir).as_posix())
    return chrome_zip, ff_xpi


def build_deb(pyz_path: Path) -> Path | None:
    """Build native Debian/Ubuntu/Eternity .deb package using dpkg-deb."""
    if not shutil.which("dpkg-deb"):
        return None
    out_deb = DIST / f"loveall_{VERSION}_all.deb"
    with tempfile.TemporaryDirectory(prefix="loveall-deb-") as td:
        pkg = Path(td) / f"loveall_{VERSION}_all"
        (pkg / "DEBIAN").mkdir(parents=True)
        (pkg / "usr" / "lib" / "loveall").mkdir(parents=True)
        (pkg / "usr" / "bin").mkdir(parents=True)
        (pkg / "usr" / "share" / "applications").mkdir(parents=True)
        (pkg / "usr" / "share" / "icons" / "hicolor" / "scalable" / "apps").mkdir(parents=True)
        (pkg / "usr" / "lib" / "systemd" / "user").mkdir(parents=True)

        # Install tiny zipapp + CLI wrapper
        dst_pyz = pkg / "usr" / "lib" / "loveall" / "loveall.pyz"
        shutil.copy2(pyz_path, dst_pyz)
        os.chmod(dst_pyz, 0o755)

        bin_wrap = pkg / "usr" / "bin" / "loveall"
        bin_wrap.write_text("#!/usr/bin/env sh\nexec python3 /usr/lib/loveall/loveall.pyz \"$@\"\n", encoding="utf-8")
        os.chmod(bin_wrap, 0o755)

        # Copy WebExtension into /usr/share/loveall/extension for 1-click loading
        shutil.copytree(ROOT / "extension", pkg / "usr" / "share" / "loveall" / "extension")

        # Desktop entry + SVG icon
        shutil.copy2(ROOT / "packaging" / "assets" / "loveall.svg", pkg / "usr" / "share" / "icons" / "hicolor" / "scalable" / "apps" / "loveall.svg")
        (pkg / "usr" / "share" / "applications" / "loveall.desktop").write_text(
            "[Desktop Entry]\n"
            "Type=Application\n"
            "Name=LoveAll\n"
            "GenericName=Unified Social, Creator & OTT Portal\n"
            "Comment=Everything you love in one local private view\n"
            "Exec=/usr/bin/loveall\n"
            "Icon=loveall\n"
            "Terminal=false\n"
            "Categories=Network;AudioVideo;Utility;\n"
            "StartupNotify=true\n",
            encoding="utf-8",
        )

        # Optional user systemd service
        (pkg / "usr" / "lib" / "systemd" / "user" / "loveall.service").write_text(
            "[Unit]\nDescription=LoveAll Local Single-View Hub\nAfter=network-online.target\n\n"
            "[Service]\nType=simple\nExecStart=/usr/bin/python3 /usr/lib/loveall/loveall.pyz serve\nRestart=on-failure\nRestartSec=5\n\n"
            "[Install]\nWantedBy=default.target\n",
            encoding="utf-8",
        )

        installed_kb = max(64, sum(p.stat().st_size for p in pkg.rglob("*") if p.is_file()) // 1024)
        (pkg / "DEBIAN" / "control").write_text(
            f"Package: loveall\n"
            f"Version: {VERSION}\n"
            f"Section: net\n"
            f"Priority: optional\n"
            f"Architecture: all\n"
            f"Depends: python3 (>= 3.10)\n"
            f"Installed-Size: {installed_kb}\n"
            f"Maintainer: MSG-88 <muthu.g.subramanian@outlook.com>\n"
            f"Description: LoveAll — Local-first single-view hub for Social, Creators, Open Web & OTT\n"
            f" Unifies YouTube, Instagram, Facebook, X, LinkedIn, Reddit, Netflix,\n"
            f" Prime Video, JioHotstar, Apple TV+ and open websites in one local portal.\n",
            encoding="utf-8",
        )

        postinst = pkg / "DEBIAN" / "postinst"
        postinst.write_text(
            "#!/bin/sh\nset -e\n"
            "command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database -q /usr/share/applications || true\n"
            "command -v gtk-update-icon-cache >/dev/null 2>&1 && gtk-update-icon-cache -q /usr/share/icons/hicolor || true\n"
            "exit 0\n",
            encoding="utf-8",
        )
        os.chmod(postinst, 0o755)

        subprocess.run(["dpkg-deb", "--root-owner-group", "--build", str(pkg), str(out_deb)], check=True)
    return out_deb


def build_portable_bundle(pyz_path: Path, chrome_zip: Path, ff_xpi: Path) -> Path:
    """Create tiny cross-platform portable archive with 1-click launchers for Windows, macOS & Linux."""
    out = DIST / f"loveall-portable-{VERSION}.tar.gz"
    with tempfile.TemporaryDirectory(prefix="loveall-port-") as td:
        base = Path(td) / f"LoveAll-{VERSION}"
        base.mkdir()
        shutil.copy2(pyz_path, base / "loveall.pyz")
        shutil.copy2(chrome_zip, base / chrome_zip.name)
        shutil.copy2(ff_xpi, base / ff_xpi.name)
        shutil.copy2(ROOT / "README.md", base / "README.md")

        (base / "LoveAll.bat").write_text(
            "@echo off\r\n"
            "where py >nul 2>nul && (start \"\" py -3 \"%~dp0loveall.pyz\" & exit /b 0)\r\n"
            "start \"\" pythonw \"%~dp0loveall.pyz\"\r\n",
            encoding="utf-8",
        )
        cmd_mac = base / "LoveAll.command"
        cmd_mac.write_text("#!/bin/sh\ncd \"$(dirname \"$0\")\"\nexec python3 ./loveall.pyz\n", encoding="utf-8")
        os.chmod(cmd_mac, 0o755)

        sh_lin = base / "loveall.sh"
        sh_lin.write_text("#!/usr/bin/env sh\nexec python3 \"$(dirname \"$0\")/loveall.pyz\" \"$@\"\n", encoding="utf-8")
        os.chmod(sh_lin, 0o755)

        with tarfile.open(out, "w:gz") as tf:
            tf.add(base, arcname=f"LoveAll-{VERSION}")
    return out


def main() -> int:
    DIST.mkdir(parents=True, exist_ok=True)
    artifacts: list[Path] = []

    pyz = build_zipapp()
    artifacts.append(pyz)

    chrome_zip, ff_xpi = build_extensions()
    artifacts.extend([chrome_zip, ff_xpi])

    deb = build_deb(pyz)
    if deb:
        artifacts.append(deb)

    portable = build_portable_bundle(pyz, chrome_zip, ff_xpi)
    artifacts.append(portable)

    # Write SHA256SUMS.txt
    sums_lines = [f"{_sha256(a)}  {a.name}" for a in artifacts]
    (DIST / "SHA256SUMS.txt").write_text("\n".join(sums_lines) + "\n", encoding="utf-8")

    print("=== BUILT TINY LOVEALL ARTIFACTS ===")
    for a in artifacts:
        kb = a.stat().st_size / 1024.0
        print(f"  {a.name:42s}  {kb:7.1f} KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
