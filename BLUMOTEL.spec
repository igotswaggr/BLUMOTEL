# PyInstaller spec for BLUMOTEL (windowed app, custom icon, bundled assets).
# Build with build_windows.bat  ->  dist\BLUMOTEL.exe
from PyInstaller.utils.hooks import collect_all

datas, binaries, hiddenimports = collect_all("yt_dlp")
datas += [("assets", "assets")]

a = Analysis(
    ["blumotel_app.py"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="BLUMOTEL",
    console=False,                      # windowed: no command prompt
    icon="assets/icon.ico",             # EXE icon, made from the white logo (not the Python icon)
    upx=False,
    disable_windowed_traceback=False,
)
