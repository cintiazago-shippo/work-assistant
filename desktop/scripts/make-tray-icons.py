"""Draws the menu bar (tray) icon: a checked circle, black on transparent.

macOS treats files named *Template.png as template images and recolors them for light and
dark menu bars. Run: python3 scripts/make-tray-icons.py (needs Pillow).
"""

from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent.parent / "resources" / "tray"
SCALE = 8  # draw large, then downscale for smooth edges


def icon(size: int) -> Image.Image:
    big = size * SCALE
    image = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    stroke = round(big * 0.1)
    inset = round(big * 0.08)
    draw.ellipse((inset, inset, big - inset, big - inset), outline=(0, 0, 0, 255), width=stroke)
    check = [(big * 0.3, big * 0.52), (big * 0.45, big * 0.66), (big * 0.71, big * 0.37)]
    draw.line(check, fill=(0, 0, 0, 255), width=stroke, joint="curve")
    return image.resize((size, size), Image.Resampling.LANCZOS)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    icon(16).save(OUT / "trayTemplate.png")
    icon(32).save(OUT / "trayTemplate@2x.png")
    print(f"wrote {OUT}")
