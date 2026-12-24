#!/usr/bin/env python3
"""Draw the small pictures of the Open Blades theme: python3 draw_pictures.py OUT_DIR FONT.ttf
Everything is drawn from the numbers in this file: the hint icons, the rating stars, the profile picture and the logo of
the start-up screen (its words in FONT, an open font)."""
import os, sys
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

Q = 4


def canvas(w, h):
    im = Image.new("RGBA", (w * Q, h * Q), (0, 0, 0, 0))
    return im, ImageDraw.Draw(im)


def done(im, path):
    im.resize((im.width // Q, im.height // Q), Image.LANCZOS).save(path, optimize=True)


def hint(kind):
    """the small round Menu (three lines) and Options (two pages) buttons"""
    im, d = canvas(64, 64)
    n = 64 * Q
    d.ellipse((3 * Q, 3 * Q, n - 3 * Q, n - 3 * Q), fill=(24, 25, 28, 255), outline=(214, 215, 218, 255), width=3 * Q)
    ink = (240, 240, 242, 255)
    if kind == "start":
        for y in (22, 32, 42):
            d.rounded_rectangle((19 * Q, (y - 2) * Q, 45 * Q, (y + 2) * Q), 2 * Q, fill=ink)
    else:
        d.rounded_rectangle((19 * Q, 20 * Q, 38 * Q, 36 * Q), 2 * Q, outline=ink, width=3 * Q)
        d.rounded_rectangle((26 * Q, 28 * Q, 45 * Q, 44 * Q), 2 * Q, fill=(24, 25, 28, 255), outline=ink, width=3 * Q)
    return im


def star(filled):
    im, d = canvas(64, 64)
    c, pts = 32 * Q, []
    for i in range(10):
        r = (29 if i % 2 == 0 else 12.5) * Q
        a = np.pi * (i / 5 - 0.5)
        pts.append((c + r * np.cos(a), c + 2 * Q + r * np.sin(a)))
    if filled:
        d.polygon(pts, fill=(250, 196, 34, 255))
    d.line(pts + pts[:2], fill=(112, 82, 8, 255) if filled else (90, 90, 92, 190), width=3 * Q, joint="curve")
    return im


def blade(d, x, w, h, bow, fill, y0=0):
    """one curved blade: both sides bow to the right"""
    ys = np.linspace(0, 1, 60)
    edge = [(x + bow * (1 - (2 * t - 1) ** 2), y0 + h * t) for t in ys]
    d.polygon(edge + [(px + w, py) for px, py in reversed(edge)], fill=fill)


def emblem(size):
    """the theme's own mark: four blades, the front one colored"""
    im = Image.new("RGBA", (size * Q, size * Q), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    n = size * Q
    for i, col in enumerate(((120, 124, 130, 255), (160, 164, 170, 255), (206, 209, 213, 255), (52, 138, 226, 255))):
        blade(d, n * (0.06 + 0.19 * i), n * 0.155, n * 0.84, n * 0.115, col, n * 0.08)
    return im


def profile():
    im, d = canvas(128, 128)
    n = 128 * Q
    y = np.linspace(0, 1, n)[:, None, None]
    bg = np.array((70, 78, 92)) * (1 - y) + np.array((34, 38, 46)) * y
    im.paste(Image.fromarray(np.broadcast_to(bg, (n, n, 3)).astype(np.uint8), "RGB"), (0, 0))
    d.ellipse((42 * Q, 24 * Q, 86 * Q, 68 * Q), fill=(222, 225, 230, 255))
    d.rounded_rectangle((22 * Q, 78 * Q, 106 * Q, 160 * Q), 36 * Q, fill=(222, 225, 230, 255))
    return im


def startup(font):
    W, H = 840, 470
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    e = emblem(250).resize((250, 250), Image.LANCZOS)
    im.alpha_composite(e, ((W - 250) // 2 - 6, 24))
    f = ImageFont.truetype(font, 74)
    d = ImageDraw.Draw(im)
    a, b = "open ", "blades"
    x = (W - f.getlength(a + b)) / 2
    d.text((x, 380), a, font=f, fill=(150, 154, 160, 255), anchor="lm")
    d.text((x + f.getlength(a), 380), b, font=f, fill=(232, 234, 238, 255), anchor="lm")
    return im


def main():
    out, font = sys.argv[1:3]
    os.makedirs(out, exist_ok=True)
    done(hint("start"), f"{out}/start.png")
    done(hint("select"), f"{out}/select.png")
    done(star(True), f"{out}/star.png")
    done(star(False), f"{out}/star-empty.png")
    done(profile(), f"{out}/profile.png")
    startup(font).save(f"{out}/startup.png", optimize=True)


main()
