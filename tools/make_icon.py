"""Regenerate the app icon from the white logo (assets/logo_white.png).

The logo itself is untouched: it is only centred on a transparent square so it fits icon slots.
Outputs: assets/icon.png (512x512, window/taskbar/Dock), assets/icon.ico (Windows EXE icon) and assets/icon.icns (macOS app icon).
Run:  py -3 tools\\make_icon.py
"""
from pathlib import Path
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent


def square(logo: Image.Image, size: int, margin: float = 0.06) -> Image.Image:
    logo = logo.crop(logo.getchannel("A").getbbox())
    inner = int(size * (1 - 2 * margin))
    scale = inner / max(logo.size)
    logo = logo.resize((max(1, round(logo.width * scale)), max(1, round(logo.height * scale))), Image.LANCZOS)
    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    canvas.alpha_composite(logo, ((size - logo.width) // 2, (size - logo.height) // 2))
    return canvas


if __name__ == "__main__":
    src = Image.open(ROOT / "assets" / "logo_white.png").convert("RGBA")
    big = square(src, 512)
    big.save(ROOT / "assets" / "icon.png")
    square(src, 1024).save(ROOT / "assets" / "icon.icns")
    big.save(ROOT / "assets" / "icon.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print("wrote assets/icon.png, assets/icon.ico and assets/icon.icns")
