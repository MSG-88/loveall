# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for tiny standalone LoveAll.exe (Windows) / LoveAll.app (macOS) / Linux binary."""
from pathlib import Path

ROOT = Path(SPECPATH).parent.parent

a = Analysis(
    [str(ROOT / "packaging" / "entry.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[
        (str(ROOT / "loveall" / "web" / "index.html"), "loveall/web"),
        (str(ROOT / "loveall" / "web" / "app.css"), "loveall/web"),
        (str(ROOT / "loveall" / "web" / "app.js"), "loveall/web"),
        (str(ROOT / "loveall" / "web" / "manifest.webmanifest"), "loveall/web"),
    ],
    hiddenimports=["loveall.web"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "tkinter", "_tkinter", "unittest", "pydoc", "doctest", "pdb", "lib2to3",
        "test", "distutils", "setuptools", "pkg_resources", "numpy", "scipy", "PIL",
    ],
    noarchive=False,
    optimize=2,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="LoveAll",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
)
