#!/usr/bin/env python3
"""Draw the blades of the Open Blades theme: python3 draw_skin.py OUT_DIR
Every shape and color here is drawn by this file from the numbers in it; it reads no picture and no data file.
Writes OUT_DIR/{default,carbon,glass}/ with one PNG per piece (drawn at 3840x2160, cut to its box) and skin.json, the
format described in SKIN.md.

A blade is a tall strip that bows toward the middle of the screen, with a label tab on its outer side. All positions are
in pixels of a 1920x1080 screen, y down.
"""
import json, os, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
from PIL import Image

K = 2                                                    # pieces are drawn at twice the screen's size
W, H = 1920 * K, 1080 * K
Y, X = np.mgrid[0:H, 0:W].astype(np.float32)
X = (X + 0.5) / K
Y = (Y + 0.5) / K
ROW = Y[:, 0]

GREYS = (0.25, 0.75)                                     # the active blade is drawn with its color part in these two greys
APEX = 258.0                                             # the active blade's inner edge at mid-screen
RIGHT0 = 1701.0                                          # the first right-hand blade's inner edge at mid-screen


def ease(t):
    t = np.clip(t, 0, 1)
    return t * t * (3 - 2 * t)


def ramp(y, pts):
    """a smooth curve through (y, value) points"""
    ys, vs = [p[0] for p in pts], [p[1] for p in pts]
    out = np.full(np.shape(y), vs[0], np.float32)
    for (a, va), (b, vb) in zip(pts, pts[1:]):
        out = np.where(y >= a, va + (vb - va) * ease((y - a) / (b - a)), out)
    return out


def bow(y, depth):
    """0 at mid-screen, `depth` px at the top and bottom edge"""
    u = (y - 540) / 540
    return depth * (0.82 * u * u + 0.18 * u ** 4)


# --- the outline of one blade, as distances from its inner edge
RIM = [(0, 30), (1080, 30)]                               # the strip itself
def tab_width(y, top, low):
    """how far the tab stands out beyond the strip: full from just under `top`, back to nothing by `low`"""
    full = 25.0
    rise = ease((y - top) / 34)
    fall = 1 - ease((y - (low - 190)) / 190)
    return full * rise * fall


class Blade:
    """side: -1 = left stack (inner edge on the right), +1 = right stack (mirrored). at: inner edge x at mid-screen."""
    def __init__(self, side, at, top, low, depth=46.0, extra=0.0):
        self.side, self.at = side, at
        self.inner = at + side * bow(ROW, depth)          # per row
        self.wide = 30.0 + 7.0 * (np.abs(ROW - 540) / 540) ** 2
        self.tab = tab_width(ROW, top, low) + extra * ease((ROW - top) / 34) * (1 - ease((ROW - (low - 190)) / 190))
        self.d = (X - self.inner[:, None]) * side         # px from the inner edge, growing toward the screen's edge
        self.w = (self.wide + self.tab)[:, None]
        slope = np.gradient(self.w[:, 0]) * K
        self.k = np.sqrt(1 + slope * slope)[:, None].astype(np.float32)      # keeps lines even where the outline runs across
        self.cover = np.clip(self.d * K + 0.5, 0, 1) * np.clip((self.w - self.d) * K / self.k + 0.5, 0, 1)


def over(dst, rgb, a):
    """paint rgb (0..1, broadcastable) with coverage a over dst (premultiplied RGBA)"""
    a = np.asarray(a, np.float32)[..., None]
    dst[..., :3] = np.asarray(rgb, np.float32) * a + dst[..., :3] * (1 - a)
    dst[..., 3:4] = a + dst[..., 3:4] * (1 - a)
    return dst


def empty():
    return np.zeros((H, W, 4), np.float32)


def grey(v):
    return np.repeat(np.asarray(v, np.float32)[..., None], 3, axis=-1)


STYLES = {
    # strip: brightness across the strip (0 = inner edge, 1 = its outer side); tab: the label area; down: light from above
    "default": dict(strip=((0, .60), (.10, .93), (.30, .86), (.72, .80), (1, .66)), tab=((180, .60), (250, .76), (430, .78), (700, .66), (1080, .62)),
                    down=((0, 1.0), (430, 1.0), (1080, .74)), line=.17, gap=.40, wing=(.92, .86, .78), warm=(1.0, .988, .975),
                    face=((0, .70), (.12, 1.0), (.42, .97), (.75, .90), (1, .80)), tone=(1.0, .62)),
    "carbon": dict(strip=((0, .10), (.10, .34), (.26, .25), (.70, .20), (1, .13)), tab=((180, .24), (250, .56), (340, .54), (540, .36), (760, .17), (1080, .12)),
                   down=((0, .92), (430, 1.0), (1080, .80)), line=.045, gap=.60, wing=(.92, .92, .92), warm=(1, 1, 1),
                   face=((0, .16), (.12, .46), (.30, .36), (.70, .28), (1, .20)), tone=(.62, .30)),
    "glass": dict(strip=((0, .72), (.10, .99), (.32, .93), (.70, .88), (1, .74)), tab=((180, .74), (260, .88), (430, .88), (700, .78), (1080, .72)),
                  down=((0, 1.0), (430, 1.0), (1080, .86)), line=.34, gap=.30, wing=(.95, .93, .90), warm=(.985, .995, 1.0),
                  face=((0, .80), (.12, 1.0), (.42, 1.0), (.75, .96), (1, .88)), tone=(1.08, .80)),
}


def across(t, pts):
    return np.interp(t, [p[0] for p in pts], [p[1] for p in pts]).astype(np.float32)


def cast(b, layer, strength, reach=26.0, dx=0.0):
    """the blade's soft shadow on whatever lies beyond its outer side"""
    d = (b.d - b.w) / b.k + dx
    s = strength * np.exp(-np.clip(d, 0, None) / (reach / 2.6)) * (d > -1.5)
    return over(layer, (0, 0, 0), np.clip(s, 0, 1) * (1 - b.cover))


def draw_blade(b, st, strip=None):
    """an inactive blade: strip, label area, dark outline"""
    s = STYLES[st]
    lay = empty()
    cast(b, lay, s["gap"])
    t = np.clip(b.d / b.wide[:, None], 0, 1)
    light = ramp(ROW, s["down"])[:, None]
    body = across(t, strip or s["strip"]) * light
    u = np.clip((b.d - b.wide[:, None] * .52) / 9, 0, 1)            # the label area starts inside the strip
    tabbed = np.clip(b.tab / 25, 0, 1)[:, None]
    face = ramp(ROW, s["tab"])[:, None] * light * (1.04 - .10 * np.clip(b.d / np.maximum(b.w, 1), 0, 1))
    col = body + (face - body) * ease(u) * ease(tabbed * 1.6)
    # a thin lit line where the strip meets the label area
    ridge = np.exp(-((b.d - b.wide[:, None] * .50) / 1.6) ** 2) * ease(tabbed * 1.6)
    col = col + (s["strip"][1][1] * light - col) * ridge * .55
    rgb = grey(col) * np.array(s["warm"], np.float32)
    over(lay, rgb, b.cover)
    edge = np.clip(1.4 - np.minimum(b.d, (b.w - b.d) / b.k) / 1.5, 0, 1) * b.cover       # the dark outline, both sides
    over(lay, (s["line"],) * 3, edge * .85)
    shine = np.exp(-(((b.w - b.d) / b.k - 3.4) / 1.3) ** 2) * b.cover * ease(tabbed * 2)
    over(lay, (1, 1, 1), shine * (.16 if st == "carbon" else .42))
    return lay


def color_part(b):
    """The active blade's colored part: the label area, from below the blade's shoulder down to a slanted end.
    Returns (coverage, how far down it 0..1)."""
    top, low = 196.0, 792.0
    inset = b.d - b.wide[:, None] * .44                                   # from this line outward
    outer = (b.w - b.d) / b.k - 3.0
    end = low - 88 * ease(np.clip(b.d / np.maximum(b.w, 1), 0, 1))         # its lower end slants toward the screen's edge
    c = np.clip(inset / 7, 0, 1) * np.clip(outer * K + .5, 0, 1) * ease((Y - top) / 14) * ease((end - Y) / 70)
    return ease(c), np.clip((Y - top) / (low - top), 0, 1)


def draw_active(b, st, c):
    """the blade in front, its colored part in grey c (0..1): linear in c"""
    s = STYLES[st]
    lay = empty()
    cast(b, lay, min(.75, s["gap"] * 1.35), 34)
    t = np.clip(b.d / b.wide[:, None], 0, 1)
    light = ramp(ROW, s["down"])[:, None]
    face = across(t, s["face"]) * light
    u = np.clip((b.d - b.wide[:, None] * .52) / 9, 0, 1)
    low = ramp(ROW, ((180, .84), (300, .92), (760, .78), (1080, .70)))[:, None] * s["face"][2][1] * light
    face = face + (low - face) * ease(u) * ease(np.clip(b.tab / 25, 0, 1)[:, None] * 1.6)
    over(lay, grey(face) * np.array(s["warm"], np.float32), b.cover)
    cov, v = color_part(b)
    tone = s["tone"][0] + (s["tone"][1] - s["tone"][0]) * ease(np.abs(v - .42) / .75)      # lit in its upper middle
    q = np.clip((b.d - b.wide[:, None] * .44) / np.maximum(b.w - b.wide[:, None] * .44, 1), 0, 1)
    gloss = .30 * np.exp(-((q - .24) / .17) ** 2) * (1 - .55 * v) * (.45 if st == "carbon" else 1)
    col = c * tone * (1 - gloss) + gloss * (.8 if st != "carbon" else .55)
    over(lay, grey(np.clip(col, 0, 1.0)), cov * .97)
    edge = np.clip(1.5 - np.minimum(b.d, (b.w - b.d) / b.k) / 1.5, 0, 1) * b.cover
    over(lay, (s["line"],) * 3, edge * .9)
    shine = np.exp(-(((b.w - b.d) / b.k - 3.6) / 1.3) ** 2) * b.cover * ease(np.clip(b.tab / 25, 0, 1)[:, None] * 2)
    over(lay, (1, 1, 1), shine * (.28 if st == "carbon" else .60))
    # the shade it throws on the page beside it
    d = -b.d
    over(lay, (0, 0, 0), .34 * np.exp(-np.clip(d, 0, None) / 9) * (d > 0) * (1 - b.cover) * (d < 40))
    return lay


def draw_wing(b, st):
    """the panel behind the blades, out to the screen's edge; returns (picture, its flat part's coverage)"""
    s = STYLES[st]
    flat = np.clip((b.d - 0) * K + .5, 0, 1)
    v = ramp(ROW, ((0, s["wing"][0]), (560, s["wing"][1]), (1080, s["wing"][2])))[:, None]
    lay = empty()
    over(lay, grey(np.broadcast_to(v, X.shape)) * np.array(s["warm"], np.float32), flat)
    return lay, flat


def save(out, name, arr, meta):
    a = np.clip(arr, 0, 1)
    al = a[..., 3:4]
    rgb = np.where(al > 1e-4, a[..., :3] / np.maximum(al, 1e-4), 0)
    im = np.round(np.concatenate([np.clip(rgb, 0, 1), al], axis=2) * 255).astype(np.uint8)
    on = im[..., 3] > 0
    ys, xs = np.nonzero(on.any(1))[0], np.nonzero(on.any(0))[0]
    x0, x1, y0, y1 = xs[0] // 2 * 2, -(-(xs[-1] + 1) // 2) * 2, ys[0] // 2 * 2, -(-(ys[-1] + 1) // 2) * 2
    Image.fromarray(im[y0:y1, x0:x1], "RGBA").save(f"{out}/{name}.png", optimize=True)
    meta["pieces"][name] = {"x0": int(x0), "y0": int(y0), "w": int(x1 - x0), "h": int(y1 - y0)}


# The colored part's shading, as drawn for one blue: from its top to its bottom. Every system's color takes the same steps.
SHADE = {"pos": [0.0, 0.34, 0.66, 1.0], "rgb": [[34, 92, 186], [44, 124, 226], [70, 150, 240], [22, 66, 146]], "opacity": 0.9}
BLUE = [44, 124, 226]


def draw_style(root, st):
    left = {"grey_l1": Blade(-1, APEX - 128, 226, 716), "grey_l0": Blade(-1, APEX - 64, 206, 700)}
    act = Blade(-1, APEX, 178, 812, extra=5.0)
    right = {"grey_r0": Blade(1, RIGHT0, 214, 706), "grey_r1": Blade(1, RIGHT0 + 70, 232, 722), "grey_r2": Blade(1, RIGHT0 + 140, 250, 738)}
    out = f"{root}/{st}"
    os.makedirs(out, exist_ok=True)
    meta = {"version": 1, "style": st, "scale": K, "greys": list(GREYS), "pieces": {}, "drawn_by": "draw_skin.py"}
    for n, b in {**left, **right}.items():
        save(out, n, draw_blade(b, st), meta)
    for g, n in zip(GREYS, ("active_lo", "active_hi")):
        save(out, n, draw_active(act, st, g), meta)
    cov, v = color_part(act)
    save(out, "jewel_t", np.concatenate([grey(v) * cov[..., None], cov[..., None]], axis=2), meta)
    for side, b in (("l", Blade(-1, APEX - 30, 0, 1)), ("r", Blade(1, RIGHT0 + 16, 0, 1))):
        pic, flat = draw_wing(b, st)
        save(out, f"wing_{side}", pic, meta)
        save(out, f"fill_{side}", np.concatenate([grey(flat), flat[..., None]], axis=2), meta)
    meta["wing_fill"] = round(255 * STYLES[st]["wing"][0])
    # a soft shade down from the top edge over the left stack, and a system's color coming up from the bottom of both
    lay = empty()
    over(lay, (.05, .05, .05), np.clip(.34 * (1 - Y / 230), 0, 1) ** 1.25 * np.clip((act.inner[:, None] - 26 - X) / 10, 0, 1))
    save(out, "shadow_l", lay, meta)
    for side, x0, x1 in (("l", -2, 336), ("r", 1546, 1922)):
        f = np.clip((X - x0) / 1, 0, 1) * np.clip((x1 - X) / 1, 0, 1)
        a = f * .17 * ease((Y - 690) / 260) * (1 - .35 * ease((Y - 960) / 120))
        save(out, f"hl_{side}", np.concatenate([grey(a), a[..., None]], axis=2), meta)
    meta["jewel"], meta["palette_colour"], meta["reference_colour"], meta["jewel_dx"] = SHADE, BLUE, BLUE, 0.0
    # how a style changes a system's color, by hue: (hue, saturation, brightness) kept, softened or deepened
    meta["blades"] = []
    for ref in ([226, 70, 44], [226, 170, 44], [70, 190, 60], [44, 124, 226], [140, 70, 210]):
        c = np.array(ref, float)
        if st == "glass":
            c = c + (255 - c) * .20
        elif st == "carbon":
            c = c * .55
        c = [int(round(v)) for v in c]
        step = lambda rgb: {"pos": SHADE["pos"], "rgb": [[int(round(v * f)) for v in rgb] for f in (.82, 1.0, 1.06, .64)], "opacity": .9}
        meta["blades"].append({"jewel": step(c), "jewel_ref": step(ref), "hl": c, "hl_ref": ref})
    if st == "carbon":
        meta["palette_colour"] = [int(v * .5) for v in BLUE]
    cap = lambda x, y, k=1.0: {"x": x, "y": y, "scale": k, "point_size": 18.0}
    meta["captions"] = {"l1": cap(119.5, 256), "l0": cap(184.5, 238), "active": cap(248.0, 212, 1.1),
                        "r0": cap(1775.5, 246), "r1": cap(1845.5, 264), "r2": cap(1915.5, 282)}
    json.dump(meta, open(f"{out}/skin.json", "w"), indent=1)
    print(st, len(meta["pieces"]), "pieces")


def main():
    root = sys.argv[1]
    with ProcessPoolExecutor(3) as ex:
        list(ex.map(draw_style, [root] * len(STYLES), STYLES))


if __name__ == "__main__":
    main()
