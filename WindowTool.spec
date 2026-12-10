# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['E:/Workplace/WorkbuddyAI/2026-11-27-19-57-13/WindowTool/app.py'],
    pathex=[],
    binaries=[],
    datas=[('E:/Workplace/WorkbuddyAI/2026-11-27-19-57-13/WindowTool/assets/icon.ico', 'assets')],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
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
    name='WindowTool',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['E:/Workplace/WorkbuddyAI/2026-11-27-19-57-13/WindowTool/assets/icon.ico'],
)
