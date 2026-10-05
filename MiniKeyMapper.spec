# -*- mode: python ; coding: utf-8 -*-
# Construction : pyinstaller --noconfirm MiniKeyMapper.spec

a = Analysis(
    ['MiniKeyMapper.pyw'],
    pathex=[],
    binaries=[],
    datas=[('mkm.ico', '.'), ('LICENSE', '.'), ('THIRD-PARTY-NOTICES.txt', '.'), ('minikey/help', 'minikey/help')],
    hiddenimports=['hid'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['tkinter'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='MiniKeyMapper',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['mkm.ico'],
)
