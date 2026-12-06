# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['MainWindow.py'],
    pathex=[],
    binaries=[],
    datas=[('app.ico', '.'), ('app.png', '.'), ('warm_light.json', '.'), ('ui_theme.py', '.'), ('paths.py', '.'), ('TaskLibrary', 'TaskLibrary'), ('DailyTasks', 'DailyTasks'), ('WishList', 'WishList'), ('DoneOnceTasks.csv', '.'), ('timer_config.json', '.'), ('last_clear.txt', '.'), ('done_minutes.txt', '.')],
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
    name='时间管理',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['app.ico'],
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='时间管理',
)
