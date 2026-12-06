# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_submodules

hiddenimports = ['pymem.process', 'field_detector', 'netplay_players', 'positions', 'match_archive']
hiddenimports += collect_submodules('pymem')


a = Analysis(
    ['D:/Goal 4 Tracker/goal4_exe.py'],
    pathex=[],
    binaries=[],
    datas=[('D:/Goal 4 Tracker/pads.json', '.'), ('D:/Goal 4 Tracker/teams.json', '.'), ('D:/Goal 4 Tracker/frontend', 'frontend')],
    hiddenimports=hiddenimports,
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
    name='Goal4Tracker',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
