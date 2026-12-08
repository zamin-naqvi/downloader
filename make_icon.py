"""Draws the app icon: rounded squircle tile, light-red gradient, white download arrow.
Outputs assets/icon.ico (all Windows sizes), ui/logo.png and docs/logo.png."""
import math
import os

from PIL import Image, ImageChops, ImageDraw, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
S = 1024


def squircle_mask(size, margin, n=5.0):
    """Superellipse |x|^n + |y|^n = 1, a smooth rounded-square icon shape."""
    big = size * 4
    m = Image.new("L", (big, big), 0)
    a = (big - 2 * margin * 4) / 2
    c = big / 2
    pts = []
    for i in range(720):
        t = 2 * math.pi * i / 720
        ct, st = math.cos(t), math.sin(t)
        pts.append((c + a * math.copysign(abs(ct) ** (2 / n), ct), c + a * math.copysign(abs(st) ** (2 / n), st)))
    ImageDraw.Draw(m).polygon(pts, fill=255)
    return m.resize((size, size), Image.LANCZOS)


def draw():
    margin = 100
    mask = squircle_mask(S, margin)
    # gradient: coral top -> deeper red bottom, slight diagonal
    grad = Image.new("RGB", (S, S))
    px = grad.load()
    top, bot = (255, 138, 128), (236, 60, 76)
    for y in range(S):
        for x in range(0, S, 4):
            t = min(1, max(0, (y * 0.85 + x * 0.15) / S))
            col = tuple(int(top[i] + (bot[i] - top[i]) * t) for i in range(3))
            for k in range(4):
                if x + k < S:
                    px[x + k, y] = col
    tile = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    tile.paste(grad, (0, 0), mask)
    # soft top highlight
    hl = Image.new("L", (S, S), 0)
    ImageDraw.Draw(hl).ellipse([-S * 0.25, -S * 0.75, S * 1.25, S * 0.42], fill=46)
    hl = ImageChops.multiply(hl.filter(ImageFilter.GaussianBlur(40)), mask)
    tile = Image.alpha_composite(tile, Image.merge("RGBA", [Image.new("L", (S, S), 255)] * 3 + [hl]))

    # glyph with its own soft shadow
    g = Image.new("L", (S, S), 0)
    d = ImageDraw.Draw(g)
    w, cx = 78, S // 2
    d.rounded_rectangle([cx - w // 2, 262, cx + w // 2, 610], radius=w // 2, fill=255)
    for p, q in (((cx - 170, 455), (cx, 625)), ((cx + 170, 455), (cx, 625))):
        d.line([p, q], fill=255, width=w)
        for pt in (p, q):
            d.ellipse([pt[0] - w // 2, pt[1] - w // 2, pt[0] + w // 2, pt[1] + w // 2], fill=255)
    d.rounded_rectangle([cx - 236, 712, cx + 236, 712 + w], radius=w // 2, fill=255)
    shadow = g.filter(ImageFilter.GaussianBlur(18)).point(lambda v: v * 0.28)
    sh = Image.new("RGBA", (S, S), (120, 10, 20, 0))
    sh.putalpha(ImageChops.multiply(ImageChops.offset(shadow, 0, 14), mask))
    tile = Image.alpha_composite(tile, sh)
    white = Image.new("RGBA", (S, S), (255, 255, 255, 0))
    white.putalpha(g)
    tile = Image.alpha_composite(tile, white)

    # drop shadow under the tile
    base = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ds = mask.filter(ImageFilter.GaussianBlur(22)).point(lambda v: v * 0.30)
    dsl = Image.new("RGBA", (S, S), (60, 0, 10, 0))
    dsl.putalpha(ImageChops.offset(ds, 0, 18))
    return Image.alpha_composite(Image.alpha_composite(base, dsl), tile)


if __name__ == "__main__":
    os.makedirs(os.path.join(HERE, "assets"), exist_ok=True)
    os.makedirs(os.path.join(HERE, "docs"), exist_ok=True)
    img = draw()
    img.save(os.path.join(HERE, "assets", "icon.ico"),
             sizes=[(16, 16), (20, 20), (24, 24), (32, 32), (40, 40), (48, 48), (64, 64), (128, 128), (256, 256)])
    img.resize((256, 256), Image.LANCZOS).save(os.path.join(HERE, "ui", "logo.png"))
    img.resize((512, 512), Image.LANCZOS).save(os.path.join(HERE, "docs", "logo.png"))
    print("ok")
