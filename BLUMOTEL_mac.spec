# PyInstaller spec for the macOS app bundle (windowed, custom icon). Build with build_mac.command -> dist/BLUMOTEL.app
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
    [],
    exclude_binaries=True,
    name="BLUMOTEL",
    console=False,                       # windowed: no Terminal window
    icon="assets/icon.icns",
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, upx=False, name="BLUMOTEL")
app = BUNDLE(
    coll,
    name="BLUMOTEL.app",
    icon="assets/icon.icns",
    bundle_identifier="com.blumotel.app",
    info_plist={
        "CFBundleName": "BLUMOTEL",
        "CFBundleDisplayName": "BLUMOTEL",
        "NSHighResolutionCapable": True,
        "LSApplicationCategoryType": "public.app-category.music",
    },
)
