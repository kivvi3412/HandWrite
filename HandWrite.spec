# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置：生成 dist/HandWrite/HandWrite.exe（onedir，启动快）。"""

import os
import sys

project_root = os.path.abspath(os.getcwd())

a = Analysis(
    ["main.py"],
    pathex=[project_root],
    binaries=[],
    # 字体库与图标同时打入包内作为兜底；发行压缩包里还会在 exe 同级附带 ttf_library 方便用户增删字体
    datas=[("ttf_library", "ttf_library"), ("icon/icon.jpeg", "icon")],
    hiddenimports=[
        "handwriting",
        "docx_render",
        "document",
        "doc_canvas",
        "fitz",
        "docx",
        "lxml.etree",
        "lxml._elementpath",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "numpy", "matplotlib", "pytest", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtNetwork"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="HandWrite",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    icon="icon/icon.ico" if sys.platform == "win32" else None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="HandWrite",
)