"""Generate an original, royalty-free app icon (window + pushpin motif).

Drawn entirely with Pillow primitives - no third-party artwork, safe to
redistribute under any license (dedicated to public domain / CC0).
"""
from pathlib import Path
from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent.parent / "assets"
OUT.mkdir(exist_ok=True)

# Work at 4x for smooth downsampling.
S = 4
SIZE = 256 * S


def rounded(draw, box, radius, fill):
    draw.rounded_rectangle(box, radius=radius, fill=fill)


def make_base(size: int) -> Image.Image:
    """Draw the icon at the requested pixel size."""
    k = size / 256
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    def sc(v):
        return int(v * k)

    # Rounded blue tile background with a subtle top-light gradient.
    radius = sc(56)
    for y in range(size):
        t = y / size
        r = int(0x3A + (0x1E - 0x3A) * t)
        g = int(0x7E + (0x4A - 0x7E) * t)
        b = int(0xE8 + (0xB4 - 0xE8) * t)
        d.line([(0, y), (size, y)], fill=(r, g, b, 255))
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, size - 1, size - 1],
                                           radius=radius, fill=255)
    bg = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    bg.paste(img, (0, 0), mask)
    img = bg
    d = ImageDraw.Draw(img)

    # Back window (lighter, offset up-left).
    back = [sc(52), sc(66), sc(168), sc(172)]
    rounded(d, back, sc(16), (255, 255, 255, 110))

    # Front window with white body and blue title bar.
    front = [sc(80), sc(92), sc(212), sc(210)]
    rounded(d, [front[0], front[1], front[2], front[3]], sc(16), (255, 255, 255, 255))
    d.rectangle([front[0], front[1], front[2], front[1] + sc(30)], fill=(0x2F, 0x6F, 0xE0, 255))
    # Title bar dots.
    for i, cx in enumerate((front[0] + sc(20), front[0] + sc(38), front[0] + sc(56))):
        d.ellipse([cx - sc(5), front[1] + sc(9), cx + sc(5), front[1] + sc(19)],
                  fill=(255, 255, 255, 230))
    # Content lines.
    for yy, w in ((sc(138), sc(96)), (sc(158), sc(72)), (sc(178), sc(84))):
        d.rounded_rectangle([front[0] + sc(18), yy, front[0] + sc(18) + w, yy + sc(8)],
                            radius=sc(4), fill=(0xCF, 0xDD, 0xF2, 255))

    # Pushpin: red pin head + needle pinning the window to the top.
    pin_cx, pin_cy = sc(150), sc(58)
    d.ellipse([pin_cx - sc(22), pin_cy - sc(22), pin_cx + sc(22), pin_cy + sc(22)],
              fill=(0xF0, 0x44, 0x44, 255), outline=(0xB8, 0x22, 0x22, 255), width=sc(4))
    d.ellipse([pin_cx - sc(7), pin_cy - sc(7), pin_cx + sc(7), pin_cy + sc(7)],
              fill=(255, 255, 255, 220))
    # Needle going down into the window.
    d.polygon([(pin_cx - sc(5), pin_cy + sc(16)),
               (pin_cx + sc(5), pin_cy + sc(16)),
               (pin_cx + sc(2), pin_cy + sc(70)),
               (pin_cx - sc(2), pin_cy + sc(70))],
              fill=(0x9A, 0xA6, 0xB8, 255))
    return img


# High-res PNG for documentation / reuse.
make_base(512).save(OUT / "icon.png")

# Multi-size ICO for Windows executable and tray.
sizes = [16, 24, 32, 48, 64, 128, 256]
make_base(256).save(OUT / "icon.ico",
                    format="ICO",
                    sizes=[(s, s) for s in sizes])
print("Generated:", OUT / "icon.png", OUT / "icon.ico")
