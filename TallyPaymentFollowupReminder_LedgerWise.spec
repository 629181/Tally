# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=[],
        datas=[
            ('config/runtime_config.json', 'config'),
            ('Icons/OS FollowUp.png', 'Icons'),
            ('Icons/OS FollowUp.ico', 'Icons'),
            ('os_followup_custom_contacts.tdl', '.'),
        ],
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
    [],
    exclude_binaries=True,
    name='OS Follow-Up',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    icon='Icons/OS FollowUp.ico',
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='OS Follow-Up',
)
