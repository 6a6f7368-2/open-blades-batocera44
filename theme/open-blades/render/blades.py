#!/usr/bin/env python3
"""Draws the pages of the Open Blades theme for the systems EmulationStation lists.
usage: blades.py THEME_DIR --mode stack --style default|carbon|glass [--if-changed]
Exit 0 = nothing changed, 3 = pages redrawn, 4 = only the play stats redrawn."""
import argparse, colorsys, hashlib, io, json, os, re, subprocess, sys, tempfile, time, urllib.request
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ap = argparse.ArgumentParser()
ap.add_argument("theme")
ap.add_argument("--mode", default="single", choices=["single", "stack"])
ap.add_argument("--only", default="")
ap.add_argument("--style", default="default", choices=["default", "carbon", "glass"],
                help="the 360's three built-in Blades themes: Default (silver), Carbon (charcoal) or Glass")
ap.add_argument("--if-changed", action="store_true",
                help="render only if the system list or this script changed; exit 3 if it rendered, 4 if it "
                     "redid only the content layers (play stats / RetroAchievements changed)")
ap.add_argument("--cards-only", action="store_true",
                help="stack mode: redo only the content layers (<theme>-c.png: tray, stat rows, gamer card) of the "
                     "--only systems (all if empty), with the RetroAchievements numbers fetched fresh (reused if under "
                     "30 s old, else the cached ones); used by ES's game-start script (pages-tray.sh)")
ap.add_argument("--all-if-ra-changed", action="store_true",
                help="with --cards-only: if the RetroAchievements numbers differ from those last drawn on every "
                     "system (_ra_drawn.json), redo every system's content layer, so each page's gamer card is current")
ap.add_argument("--last-played", action="append", default=[], metavar="SYSTEM=GAME",
                help="show GAME as SYSTEM's last played game (ES records the launched game only after it ends)")
ap.add_argument("--last-played-rom", action="append", default=[], metavar="SYSTEM=ROM",
                help="the same by ROM path (ES's game-start argument), which also gives the last-played box its "
                     "picture; ignored if SYSTEM doesn't list ROM (so auto-favorites only takes favourites)")
ap.add_argument("--sounds", action="store_true", help="only give every system its blade sound again")
ap.add_argument("--launch-help", action="store_true",
                help="render only the game-launch screen's controller shortcut diagram "
                     "(_inc/launch/controller-hotkeys.png, used by gamesplash.xml); needs no ES API")
args = ap.parse_args()

T = args.theme
OUTNAME = {"default": "pages", "carbon": "pages-carbon", "glass": "pages-glass"}[args.style]
OUT = f"{T}/_inc/{OUTNAME}"
STYLES = {
    "default": dict(body=(196, 194, 191), backdrop=((214, 211, 207), (198, 195, 191), (180, 177, 173)),
                    edge_trim=(0.94, 0.70), list_side=None),
    "carbon": dict(body=(48, 48, 48), backdrop=((26, 26, 26), (42, 42, 42), (37, 37, 37)),
                   edge_trim=(2.0, 0.55), list_side=46, real_backdrop=True),
}
STYLES["glass"] = dict(STYLES["default"])
ST = STYLES[args.style]
FONT = f"{T}/_inc/fonts/ui.ttf"
FONT_XML = os.path.basename(FONT)
S = 2

LABELS = {
    "atari2600": "atari 2600", "atari7800": "atari 7800", "windows": "windows",
    "xbox": "xbox", "xbox360": "xbox 360", "nes": "nes", "snes": "super nintendo",
    "n64": "nintendo 64", "n64dd": "64dd", "gc": "gamecube", "wii": "wii",
    "wiiu": "wii u", "switch": "switch", "switch2": "switch 2", "3ds": "3ds", "ports": "ports",
    "megadrive": "genesis", "dreamcast": "dreamcast", "psx": "playstation",
    "ps2": "playstation 2", "ps3": "playstation 3", "psp": "psp", "steam": "steam",
    "Remasters": "remasters", "auto-allgames": "all games",
    "auto-favorites": "favorites", "auto-lastplayed": "recent",
}
COLOURS = {
    "xbox": (16, 124, 16), "xbox360": (92, 176, 38), "windows": (0, 120, 215),
    "psx": (60, 110, 200), "ps2": (0, 60, 170), "ps3": (15, 35, 110), "psp": (55, 75, 125),
    "nes": (100, 100, 108), "snes": (110, 90, 175), "n64": (230, 170, 0),
    "n64dd": (175, 125, 0), "gc": (85, 50, 160), "wii": (60, 175, 225),
    "wiiu": (0, 125, 190), "switch": (230, 10, 20), "3ds": (0, 160, 170),
    "switch2": (230, 0, 18),
    "megadrive": (40, 40, 48), "dreamcast": (240, 100, 20),
    "atari2600": (150, 95, 50), "atari7800": (200, 35, 40),
    "steam": (35, 55, 75), "ports": (60, 130, 120), "moonlight": (120, 140, 180),
    "Remasters": (175, 40, 120), "auto-allgames": (105, 110, 120),
    "auto-favorites": (235, 185, 20),
}
SILVER = ST["body"]


TPL = None
TPL1 = None
TPL_GLOSS = None
TPL_HSV = None
TPL_DEPTH = None
TAB_SPAN = None


def prep_geometry():
    global TPL1
    a = real_load(full=False)["p"]["active_lo"][:, A:A + 160, 3]
    TPL1 = Image.fromarray(np.dstack([np.zeros(a.shape + (3,), np.uint8), np.round(a * 255).astype(np.uint8)]), "RGBA")


def prep():
    prep_geometry()
    real_load(full=True)


def tab_median():
    ss = sorted(v[1] for v in TPL_HSV.values())
    vs = sorted(v[2] for v in TPL_HSV.values())
    return ss[len(ss) // 2], vs[len(vs) // 2]


def recolour(rgb, gloss=False, lit=None):
    th, ts, tv = colorsys.rgb_to_hsv(*(c / 255 for c in rgb))
    ms, mv = tab_median()
    im = (TPL_GLOSS if gloss else TPL).copy()
    px = im.load()
    prof, inner = ST["tab_profile"], ST["tab_inner"]
    ys = np.arange(im.size[1]) / S
    sheen = np.interp(ys, [p[0] for p in prof], [p[1] / 255 for p in prof])
    fin = np.interp(ys, [p[0] for p in inner], [p[1] for p in inner])
    if lit is not None:
        lh, ls, lv = colorsys.rgb_to_hsv(*(c / 255 for c in lit[0]))
        t = np.clip((ys - lit[1]) / ACTIVE_LIT_FADE, 0, 1)
        lk = 1 - t * t * (3 - 2 * t)
    for (x, y), (h, s, v) in TPL_HSV.items():
        a = px[x, y][3]
        ns = min(1.0, s * ts / ms)
        if gloss and lit is not None and lk[y] > 0:
            c0 = colorsys.hsv_to_rgb(th, ns, min(1.0, v * tv / mv))
            c1 = colorsys.hsv_to_rgb(lh, min(1.0, s * ls / ms), min(1.0, v * lv / mv))
            k = float(lk[y])
            px[x, y] = tuple(round((c0[i] * (1 - k) + c1[i] * k) * 255) for i in range(3)) + (a,)
            continue
        if gloss:
            nv = min(1.0, v * tv / mv)
        else:
            x0, x1 = TAB_SPAN[y]
            u = (x1 - x) / max(1, x1 - x0)
            ty = float(sheen[y]) * (1 - (1 - float(fin[y])) * (1 - u))
            w = TPL_DEPTH[(x, y)] / (3 * S)
            nv = w * ty + (1 - w) * min(ty, v * ty / mv)
        r, g, b = colorsys.hsv_to_rgb(th, ns, nv)
        px[x, y] = (round(r * 255), round(g * 255), round(b * 255), a)
    return im


def tab_centres(im):
    W, H = im.size
    cols = {}
    for (x, y) in TPL_HSV:
        cols.setdefault(y, []).append(x)
    cen = {}
    for y in range(H):
        xs = cols.get(y)
        if xs:
            cen[y] = (min(xs) + max(xs)) / 2
    return cen


def colour_for(theme):
    c = COLOURS.get(theme, "sample")
    if isinstance(c, tuple):
        return c
    if isinstance(c, str) and c != "sample":
        return colour_for(c)
    return logo_colour(theme)


LOGO_COLOURS = {}


def logo_colour(theme):
    if theme in LOGO_COLOURS:
        return LOGO_COLOURS[theme]
    col = None
    im = logo_image(theme, 200)
    if im is not None:
        a = np.asarray(im.convert("RGBA"), np.float32)
        px = a[a[..., 3] > 200][:, :3] / 255
        if len(px):
            hi, lo = px.max(axis=1), px.min(axis=1)
            sat = (hi - lo) / np.maximum(hi, 1e-6)
            px = px[(sat > 0.35) & (hi > 0.25)]
            if len(px) > 0.04 * (a[..., 3] > 200).sum():
                hues = np.array([colorsys.rgb_to_hsv(*c)[0] for c in px[::max(1, len(px) // 4000)]])
                k = int(np.argmax(np.bincount((hues * 24).astype(int) % 24, minlength=24)))
                sel = px[::max(1, len(px) // 4000)][(hues * 24).astype(int) % 24 == k]
                h, s_, v = colorsys.rgb_to_hsv(*np.median(sel, axis=0))
                col = tuple(round(c * 255) for c in colorsys.hsv_to_rgb(h, min(0.9, max(0.45, s_)), min(0.82, max(0.42, v))))
    if col is None:
        n = int(hashlib.sha1(theme.encode()).hexdigest()[:8], 16)
        col = tuple(round(c * 255) for c in colorsys.hsv_to_rgb((n % 24) / 24, 0.55, 0.55))
    LOGO_COLOURS[theme] = col
    return col


def luminance(rgb):
    r, g, b = (c / 255 for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


FONT_CACHE = {}


def label_layer(text, cap_px):
    key = (text, cap_px)
    if key in FONT_CACHE:
        return FONT_CACHE[key]
    size = cap_px
    for _ in range(12):
        f = ImageFont.truetype(FONT, size)
        l, t, r, b = f.getbbox("H")
        if abs((b - t) - cap_px) <= 0:
            break
        size = max(6, round(size * cap_px / max(1, b - t)))
    asc, desc = f.getmetrics()
    w = int(f.getlength(text)) + 8
    img = Image.new("L", (w, asc + desc + 8), 0)
    ImageDraw.Draw(img).text((4, 4), text, font=f, fill=255)
    rot = img.rotate(-90, expand=True, resample=Image.BICUBIC)
    FONT_CACHE[key] = rot
    return rot


def draw_label(im, text, colour, mirrored=False, cap_px=26, start_y=252):
    cen = tab_centres(TPL)
    lab = label_layer(text, cap_px)
    w, h = lab.size
    W = im.size[0]
    ys = [y for y in range(start_y, start_y + h) if y in cen]
    xs = [cen[y] if not mirrored else (W - 1 - cen[y]) for y in ys]
    n = len(ys)
    my, mx = sum(ys) / n, sum(xs) / n
    slope = sum((y - my) * (x - mx) for y, x in zip(ys, xs)) / max(1e-9, sum((y - my) ** 2 for y in ys))
    x0 = mx + slope * (start_y - my)
    off = max(0.0, -slope * h)
    cw = w + int(abs(slope) * h) + 2
    sheared = lab.transform((cw, h), Image.AFFINE, (1, -slope, -off, 0, 1, 0), resample=Image.BICUBIC)
    ink = Image.new("RGBA", (cw, h), colour + (255,))
    im.paste(ink, (round(x0 - w / 2 - off), start_y), sheared)
    return im


ACTIVE_MIN_LUM = 0.20
ACTIVE_LIT_FADE = 150


def rel_luminance(rgb):
    def lin(c):
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


BLADE_CACHE = {}


def blade(theme, active=True, mirrored=False):
    key = (theme, active, mirrored)
    if key in BLADE_CACHE:
        return BLADE_CACHE[key].copy()
    if active:
        full = colour_for(theme)
        rgb = shade(tuple(SILVER[j] + (full[j] - SILVER[j]) * ST["tab_mix"] for j in range(3)), ST["tab_shade"])
        lit = None
        if args.style == "carbon":
            h, s_, v = colorsys.rgb_to_hsv(*(c / 255 for c in rgb))
            for k in range(101):
                vv = min(1.0, v + (1 - v) * k / 50)
                ss = s_ * (1 - max(0, k - 50) / 50 * 0.8)
                cand = tuple(round(c * 255) for c in colorsys.hsv_to_rgb(h, ss, vv))
                if rel_luminance(cand) >= ACTIVE_MIN_LUM:
                    break
            label_end = 252 + label_layer(LABELS.get(theme, theme.lower()), 26).size[1]
            lit = (cand, label_end)
            text_col = (20, 20, 20)
        else:
            text_col = (40, 36, 32) if luminance(rgb) > 0.30 else (240, 240, 240)
    else:
        rgb, text_col, lit = ST["tab_inactive"], ST["label"], None
    im = recolour(rgb, gloss=active, lit=lit)
    if mirrored:
        im = im.transpose(Image.FLIP_LEFT_RIGHT)
    im = draw_label(im, LABELS.get(theme, theme.lower()), text_col, mirrored, cap_px=26 * S, start_y=252 * S)
    im = im.convert("RGBa").resize((im.width // S, im.height // S), Image.LANCZOS).convert("RGBA")
    BLADE_CACHE[key] = im
    return im.copy()


STEP = 64
LEFT, RIGHT = 2, 3
A = 128
R_IN = 1672
PANEL_TOP, PANEL_BOT, BAND_R = 128, 897, 53
HINT_Y = 974
CARD_HEAD, CARD_PIC, CARD_PAD = 58, 114, 22
CARD_REST = (((40, 40, 40), 0.28), ((250, 248, 242), 0.0))
CARD_HEAD_FADE = ((0.0, 1.0), (0.26, 1.0), (0.34, 0.68), (0.51, 0.37), (0.71, 0.10), (0.80, 0.0))
DESC_BOX = (292, 150, 932, 150 + CARD_HEAD + 14 + CARD_PIC + CARD_PAD)
LOGO_BOX = (1000, 150, 1640, 358)
LOGO_LAYER = (960, 120, 1680, 392)
SYS_DESC_BOX = (1000, 404, 1640, 760)
CONTENT_BOX = (220, 66, 1712, 1006)


RIPPLE_SYS = ((230, 0, 1672, 984), (1000, 450))
RIPPLE_LIST = ((241, 196, 1713, 851), (1027, 493))


def ripple(box, centre, light=0.105, dark=0.12, edge=60, holes=()):
    x0, y0, x1, y1 = box
    ys, xs = np.mgrid[y0:y1, x0:x1].astype(np.float32)
    dx, dy = xs - centre[0], (ys - centre[1]) * 2.2
    r, th = np.hypot(dx, dy), np.arctan2(dy, dx)
    r = r * (1 + 0.04 * np.sin(2 * th + 0.6) + 0.03 * np.sin(3 * th + 1.7))
    L = np.cos(2 * np.pi * (np.maximum(r, 250) - 490) / 480)
    env = np.clip((1150 - r) / 350, 0, 1)
    env *= np.clip((xs - x0) / edge, 0, 1) * np.clip((x1 - 1 - xs) / edge, 0, 1)
    env *= np.clip((ys - y0) / 40, 0, 1) * np.clip((y1 - 1 - ys) / 40, 0, 1)
    for hx0, hy0, hx1, hy1 in holes:
        inside = np.minimum(np.minimum(xs - hx0, hx1 - xs), np.minimum(ys - hy0, hy1 - ys))
        env *= np.clip(-inside / 16, 0, 1)
    a = np.abs(L) * env * np.where(L > 0, light, dark) * 255
    v = np.where(L > 0, 255, 0)
    return Image.fromarray(np.dstack([v, v, v, a]).astype(np.uint8), "RGBA")


LOOP_K, LOOP_MS, LOOP_STEPS, LOOP_PEAK, LOOP_IN = 2.6, 16000, 16, 1.0, 600


def loop_box(panel, centre, cover=1.2):
    x0, y0, x1, y1 = panel
    cx, cy = centre
    return (round(cx - (cx - x0) / cover), round(cy - (cy - y0) / cover),
            round(cx + (x1 - cx) / cover), round(cy + (y1 - cy) / cover))


def ripple_loop(box, centre, light=0.13, dark=0.145):
    x0, y0, x1, y1 = box
    ys, xs = np.mgrid[y0:y1, x0:x1].astype(np.float32) + 0.5
    dx, dy = xs - centre[0], (ys - centre[1]) * 2.2
    r, th = np.hypot(dx, dy), np.arctan2(dy, dx)
    r = r * (1 + 0.04 * np.sin(2 * th + 0.6) + 0.03 * np.sin(3 * th + 1.7))
    L = np.cos(2 * np.pi * np.log(np.maximum(r, 1) / 490) / np.log(LOOP_K))
    x = np.clip((r - 60) / 160, 0, 1)
    env = x * x * (3 - 2 * x)
    env *= np.clip((xs - x0) / 50, 0, 1) * np.clip((x1 - xs) / 50, 0, 1)
    env *= np.clip((ys - y0) / 40, 0, 1) * np.clip((y1 - ys) / 40, 0, 1)
    a = np.abs(L) * env * np.where(L > 0, light, dark) * 255
    v = np.where(L > 0, 255, 0)
    return Image.fromarray(np.dstack([v, v, v, a]).astype(np.uint8), "RGBA")


def ripple_geo(box, centre, path):
    X = lambda px: "%.5f" % (px / 1920)
    Y = lambda px: "%.5f" % (px / 1080)
    x0, y0, x1, y1 = box
    ox, oy = (centre[0] - x0) / (x1 - x0), (centre[1] - y0) / (y1 - y0)
    return (f'<origin>{ox:.5f} {oy:.5f}</origin><scaleOrigin>0 0</scaleOrigin>'
            f'<pos>{X(centre[0])} {Y(centre[1])}</pos><size>{X(x1 - x0)} {Y(y1 - y0)}</size><path>{path}</path>')


def spread_element(name, box, centre, path, z, cond, spread_from, settle_at):
    lead = ('<animation property="opacity" from="0" to="0" duration="1"/>'
            f'<animation property="scale" from="{spread_from}" to="{spread_from}" duration="1"/>'
            '<animation property="opacity" from="0" to="1" begin="120" duration="220" mode="EaseOut"/>'
            f'<animation property="scale" from="{spread_from}" to="1" begin="120" duration="1000" mode="EaseOutCubic"/>') \
        if spread_from == 0.7 else \
           ('<animation property="opacity" from="0" to="1" duration="140" mode="EaseOut"/>'
            f'<animation property="scale" from="{spread_from}" to="1" duration="1000" mode="EaseOutCubic"/>')
    return (f'<image name="{name}" extra="true" {cond[0]}>{ripple_geo(box, centre, path)}<zIndex>{z}</zIndex>'
            f'<visible>false</visible><visible {cond[1]}>true</visible>'
            f'<storyboard {cond[1]}>{lead}<animation property="opacity" from="1" to="0.55" begin="{settle_at}" '
            f'duration="900" mode="EaseInOut"/></storyboard></image>')


def loop_elements(prefix, box, centre, path, z, cond, peak=LOOP_PEAK):
    step, n = LOOP_MS // LOOP_STEPS, LOOP_STEPS
    sc = [(LOOP_K ** 2) ** (i / n) for i in range(n + 1)]
    out = []
    for k, ab in enumerate("AB"):
        a = []
        off = 0 if ab == "A" else n // 2
        a.append(f'<animation property="scale" from="{sc[off]:.4f}" to="{sc[off]:.4f}" duration="{LOOP_IN}"/>')
        if ab == "A":
            a.append(f'<animation property="opacity" from="0" to="0" duration="{LOOP_IN}"/>')
        else:
            a.append('<animation property="opacity" from="0" to="0" duration="250"/>')
            a.append(f'<animation property="opacity" from="0" to="{peak}" begin="250" duration="{LOOP_IN - 250}" mode="EaseOut"/>')
        for j in range(n):
            i = (j + off) % n
            a.append(f'<animation property="scale" from="{sc[i]:.4f}" to="{sc[i + 1]:.4f}" begin="{LOOP_IN + j * step}" duration="{step}"/>')
        half_ms = LOOP_MS // 2
        o1, o2 = (0, peak) if ab == "A" else (peak, 0)
        a.append(f'<animation property="opacity" from="{o1}" to="{o2}" begin="{LOOP_IN}" duration="{half_ms}"/>')
        a.append(f'<animation property="opacity" from="{o2}" to="{o1}" begin="{LOOP_IN + half_ms}" duration="{half_ms}"/>')
        out.append(f'<image name="{prefix}{ab}" extra="true" {cond[0]}>{ripple_geo(box, centre, path)}'
                   f'<zIndex>{z + k * 0.01:.2f}</zIndex><visible>false</visible><visible {cond[1]}>true</visible>'
                   f'<storyboard repeatAt="{LOOP_IN}" {cond[1]}>{"".join(a)}</storyboard></image>')
    return out


LOOP_SYS_BOX = loop_box(RIPPLE_SYS[0], RIPPLE_SYS[1])
LOOP_LIST_BOX = loop_box(RIPPLE_LIST[0], RIPPLE_LIST[1])


BG_SCENE = os.path.abspath(__file__)
BG_STYLES = ("default", "carbon", "glass")
BG_SHARED = f"{T}/_inc/pages/bg"
BG_DIR = f"{OUT}/bg"
BG_AMP = 55.0
BG_FADE, BG_LEAD = (250, 500), 800
BG_TOL = 3 / 255
SW_PHASES, SW_RINGS = 15, 2
SW_STEP = 16500 // (SW_RINGS * SW_PHASES)
SW_SYNC = 50
SW_TEX, OV_TEX = (960, 540), (1481, 1080)
SW_C, SW_DIR = (926.0, 300.0), 135
LIST_SW_AT = 23
LIST_SW_FADE = (475, 500)
SWAP_MS = 500
LIST_SW_DZ = -2.9


OV_SOFT = (0.5, 0.75)


def ov_soft(w):
    k, c = OV_SOFT
    return np.where(w <= k, w, k + (c - k) * (1 - np.exp(-(np.maximum(w, k) - k) / (c - k))))


def bg_scene():
    sw, sh = SW_TEX
    x, y = np.meshgrid((np.arange(sw) + 0.5) * 1920 / sw, (np.arange(sh) + 0.5) * 1080 / sh)
    u, v = x - 1010, y - 500
    a = np.radians(-38)
    p, q = u * np.cos(a) + v * np.sin(a), -u * np.sin(a) + v * np.cos(a)
    p, q = p / 1.75, q * (1 + 0.16 * np.sin(p / 420 + 0.5))
    r, th = np.hypot(p, q), np.arctan2(q, p)
    fold = 1.9 * np.log1p(r / 150) + th / (2 * np.pi) + 0.17 * np.sin(2 * th + r / 260) + 0.08 * np.sin(3 * th - r / 190)
    reach = np.exp(-(q / 640) ** 2) * (0.35 + 0.65 * (1 - np.exp(-(r / 190) ** 2)))
    phases = []
    for k in range(SW_PHASES):
        t = 2 * np.pi * (fold - k / SW_PHASES)
        w = (0.5 + 0.5 * np.cos(t + 0.55 * np.sin(t))) ** 1.5
        phases.append((0.02 + 0.40 * w * reach).astype(np.float32))
    tw, th_ = OV_TEX
    ou, ov = np.meshgrid((np.arange(tw) + 0.5) / tw * 2 - 1, (np.arange(th_) + 0.5) / th_ * 2 - 1)
    oval = ov_soft(0.86 * np.clip(1 - np.hypot(ou, ov), 0, 1) ** 1.25)
    keys = [(0, (-330.0, -260.0, 1560.0, 1240.0)), (5600, (150.0, -60.0, 1720.0, 1180.0)),
            (10800, (330.0, -330.0, 1500.0, 1260.0)), (16500, (-330.0, -260.0, 1560.0, 1240.0))]
    q4 = [f.reshape(sh // 2, 2, sw // 2, 2).mean(axis=(1, 3)) for f in phases]
    qh, qw = q4[0].shape
    ovl = Image.fromarray(np.round(oval * 255).astype(np.uint8), "L")
    kt, kb = [k[0] for k in keys], np.array([k[1] for k in keys], float) * qw / 1920

    def at(t):
        j, w = divmod(t % (SW_PHASES * SW_STEP), SW_STEP)
        f = q4[j] * (1 - w / SW_STEP) + q4[(j + 1) % SW_PHASES] * (w / SW_STEP)
        x0, y0, w0, h0 = (np.interp(t, kt, kb[:, i]) for i in range(4))
        o = np.asarray(ovl.transform((qw, qh), Image.AFFINE, (ovl.width / w0, 0, -x0 * ovl.width / w0, 0, ovl.height / h0,
                                                             -y0 * ovl.height / h0), resample=Image.BILINEAR), np.float32) / 255
        return f + o - f * o
    acc = np.mean([at(t) for t in range(0, 16500, 150)], axis=0)
    s4 = 1920 / qw
    mid = at(0)[round(350 / s4):round(705 / s4), round(300 / s4):round(1600 / s4)]
    return dict(keys=keys, oval=oval.astype(np.float32), phases=phases, wref=float(mid.mean()), mean=acc.astype(np.float32))


BG = None
BG_COL = {}
BG_LIST = {}
ROW_LINES = {}
ROW_STUBS = {}
LIST_INK = {}
INK_MISS = 24
BG_MEAN = None
FT_BOX = (128, 320)
FT_SAVED = False


def bg_mean():
    global BG_MEAN
    if BG_MEAN is None:
        BG_MEAN = np.asarray(Image.fromarray(BG["mean"], "F").resize((1920, 1080), Image.BILINEAR), np.float32)
    return BG_MEAN


def save_bg_flat_tab(weight):
    global FT_SAVED
    if FT_SAVED:
        return
    x0, x1 = FT_BOX
    grey = np.round(np.clip(bg_mean(), 0, 1) * 255).astype(np.uint8)
    im = np.dstack([grey, grey, grey, ((weight > 0) * 255).astype(np.uint8)])[:, x0:x1]
    os.makedirs(BG_DIR, exist_ok=True)
    save_atomic(Image.fromarray(im, "RGBA"), f"{BG_DIR}/flat-tab.png")
    FT_SAVED = True


def bg_page(pan, page_mask):
    a = np.asarray(pan, np.float32) / 255
    pm = np.median(a[350:705, 300:1600, :3].reshape(-1, 3), axis=0)
    g1 = pm / max(float(pm.max()), 1e-3)
    lum = float(g1 @ np.array([0.2126, 0.7152, 0.0722])) * 255
    alpha = float(np.clip(1 - BG_AMP / max(lum, 1.0), 0.65, 0.88))
    gref = g1 * BG["wref"]
    need = (a[..., :3][page_mask] - gref) / np.maximum(1 - gref, 1e-3)
    if need.size:
        alpha = float(min(max(alpha, np.percentile(need.max(axis=1), 99.9)), 0.97))
    return bg_fill(pan, page_mask, alpha, gref), g1, gref, alpha


def bg_fill(img, mask, alpha, gref):
    a = np.asarray(img, np.float32) / 255
    col = np.clip((a[..., :3] - (1 - alpha) * gref) / alpha, 0, 1)
    m = mask[..., None]
    out = np.dstack([np.where(m, col, a[..., :3]), a[..., 3] * np.where(mask, alpha, 1.0)])
    return Image.fromarray(np.round(out * 255).astype(np.uint8), "RGBA")


def bg_fill_dark(img, mask, alpha, gref):
    a = np.asarray(img, np.float32) / 255
    need = (1 - (a[..., :3] + 1 / 255) / np.maximum(gref, 1e-3)).max(axis=-1)
    ap = np.where(mask, np.clip(need, alpha, 1), 1.0)
    col = np.clip((a[..., :3] - (1 - ap[..., None]) * gref) / ap[..., None], 0, 1)
    out = np.dstack([np.where(mask[..., None], col, a[..., :3]), a[..., 3] * ap])
    return Image.fromarray(np.round(out * 255).astype(np.uint8), "RGBA")


def bg_glass(img, body, top, weight, alpha, gref):
    a = np.asarray(img, np.float32) / 255
    P = np.clip(body[..., :3] / np.maximum(body[..., 3:4], 1e-6), 0, 1)
    bright = ((P - gref) / np.maximum(1 - gref, 1e-3)).max(axis=-1)
    dark = (1 - (P + BG_TOL) / np.maximum(gref, 1e-3)).max(axis=-1).clip(0, 1)
    inner = weight >= 0.5
    env = Image.fromarray(np.ceil(np.where(inner, dark, 0) * 255).astype(np.uint8), "L")
    env = np.asarray(env.filter(ImageFilter.MaxFilter(19)).filter(ImageFilter.GaussianBlur(3)), np.float32) / 255
    need = np.maximum(bright, np.where(inner, env, np.maximum(env, dark)))
    af = (1 - (1 - np.clip(need, alpha, 1)) * weight)[..., None]
    col = np.clip((P - (1 - af) * gref) / af, 0, 1)
    glass = real_over(np.concatenate([col * af, af], axis=2).astype(np.float32), top)
    st = np.concatenate([np.clip(glass[..., :3] / np.maximum(glass[..., 3:4], 1e-6), 0, 1), glass[..., 3:4]], axis=2)
    out = np.where((weight > 0)[..., None], st, a)
    return Image.fromarray(np.round(out * 255).astype(np.uint8), "RGBA")


def bg_layer(rgb, th, art, glass=None):
    pan = panel(rgb)
    first, _last = blade_edges()
    xs = np.arange(1920)[None, :]
    page = (xs >= (A + np.asarray(first) + 1)[:, None]) & (np.asarray(pan)[..., 3] > 0)
    if BG is not None:
        pan, g1, gref, alpha = bg_page(pan, page)
        BG_COL[th] = (g1, gref, alpha)
    pan.alpha_composite(art)
    if BG is not None and glass is not None:
        pan = bg_glass(pan, *glass, alpha, bg_mean()[..., None] * g1)
        save_bg_flat_tab(glass[2])
    return pan


def save_bg_shared():
    if BG is None:
        return
    os.makedirs(BG_SHARED, exist_ok=True)
    save_atomic(Image.new("RGB", (16, 16), (255, 255, 255)), f"{BG_SHARED}/white.png")
    for k, ph in enumerate(BG["phases"]):
        save_atomic(Image.fromarray(np.round(ph * 255).astype(np.uint8), "L").convert("RGB"), f"{BG_SHARED}/swirl-{k:02d}.png")
    ov = np.dstack([np.full(BG["oval"].shape + (3,), 255, np.uint8), np.round(BG["oval"] * 255).astype(np.uint8)])
    save_atomic(Image.fromarray(ov, "RGBA"), f"{BG_SHARED}/oval.png")
    old = f"{T}/_inc/pages/oval"
    if os.path.isdir(old) and all(n.endswith(".png") for n in os.listdir(old)):
        for n in os.listdir(old):
            os.remove(f"{old}/{n}")
        os.rmdir(old)


def save_bg_colours(th):
    if BG is None or th not in BG_COL:
        return
    g1, gref, _alpha = BG_COL[th]
    hx = lambda c: "".join("%02X" % round(v * 255) for v in c)
    els = [f'<image name="bladesBgFlat"><color>{hx(gref)}</color></image>',
           f'<image name="bladesBgFlatTab"><color>{hx(g1)}</color></image>']
    els += [f'<image name="bladesSwirl{k:02d}"><color>{hx(g1)}</color></image>' for k in range(SW_PHASES)]
    els += [f'<image name="bladesBgOval"><color>{hx(g1)}</color></image>']
    os.makedirs(BG_DIR, exist_ok=True)
    with open(f"{BG_DIR}/.{th}.xml.tmp", "w") as f:
        f.write("<!-- Swirl background tints for this system; made by blades.py, do not edit -->\n"
                "<theme>\n   <formatVersion>7</formatVersion>\n   <view name=\"system\">\n      "
                + "\n      ".join(els) + "\n   </view>\n</theme>\n")
    os.replace(f"{BG_DIR}/.{th}.xml.tmp", f"{BG_DIR}/{th}.xml")


def bg_elements(tints=None):
    if BG is None:
        return []
    X = lambda px: "%.6f" % (px / 1920)
    Y = lambda px: "%.6f" % (px / 1080)
    lst = tints is not None
    cond = 'ifSubset="ripple:swirl"' if lst else 'ifSubset="ripple:swirl"'
    D = "${themePath}/_inc/pages/bg"
    (f0, f1) = BG_FADE
    L, E = BG_LEAD, BG_LEAD + 16500
    G = ''
    z = lambda v: ("%.3f" % (v + (LIST_SW_DZ if lst else 0))).rstrip("0").rstrip(".")
    hx = lambda c: "".join("%02X" % round(v * 255) for v in c)
    g1, gref = tints if lst else (None, None)
    tint = (lambda c: f"<color>{hx(c)}</color>") if lst else (lambda c: "")
    op = lambda a, b, begin, dur, mode="": (f'<animation property="opacity" from="{a}" to="{b}" begin="{begin}" '
                                            f'duration="{dur}"{mode}/>')
    fade = op(0, 1, f0, f1, ' mode="EaseInOut"')
    show = ""
    hide = ""
    dirs = (("default", "pages"), ("carbon", "pages-carbon"), ("glass", "pages-glass"))
    out = [f'<image name="bladesBgFlat" extra="true" {cond}><origin>0 0</origin><pos>0 0</pos><size>1 1</size>'
           f'<path>{D}/white.png</path>{tint(gref)}{hide}<zIndex>{z(4)}</zIndex>{show}</image>']
    tabs = ((f'ifSubset="ripple:swirl,bladestheme:{st}"', d) for st, d in dirs) if not lst else \
        ((cond, OUTNAME),) if REAL is not None else ()
    out += [f'<image name="bladesBgFlatTab" extra="true" {c}><origin>0 0</origin>'
            f'<pos>{X(FT_BOX[0])} 0</pos><size>{X(FT_BOX[1] - FT_BOX[0])} 1</size>'
            f'<path>${{themePath}}/_inc/{d}/bg/flat-tab.png</path>{tint(g1)}{hide}<zIndex>{z(4.005)}</zIndex>{show}</image>'
            for c, d in tabs]
    sync = (f'<animation property="rotation" from="0" to="0" begin="{L}" duration="{E - L + SW_SYNC}"/>')
    ring = SW_PHASES * SW_STEP
    out.append(f'<image name="bladesSwirl00" extra="true" {cond}><origin>0 0</origin><pos>0 0</pos>'
               f'<size>1 1</size><linearSmooth>true</linearSmooth><path>{D}/swirl-00.png</path>{tint(g1)}{hide}'
               f'<zIndex>{z(4.01)}</zIndex><storyboard{G}>{op(0, 0, 0, 1)}{fade}</storyboard></image>')
    P = SW_PHASES
    for k in range(1, P):
        a, t = [op(0, 0, 0, 1)], L
        for r in range(SW_RINGS):
            r0 = L + r * ring
            t_in = r0 + (k - 1) * SW_STEP
            nxt = r0 + ring + (k - 1) * SW_STEP if r + 1 < SW_RINGS else E
            if t_in > t:
                a.append(op(0, 0, t, t_in - t))
            a.append(op(0, 1, t_in, SW_STEP))
            if k == P - 1:
                a.append(op(1, 0, t_in + SW_STEP, SW_STEP))
                t_off = r0 + ring
            else:
                t_off = min(r0 + (k + 2) * SW_STEP, r0 + (P - 1) * SW_STEP)
                a.append(op(1, 1, t_in + SW_STEP, t_off - t_in - SW_STEP))
            a.append(op(0, 0, t_off, max(1, nxt - t_off)))
            t = max(t_off + 1, nxt)
        out.append(f'<image name="bladesSwirl{k:02d}" extra="true" {cond}><origin>0 0</origin><pos>0 0</pos>'
                   f'<size>1 1</size><linearSmooth>true</linearSmooth><path>{D}/swirl-{k:02d}.png</path>{tint(g1)}{hide}'
                   f'<zIndex>{4.01 + k * 0.01 + (LIST_SW_DZ if lst else 0):.2f}</zIndex><storyboard repeatAt="{L}"{G}>{"".join(a)}{sync}</storyboard></image>')
    keys = BG["keys"]
    x0, y0, w0, h0 = keys[0][1]
    a = [op(0, 0, 0, 1), fade]
    for (ta, ba), (tb, bb) in zip(keys, keys[1:]):
        for k, prop in enumerate(("x", "y", "w", "h")):
            S = X if prop in ("x", "w") else Y
            a.append(f'<animation property="{prop}" from="{S(ba[k])}" to="{S(bb[k])}" begin="{L + ta}" '
                     f'duration="{tb - ta}"/>')
    out.append(f'<image name="bladesBgOval" extra="true" {cond}><origin>0 0</origin><pos>{X(x0)} {Y(y0)}</pos>'
               f'<size>{X(w0)} {Y(h0)}</size><linearSmooth>true</linearSmooth><path>{D}/oval.png</path>{tint(g1)}{hide}'
               f'<zIndex>{z(4.2)}</zIndex><storyboard repeatAt="{L}"{G}>{"".join(a)}{sync}</storyboard></image>')
    if lst:
        cover = lambda name, path, pos, org, size, c, zz, sb: (
            f'<image name="{name}" extra="true" {cond}><origin>{org} 0</origin><pos>{pos} 0</pos><size>{size} 1</size>'
            f'<path>{path}</path>{tint(c) if c is not None else ""}<zIndex>{zz}</zIndex><storyboard>{sb}</storyboard></image>')
        if REAL is not None:
            out.append(cover("bladesBgFlatTabCover", f"${{themePath}}/_inc/{OUTNAME}/bg/flat-tab.png", X(FT_BOX[0]), 0,
                             X(FT_BOX[1] - FT_BOX[0]), g1, z(4.255),
                             op(1, 1, 0, 1) + op(1, 0, LIST_SW_FADE[0], LIST_SW_FADE[1], ' mode="EaseInOut"')))
        pos, w0, w1 = page_open_geometry()
        off = op(1, 1, 0, 1) + op(0, 0, frame_ms(LIST_SW_AT), SWAP_MS)
        silver = f"${{themePath}}/_inc/{OUTNAME}/_silver.png"
        for name, org, k in (("bladesBgCurtainL", 1, -PAGE_PIV), ("bladesBgCurtainR", 0, 1 - PAGE_PIV)):
            x0, x1 = pos + k * w0, pos + k * w1
            mv = f'<animation property="x" from="{x0:.6f}" to="{x1:.6f}" duration="{OPEN_MS}" mode="EaseInOut"/>'
            out.append(cover(name, silver, f"{x1:.6f}", org, 1, None, z(4.26), mv + off))
    return out


def page_open_geometry():
    pw = PAGE_X1 - PAGE_X0
    return (float("%.5f" % ((PAGE_X0 + PAGE_PIV * pw) / 1920)), float(f"{page_open_zoom() * pw / 1920:.5f}"), float(f"{pw / 1920:.5f}"))


def page_open_zoom():
    global PAGE_ZOOM
    if PAGE_ZOOM is None:
        piv = PAGE_X0 + PAGE_PIV * (PAGE_X1 - PAGE_X0)
        PAGE_ZOOM = round(float(((np.asarray(right_edge(), np.float32) + 2 - piv) / (page_right_edge() - piv)).max()), 4)
    return PAGE_ZOOM


def render_ripple():
    out = f"{T}/_inc/ripple"
    os.makedirs(out, exist_ok=True)
    ripple(*RIPPLE_SYS).save(f"{out}/spread.png", optimize=True)
    mx0, my0, mx1, my1 = MEDIA_IN
    ripple(*RIPPLE_LIST, light=0.08, dark=0.09, holes=[(mx0 - 14, my0 - 14, mx1 + 14, my1 + 14)]
           ).save(f"{out}/spread-list.png", optimize=True)
    ripple_loop(LOOP_SYS_BOX, RIPPLE_SYS[1]).save(f"{out}/loop.png", optimize=True)
    ripple_loop(LOOP_LIST_BOX, RIPPLE_LIST[1], light=0.10, dark=0.11).save(f"{out}/loop-list.png", optimize=True)
    els = [spread_element("bladesRipple", *RIPPLE_SYS, "./spread.png", 5.5, ('ifSubset="ripple:change"',) * 2, 0.7, 1150)]
    els += loop_elements("bladesRippleLoop", LOOP_SYS_BOX, RIPPLE_SYS[1], "./loop.png", 5.45,
                         ('ifSubset="ripple:continuous"',) * 2)
    bg = bg_elements()
    incs, els = [e for e in bg if e.startswith("<include")], els + [e for e in bg if not e.startswith("<include")]
    with open(f"{out}/system.xml", "w") as f:
        f.write("<!-- The page ripple on the system view (Page ripple option); made by blades.py, do not edit -->\n"
                "<theme>\n   <formatVersion>7</formatVersion>\n" + "".join(f"   {i}\n" for i in incs)
                + "   <view name=\"system\">\n      " + "\n      ".join(els) + "\n   </view>\n</theme>\n")


def shade(rgb, f):
    return tuple(max(0, min(255, round(c * f))) for c in rgb)


def smooth_edge(v, win=41):
    v = np.asarray(v, np.float32)
    k = np.ones(win, np.float32) / win
    return np.convolve(np.pad(v, win // 2, mode="edge"), k, mode="valid")


def band_split(left, right, T, B, r=None):
    r = float(BAND_R if r is None else r)
    ys = np.arange(1080, dtype=np.float32)[:, None]
    xs = np.arange(1920, dtype=np.float32)[None, :]
    Lx = smooth_edge(left)[:, None]
    Rx = smooth_edge(right)[:, None]
    dl, dr = xs - Lx, Rx - xs
    def dist(cy, top):
        s = (ys - T) if top else (B - ys)
        zone = (ys > cy) if top else (ys < cy)
        for d, cx in ((dl, Lx + r), (dr, Rx - r)):
            s = np.where((d < r) & zone, np.hypot(xs - cx, ys - cy) - r, s)
        return s
    s_top, s_bot = dist(T - r, True), dist(B + r, False)
    mid = np.clip(s_top + 0.6, 0, 1.2) / 1.2 * np.clip(s_bot + 0.6, 0, 1.2) / 1.2
    return mid, s_bot, s_top


def band_shade(T, B):
    y1 = np.arange(1080, dtype=np.float32)
    f_top = 1.10 * (0.66 + 0.05 * np.clip(y1 / T, 0, 1))
    f_bot = 1.10 * (0.72 - 0.24 * np.clip((y1 - B) / (1080 - B), 0, 1))
    return np.where(y1 < (T + B) / 2, f_top, f_bot)


PAGE_SAT_FLOOR, PAGE_SAT_KEEP = 0.45, 0.5
PAGE_VIVID = {"switch2"}
PAGE_VIVID_DIM = 0.90
PAGE_VIVID_SAT = 0.78
PAGE_STYLE = {"carbon": {"top": (0.78, 0.66), "hi": (0.80, 0.74), "lo": (0.82, 0.86), "bot": (0.78, 0.72)},
              "glass": {"top": (0.86, 1.16), "hi": (0.80, 1.14), "lo": (0.84, 1.20), "bot": (0.90, 1.18)}}
PAGE_T = {"top": 0.116, "hi": 0.354, "lo": 0.636, "bot": 0.862}
PAGE_HI_Y, PAGE_LO_Y = 350, 705
EDGE_SH = 18
PAGE_DIM_MID = 0.82
PAGE_CACHE = {}


def page_mute(rgb):
    h, s, v = colorsys.rgb_to_hsv(*(x / 255 for x in rgb))
    if s > PAGE_SAT_FLOOR:
        s = PAGE_SAT_FLOOR + PAGE_SAT_KEEP * (s - PAGE_SAT_FLOOR)
    return tuple(round(x * 255) for x in colorsys.hsv_to_rgb(h, s, v))


def page_regions(rgb):
    if USE_REAL and REAL is None:
        real_load(full=False)
    key = tuple(rgb)
    if key not in PAGE_CACHE:
        vivid = any(tuple(colour_for(t)) == key for t in PAGE_VIVID)
        if vivid:
            vh, vs, vv = colorsys.rgb_to_hsv(*(x / 255 for x in key))
            base = tuple(round(x * 255) for x in colorsys.hsv_to_rgb(vh, vs * PAGE_VIVID_SAT, vv * PAGE_VIVID_DIM))
        else:
            base = page_mute(rgb)
        out = {r: base for r in PAGE_T}
        for r, (ks, kv) in PAGE_STYLE.get(args.style, {}).items():
            h, sat, v = colorsys.rgb_to_hsv(*(x / 255 for x in base))
            out[r] = tuple(round(x * 255) for x in colorsys.hsv_to_rgb(h, min(1.0, sat * (1 if vivid else ks)), min(1.0, v * kv)))
        PAGE_CACHE[key] = out
    return PAGE_CACHE[key]


def page_rgb(rgb, region="mid"):
    reg = page_regions(rgb)
    if region == "mid":
        return tuple((a + b) / 2 for a, b in zip(reg["hi"], reg["lo"]))
    return reg[region]


def page_colour(rgb, mid, s_bot, T, B, s_top=None):
    reg = {k: np.array(v, np.float32) for k, v in page_regions(rgb).items()}
    y1 = np.arange(1080, dtype=np.float32)
    t = np.clip((y1 - T) / (B - T), 0, 1)
    f_mid = 1.10 * PAGE_DIM_MID * (1 - 0.09 * t)
    gloss = 0.16 * np.clip(1 - (y1 - T) / 150, 0, 1)
    shadow = 1 - 0.06 * np.clip(1 - s_bot / 14, 0, 1)
    u = np.clip((y1 - PAGE_HI_Y) / (PAGE_LO_Y - PAGE_HI_Y), 0, 1)[:, None]
    cm = (reg["hi"][None, :] * (1 - u) + reg["lo"][None, :] * u)[:, None, :]
    midc = cm * f_mid[:, None, None] * shadow[..., None]
    midc = midc + (255 - midc) * gloss[:, None, None]
    cb = np.where((y1 < (T + B) / 2)[:, None], reg["top"][None, :], reg["bot"][None, :])[:, None, :]
    bandc = cb * band_shade(T, B)[:, None, None] * np.ones((1, 1920, 1), np.float32)
    col = bandc * (1 - mid[..., None]) + midc * mid[..., None]
    if s_top is not None:
        for s, peak, start in ((s_top, 0.2, 0.176), (s_bot, 0.3, 0.392)):
            k = np.clip((s + EDGE_SH) / EDGE_SH, 0, 1)
            a = np.where(s < 0, peak * np.clip((k - start) / (1 - start), 0, 1), 0)[..., None]
            col = col * (1 - a) + 15 * a
    return col


def panel(rgb):
    first, last = blade_edges()
    ys = np.arange(1080, dtype=np.float32)[:, None]
    xs = np.arange(1920, dtype=np.float32)[None, :]
    T, B = float(PANEL_TOP), float(PANEL_BOT)
    mid, s_bot, s_top = band_split(A + last, right_edge(), T, B)
    col = page_colour(rgb, mid, s_bot, T, B, s_top)
    neutral = (xs < (A + first.astype(np.float32) + 1)[:, None])
    col = np.where(neutral[..., None], silver_rows()[:, None, :], col)
    left = A if REAL is None else (A + first.astype(np.float32) + 1)[:, None]
    alpha = ((xs >= left) & (xs < ACT_X1)).astype(np.float32) * 255 * np.ones_like(ys)
    out = np.dstack([np.clip(col, 0, 255), alpha])
    return Image.fromarray(out.astype(np.uint8), "RGBA")


def aa_rrect(img, box, radius, fill=None, outline=None, width=1, q=4):
    x0, y0, x1, y1 = box
    w, h = x1 - x0 + 1, y1 - y0 + 1
    big = Image.new("RGBA", (w * q, h * q), (0, 0, 0, 0))
    cov = Image.new("L", big.size, 0)
    rb = (0, 0, w * q - 1, h * q - 1)
    ImageDraw.Draw(big).rounded_rectangle(rb, radius * q, fill=fill, outline=outline, width=width * q)
    ImageDraw.Draw(cov).rounded_rectangle(rb, radius * q, fill=255 if fill is not None else None,
                                          outline=255 if outline is not None else None, width=width * q)
    B = np.asarray(big, np.float32).reshape(h, q, w, q, 4)
    C = np.asarray(cov, np.float32).reshape(h, q, w, q) / 255
    c = C.mean(axis=(1, 3))
    shape = (B * C[..., None]).sum(axis=(1, 3)) / np.maximum(C.sum(axis=(1, 3)), 1e-6)[..., None]
    reg = np.asarray(img.crop((x0, y0, x1 + 1, y1 + 1)), np.float32)
    out = reg * (1 - c[..., None]) + shape * c[..., None]
    img.paste(Image.fromarray(np.clip(np.round(out), 0, 255).astype(np.uint8), "RGBA"), (x0, y0))


PAGE_TITLES = {
    "atari2600": "Atari 2600", "atari7800": "Atari 7800", "windows": "Windows", "xbox": "Xbox",
    "xbox360": "Xbox 360", "nes": "NES", "snes": "Super Nintendo", "n64": "Nintendo 64",
    "n64dd": "64DD", "gc": "GameCube", "wii": "Wii", "wiiu": "Wii U", "switch": "Switch",
    "switch2": "Switch 2", "3ds": "3DS", "ports": "Ports", "megadrive": "Genesis", "dreamcast": "Dreamcast",
    "psx": "PlayStation", "ps2": "PlayStation 2", "ps3": "PlayStation 3", "psp": "PSP",
    "steam": "Steam", "Remasters": "Remasters", "auto-allgames": "All Games",
    "auto-favorites": "Favorites", "auto-lastplayed": "Recent",
}
TITLE_X, TITLE_BASE = DESC_BOX[0] + 18, 110


def font_for_cap(cap_px):
    size = cap_px
    for _ in range(12):
        f = ImageFont.truetype(FONT, size)
        l, t, r, b = f.getbbox("H")
        if b - t == cap_px:
            break
        size = max(6, round(size * cap_px / max(1, b - t)))
    return f


PS18_CAP, PS22_CAP, LEGEND_CAP, TEXT_WIDEN = 27, 33, 21, 1.0975
CAP_FONTS = {}


def font_px(cap_px):
    if cap_px not in CAP_FONTS:
        lo, hi = cap_px * 0.8, cap_px * 2.2
        for _ in range(24):
            mid = (lo + hi) / 2
            l, t, r, b = ImageFont.truetype(FONT, mid).getbbox("H")
            lo, hi = (mid, hi) if b - t < cap_px else (lo, mid)
        CAP_FONTS[cap_px] = ImageFont.truetype(FONT, hi)
    return CAP_FONTS[cap_px]


def wide_len(text, font):
    return font.getlength(text) * TEXT_WIDEN


def draw_wide(lay, xy, text, font, fill, anchor="lm", shadow=None):
    l, t, r, b = font.getbbox(text, anchor=anchor)
    pad = 6
    tmp = Image.new("RGBA", (r - l + 2 * pad, b - t + 2 * pad), (0, 0, 0, 0))
    d = ImageDraw.Draw(tmp)
    ax, ay = pad - l, pad - t
    if shadow:
        d.text((ax + 2, ay + 2), text, font=font, fill=shadow, anchor=anchor)
    d.text((ax, ay), text, font=font, fill=fill, anchor=anchor)
    tmp = tmp.resize((round(tmp.width * TEXT_WIDEN), tmp.height), Image.LANCZOS)
    x, y = round(xy[0] - ax * TEXT_WIDEN), round(xy[1] - ay)
    sx, sy = max(0, -x), max(0, -y)
    tmp = tmp.crop((sx, sy, min(tmp.width, lay.width - x), min(tmp.height, lay.height - y)))
    lay.alpha_composite(tmp, (x + sx, y + sy))


BUTTON_RGB = {"A": (96, 178, 40), "B": (206, 44, 36), "X": (44, 112, 214), "Y": (240, 186, 28)}
LEGEND_SIZE = (55, 52)


def legend_button(letter, enabled=True):
    own = f"{T}/_inc/pictures/button-{letter.lower()}{'' if enabled else '-off'}.png"
    im = Image.new("RGBA", LEGEND_SIZE, (0, 0, 0, 0))
    if os.path.exists(own):
        ball = Image.open(own).convert("RGBA")
        ball.thumbnail(LEGEND_SIZE, Image.LANCZOS)
        im.alpha_composite(ball, ((LEGEND_SIZE[0] - ball.width) // 2, (LEGEND_SIZE[1] - ball.height) // 2))
        return im
    d, q = 42, 4
    n = d * q
    y, x = np.mgrid[0:n, 0:n].astype(np.float32)
    u, v = (x + 0.5) / n * 2 - 1, (y + 0.5) / n * 2 - 1
    r = np.hypot(u, v)
    rgb = np.array(BUTTON_RGB[letter] if enabled else (204, 202, 198), np.float32)
    depth = np.clip(1.10 - 0.62 * np.clip(r, 0, 1) ** 3.2 + 0.20 * v, 0, 1.25)[..., None]
    col = rgb * depth
    lit = np.clip(1 - np.hypot(u / 0.66, (v + 0.52) / 0.36), 0, 1)[..., None] ** 0.8
    col = col + (255 - col) * lit * 0.62
    glow = np.clip(1 - np.hypot(u / 0.7, (v - 0.72) / 0.42), 0, 1)[..., None]
    col = col + (255 - col) * glow * 0.22
    al = np.clip((0.97 - r) * n / 2 / 1.5, 0, 1) * (1.0 if enabled else 0.62)
    ball = Image.fromarray(np.dstack([np.clip(col, 0, 255), al * 255]).astype(np.uint8), "RGBA").resize((d, d), Image.LANCZOS)
    im.alpha_composite(ball, ((LEGEND_SIZE[0] - d) // 2, (LEGEND_SIZE[1] - d) // 2))
    draw_wide(im, (LEGEND_SIZE[0] / 2, LEGEND_SIZE[1] / 2 + LEGEND_CAP / 2 - 1), letter, font_px(LEGEND_CAP),
              (15, 15, 15, 235 if enabled else 130), "ms")
    return im


def page_title(theme, fullname):
    lay = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    title = PAGE_TITLES.get(theme) or (fullname if not fullname.islower() else fullname.title())
    draw_wide(lay, (TITLE_X, TITLE_BASE), title, font_px(PS22_CAP), (244, 244, 244, 255), "ls", (0, 0, 0, 110))
    return lay


def rrect_mask(w, h, r, q=4):
    m = Image.new("L", (w * q, h * q), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, w * q - 1, h * q - 1), r * q, fill=255)
    return np.asarray(m.resize((w, h), Image.BOX), np.float32) / 255


CARD_R = 19
CARD_EDGE_AT, CARD_EDGE_SIGMA, CARD_EDGE_DARK = 2.0, 1.6, 0.26
CARD_GLOW = ((2.5, 0.0), (6.5, 0.26), (17.0, 0.0))
CARD_GLOW_HEAD, CARD_SEAM_LIGHT = 1.0, 0.05


def card_bg(state=CARD_REST):
    x0, y0, x1, y1 = DESC_BOX
    w, h, R = x1 - x0, y1 - y0, CARD_R
    (hc, ha), (bc, ba) = state
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32) + 0.5
    qx, qy = np.abs(xx - w / 2) - (w / 2 - R), np.abs(yy - h / 2) - (h / 2 - R)
    e = R - (np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) + np.minimum(np.maximum(qx, qy), 0))
    cover = np.clip(e + 0.5, 0, 1)
    head = yy < CARD_HEAD
    col = np.where(head[..., None], np.array(hc, np.float32), np.array(bc, np.float32))
    if state is CARD_REST:
        fx, fy = zip(*CARD_HEAD_FADE)
        ha = ha * np.interp(xx / w, fx, fy).astype(np.float32)
    a = np.where(head, ha, ba) * cover

    def over(col, a, rgb, alpha):
        out = alpha + a * (1 - alpha)
        c = (np.array(rgb, np.float32) * alpha[..., None] + col * (a * (1 - alpha))[..., None]) / np.maximum(out, 1e-6)[..., None]
        return c, out

    seam = ((yy >= CARD_HEAD) & (yy < CARD_HEAD + 2) & (e > CARD_EDGE_AT + 3)).astype(np.float32)
    col, a = over(col, a, (255, 255, 255), CARD_SEAM_LIGHT * seam)
    xs, ys = zip(*CARD_GLOW)
    glow = np.interp(e, xs, ys).astype(np.float32) * np.where(head, CARD_GLOW_HEAD, 1.0) * cover
    col, a = over(col, a, (255, 255, 255), glow)
    dark = CARD_EDGE_DARK * np.exp(-0.5 * ((e - CARD_EDGE_AT) / CARD_EDGE_SIGMA) ** 2) * cover
    col, a = over(col, a, (0, 0, 0), dark)
    lay = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    lay.paste(Image.fromarray(np.dstack([np.clip(col, 0, 255), 255 * np.clip(a, 0, 1)]).astype(np.uint8), "RGBA"), (x0, y0))
    return lay


def boxes():
    return card_bg()


LOGOS = "/usr/share/emulationstation/themes/es-theme-carbon/art/logos"
LOGO_KEEP_ORIGINAL = {"xbox360": (0.0, 0.215), "n64": (0.0, 0.19), "n64dd": (0.0, 0.345),
                      "gc": (0.0, 0.22), "megadrive": (0.0, 1.0)}
LOGO_SOURCE = {"screenshots": "imageviewer-w.svg", "trs80": "trs-80.svg", "dragon64": "dragon32.svg", "rtcw": "iortcw-w.svg",
               "uzdoom": "gzdoom.png", "sgb-msu1": "sgb.svg", "steam": "steam-w.svg", "megadrive": "genesis.svg",
               "switch2": "switch2-w.svg"}
LOGO_TEXT = {"Remasters": "REMASTERS"}
LOGO_AREA, LOGO_MAX_W, LOGO_MAX_H = 42000, 460, 160


def logo_image(theme, width):
    for path in (f"{T}/_inc/logos/{theme}.svg", f"{T}/_inc/logos/{theme}.png",
                 f"{LOGOS}/{LOGO_SOURCE.get(theme, theme + '.svg')}", f"{LOGOS}/{theme}.svg", f"{LOGOS}/{theme}.png"):
        if not os.path.exists(path):
            continue
        if path.endswith(".png"):
            im = Image.open(path).convert("RGBA")
        else:
            with tempfile.NamedTemporaryFile(suffix=".png") as tmp:
                r = subprocess.run(["rsvg-convert", "-w", str(width), "-o", tmp.name, path], capture_output=True)
                if r.returncode:
                    continue
                im = Image.open(tmp.name).convert("RGBA")
                im.load()
        bb = im.getchannel("A").getbbox()
        if bb:
            return im.crop(bb) if path.endswith(".png") else im
    return None


def logo(theme, fullname, box=LOGO_BOX, panel=None, size=None):
    x0, y0, x1, y1 = box
    bw, bh = x1 - x0, y1 - y0
    area, max_w, max_h = size or (LOGO_AREA, LOGO_MAX_W, LOGO_MAX_H)
    im = logo_image(theme, bw)
    if im is None:
        text = LOGO_TEXT.get(theme, fullname)
        f = ImageFont.truetype(FONT, 150)
        track = 0.10 * 150 if theme in LOGO_TEXT else 0
        tw = int(f.getlength(text) + track * len(text)) + 40
        im = Image.new("RGBA", (tw, 220), (0, 0, 0, 0))
        d, x = ImageDraw.Draw(im), 20.0
        for ch in text:
            d.text((x, 20), ch, font=f, fill=(255, 255, 255, 255))
            x += f.getlength(ch) + track
        im = im.crop(im.getbbox())
    w, h = im.size
    k = min(1.0, (area / (w * h)) ** 0.5, max_w / w, max_h / h)
    im = im.resize((max(1, round(w * k)), max(1, round(h * k))), Image.LANCZOS)
    lum = im.convert("L")
    a = im.getchannel("A")
    white = Image.merge("RGBA", (
        lum.point(lambda v: 205 + v * 50 // 255),
        lum.point(lambda v: 205 + v * 50 // 255),
        lum.point(lambda v: 208 + v * 47 // 255),
        a.point(lambda v: v * 235 // 255)))
    rgb = np.asarray(im, np.float32)[..., :3]
    pr, pg, pb = panel or (min(255.0, c * 1.10 * PAGE_DIM_MID) for c in page_rgb(colour_for(theme), "hi"))
    rbar = (rgb[..., 0] + pr) / 2
    dist = np.sqrt((2 + rbar / 256) * (rgb[..., 0] - pr) ** 2 + 4 * (rgb[..., 1] - pg) ** 2
                   + (2 + (255 - rbar) / 256) * (rgb[..., 2] - pb) ** 2)
    def rel_lum(c):
        c = c / 255.0
        c = np.where(c <= 0.03928, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
        return 0.2126 * c[..., 0] + 0.7152 * c[..., 1] + 0.0722 * c[..., 2]
    lp = float(rel_lum(np.array([[pr, pg, pb]], np.float32))[0])
    lx = rel_lum(rgb)
    same_hue = np.clip((dist - 105) / 20, 0, 1)
    dark_on_dark = 1 - np.clip((0.08 - lx) / 0.03, 0, 1) * (lp < 0.08)
    k = (same_hue * dark_on_dark)[..., None]
    w = np.asarray(white, np.float32)
    out = w[..., :3] * (1 - k) + rgb * k
    alpha = w[..., 3:] * (1 - k) + np.asarray(a, np.float32)[..., None] * k
    if theme in LOGO_KEEP_ORIGINAL:
        f0, f1 = LOGO_KEEP_ORIGINAL[theme]
        band = slice(round(f0 * im.width), round(f1 * im.width))
        out[:, band] = rgb[:, band]
        alpha[:, band] = np.asarray(a, np.float32)[:, band, None]
    white = Image.fromarray(np.dstack([out, alpha]).clip(0, 255).astype(np.uint8), "RGBA")
    PAD = 24
    sa = Image.new("L", (im.width + 2 * PAD, im.height + 2 * PAD), 0)
    sa.paste(a.point(lambda v: v * 110 // 255), (PAD, PAD))
    shadow = Image.new("RGBA", sa.size, (0, 0, 0, 0))
    shadow.putalpha(sa.filter(ImageFilter.GaussianBlur(6)))
    lay = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    ox = x0 + (bw - im.width) // 2
    oy = y0 + (bh - im.height) // 2
    lay.alpha_composite(shadow, (ox + 5 - PAD, oy + 6 - PAD))
    lay.alpha_composite(white, (ox, oy))
    return lay


def button(letter, rgb, d=40):
    im = Image.new("RGBA", (d * 4, d * 4), (0, 0, 0, 0))
    dr = ImageDraw.Draw(im)
    D = d * 4
    dr.ellipse((0, 0, D - 1, D - 1), fill=shade(rgb, 0.72) + (255,))
    dr.ellipse((6, 6, D - 7, D - 7), fill=rgb + (255,))
    gloss = Image.new("RGBA", im.size, (0, 0, 0, 0))
    ImageDraw.Draw(gloss).ellipse((D * 0.18, D * 0.06, D * 0.82, D * 0.5), fill=(255, 255, 255, 70))
    im.alpha_composite(gloss)
    f = ImageFont.truetype(FONT, int(D * 0.62))
    l, t, r, b = f.getbbox(letter)
    dr.text(((D - (r - l)) / 2 - l, (D - (b - t)) / 2 - t), letter, font=f, fill=(255, 255, 255, 255))
    return im.resize((d, d), Image.LANCZOS)


def help_bar(rgb):
    lay = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    f = font_px(PS18_CAP)
    ink, sh = (244, 244, 244, 245), (0, 0, 0, 110)
    cy = HINT_Y
    menu = Image.open(f"{T}/_inc/pictures/start.png").convert("RGBA")
    menu.thumbnail((40, 40), Image.LANCZOS)
    x = DESC_BOX[0]
    lay.alpha_composite(menu, (x, cy - menu.height // 2))
    draw_wide(lay, (x + 52, cy + 13), "Menu", f, ink, "ls", sh)
    ax = 1580
    a, b = legend_button("A"), legend_button("B", enabled=False)
    lay.alpha_composite(b, (ax - 29 - b.width // 2, cy - 46 - b.height // 2))
    lay.alpha_composite(a, (ax - a.width // 2, cy - a.height // 2))
    draw_wide(lay, (ax - 33, cy + 13), "Select", f, ink, "rs", sh)
    return lay


GAMERTAG = None
GAMERPIC = None
CARD_NAME_FILE = "/userdata/system/configs/open-blades/gamertag-display"
CARD_ANON = False


def card_name_override():
    try:
        return open(CARD_NAME_FILE, encoding="utf-8").readline().strip() or None
    except OSError:
        return None


def prep_gamercard():
    global GAMERTAG, GAMERPIC, CARD_ANON
    shown = card_name_override()
    if shown:
        GAMERTAG, GAMERPIC, CARD_ANON = shown, None, True
        return
    try:
        for line in open("/userdata/system/batocera.conf", encoding="utf-8", errors="replace"):
            if line.startswith("global.retroachievements.username="):
                GAMERTAG = line.split("=", 1)[1].strip() or None
    except OSError:
        pass
    if not GAMERTAG:
        GAMERTAG = "Player 1"
        if os.path.exists(DEFAULT_PIC):
            GAMERPIC = Image.open(DEFAULT_PIC).convert("RGBA")
        return
    cache = f"{OUT}/_gamerpic.png"
    try:
        if args.cards_only and os.path.exists(cache):
            raise FileExistsError
        url = f"https://media.retroachievements.org/UserPic/{urllib.request.quote(GAMERTAG)}.png"
        req = urllib.request.Request(url, headers={"User-Agent": "open-blades/1.0 (Batocera ES theme renderer)"})
        with urllib.request.urlopen(req, timeout=10) as r:
            data = r.read()
        with open(cache, "wb") as f:
            f.write(data)
    except Exception:
        pass
    if os.path.exists(cache) or os.path.exists(DEFAULT_PIC):
        GAMERPIC = Image.open(cache if os.path.exists(cache) else DEFAULT_PIC).convert("RGBA")


DEFAULT_PIC = f"{T}/_inc/pictures/profile.png"
RA_KEY_FILE = "/userdata/system/configs/open-blades/ra-webapi.key"
RA = None


def ra_summary(user, max_age=0):
    cache = f"{T}/_inc/pages/_ra.json"
    try:
        if max_age and time.time() - os.path.getmtime(cache) < max_age:
            return json.load(open(cache))
    except (OSError, ValueError):
        pass
    try:
        key = open(RA_KEY_FILE).read().strip()
    except OSError:
        key = ""
    if key and user:
        try:
            url = ("https://retroachievements.org/API/API_GetUserSummary.php?u="
                   + urllib.request.quote(user) + "&g=1&a=0&y=" + urllib.request.quote(key))
            req = urllib.request.Request(url, headers={"User-Agent": "open-blades/1.0 (Batocera ES theme renderer)"})
            with urllib.request.urlopen(req, timeout=10) as r:
                d = json.load(r)
            keep = {k: d.get(k) for k in ("TotalPoints", "TotalSoftcorePoints", "TotalTruePoints", "Rank",
                                          "TotalRanked", "MemberSince", "Motto", "RichPresenceMsg")}
            rp = d.get("RecentlyPlayed") or []
            keep["LastGame"] = rp[0].get("Title") if rp else None
            keep["LastConsole"] = rp[0].get("ConsoleName") if rp else None
            ach, games, off = 0, 0, 0
            while True:
                u2 = ("https://retroachievements.org/API/API_GetUserCompletionProgress.php?u="
                      + urllib.request.quote(user) + f"&c=500&o={off}&y=" + urllib.request.quote(key))
                with urllib.request.urlopen(urllib.request.Request(u2, headers=req.headers), timeout=15) as r:
                    cp = json.load(r)
                res = cp.get("Results") or []
                ach += sum(int(x.get("NumAwarded") or 0) for x in res)
                games += len(res)
                off += len(res)
                if not res or off >= int(cp.get("Total") or 0):
                    break
            keep["Achievements"], keep["Games"] = ach, games
            if keep.get("TotalPoints") is not None:
                with open(cache, "w") as f:
                    json.dump(keep, f)
                return keep
        except Exception as e:
            print(f"retroachievements: summary unavailable ({type(e).__name__})", file=sys.stderr)
    try:
        return json.load(open(cache))
    except Exception:
        return None


def fmt_int(v):
    try:
        return f"{int(float(v)):,}"
    except (TypeError, ValueError):
        return None


def gamercard(rgb, state=CARD_REST):
    lay = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    if not GAMERTAG:
        return lay
    X0, Y0, X1, Y1 = DESC_BOX
    d = ImageDraw.Draw(lay)
    if state[1][1] <= 0:
        col = tuple(page_cols(rgb)[2])
        dark = col != (244, 244, 244)
        ink = col + (255,)
    else:
        card = tuple(c + (248 - c) * state[1][1] for c in (min(255, v * 1.05 * PAGE_DIM_MID) for v in page_rgb(rgb, "hi")))
        lc = rel_luminance(card)
        dark = (lc + 0.05) / (rel_luminance((34, 34, 34)) + 0.05) >= 1.05 / (lc + 0.05)
        ink = (34, 34, 34, 255) if dark else (244, 244, 244, 255)
    def txt(xy, t, f, anchor):
        if not dark:
            d.text((xy[0] + 2, xy[1] + 2), t, font=f, fill=(0, 0, 0, 110), anchor=anchor)
        d.text(xy, t, font=f, fill=ink, anchor=anchor)
    txt((X0 + 18, Y0 + CARD_HEAD // 2 + 1), GAMERTAG, ImageFont.truetype(FONT, 36), "lm")
    P = CARD_PIC
    px0, py0 = X0 + 20, Y1 - CARD_PAD - P
    if GAMERPIC is not None:
        pic = GAMERPIC.convert("RGBA").resize((P, P), Image.LANCZOS)
        pic.putalpha(Image.fromarray((rrect_mask(P, P, 5) * np.asarray(pic.getchannel("A"), np.float32)).astype(np.uint8)))
        aa_rrect(lay, (px0 - 3, py0 - 3, px0 + P + 2, py0 + P + 2), 7, fill=(40, 40, 40, 230))
        lay.alpha_composite(pic, (px0, py0))
    if CARD_ANON:
        return lay
    if RA:
        rows = [("Rank", "#" + fmt_int(RA.get("Rank")) if fmt_int(RA.get("Rank")) else "Unranked")]
        total = 0
        for k in ("TotalPoints", "TotalSoftcorePoints"):
            try:
                total += int(float(RA.get(k) or 0))
            except (TypeError, ValueError):
                pass
        rows.append(("Points", fmt_int(total)))
        rows.append(("Achievements", fmt_int(RA.get("Achievements")) or "0"))
    else:
        t = {k: sum(int(SYS_STATS[th].get(k) or 0) for th in SYS_STATS if not th.startswith("auto-") and th not in COLLECTIONS)
             for k in ("visibleGames", "playedGames", "favoriteGames")}
        rows = [("Games", fmt_int(t["visibleGames"])), ("Played", fmt_int(t["playedGames"])),
                ("Favorites", fmt_int(t["favoriteGames"]))]
    f = ImageFont.truetype(FONT, 31)
    rx0, rx1 = px0 + P + 22, X1 - 20
    for k, (label, value) in enumerate(rows[:3]):
        cy = py0 + round(P * (k + 0.5) / 3)
        txt((rx0, cy), label, f, "lm")
        txt((rx1, cy), value, f, "rm")
    return lay


TEXTS = None


def system_description(theme):
    global TEXTS
    if TEXTS is None:
        try:
            TEXTS = json.load(open(f"{T}/_inc/texts.json", encoding="utf-8"))
        except (OSError, ValueError):
            TEXTS = {}
    return TEXTS.get(theme)


def description(theme, rgb):
    lay = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    text = system_description(theme)
    if not text:
        return lay
    x0, y0, x1, y1 = SYS_DESC_BOX
    f = font_px(PS18_CAP)
    lh, base0 = 47, y0 + 31
    most = (y1 - base0) // lh + 1

    def wrap(t):
        out, cur = [], ""
        for w in t.split():
            s = (cur + " " + w).strip()
            if wide_len(s, f) <= (x1 - x0) or not cur:
                cur = s
            else:
                out.append(cur)
                cur = w
        return out + ([cur] if cur else [])

    lines = wrap(text)
    if len(lines) > most:
        import re as _re
        sentences = _re.split(r"(?<=[.!?])\s+", text)
        while len(sentences) > 1 and len(wrap(" ".join(sentences))) > most:
            sentences.pop()
        lines = wrap(" ".join(sentences))
        if len(lines) > most:
            lines = lines[:most]
            lines[-1] = fit(lines[-1] + "…", f, x1 - x0, TEXT_WIDEN)
    col = page_cols(rgb)[2]
    white = col == (244, 244, 244)
    for k, ln in enumerate(lines):
        draw_wide(lay, (x0, base0 + k * lh), ln, f, tuple(col) + (255,), "ls", (0, 0, 0, 110) if white else None)
    return lay


DIVIDER_Y = 381


def divider(rgb):
    x0, _y0, x1, _y1 = SYS_DESC_BOX
    w = x1 - x0
    xs = np.arange(w, dtype=np.float32)[None, :]
    ends = np.clip(xs / 70, 0, 1) * np.clip((w - 1 - xs) / 70, 0, 1)
    ends = ends * ends * (3 - 2 * ends)
    ys = np.arange(-7, 3, dtype=np.float32)[:, None]
    dark = np.where(ys <= 0, 0.21 * (ys + 7) / 7, 0) * ends
    light = np.where(ys == 2, line_light(rgb), 0) * ends
    return line_layer(x0, DIVIDER_Y - 7, dark, light)


def line_light(rgb):
    v = max(page_rgb(rgb)) * 1.05 * PAGE_DIM_MID / 255
    return 0.03 + 0.12 * float(np.clip((0.40 - v) / 0.2, 0, 1))


def line_layer(x0, y0, dark, light):
    a = np.clip(dark + light, 0, 1)
    v = np.where(light > dark, 255, 15) * np.ones_like(a)
    lay = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    lay.alpha_composite(Image.fromarray(np.dstack([v, v, v, 255 * a]).astype(np.uint8), "RGBA"), (x0, y0))
    return lay


def flat_line(x0, x1, y, alpha, light, fade=24):
    w = x1 - x0
    xs = np.arange(w, dtype=np.float32)[None, :]
    ends = np.clip(xs / fade, 0, 1) * np.clip((w - 1 - xs) / fade, 0, 1)
    ends = ends * ends * (3 - 2 * ends)
    ys = np.arange(-2, 4, dtype=np.float32)[:, None]
    return line_layer(x0, y - 2, np.where(ys <= 2, alpha, 0) * ends, np.where(ys == 3, light, 0) * ends)


ROWS_Y0, ROW_PITCH = 370, 72
ROW_ICONS = {"Most Played": 0xf144, "Played": 0xf11b, "Favorites": 0xf005}


def clean_title(t):
    import re as _re
    t = _re.sub(r"^(~[^~]+~\s*)+", "", t or "").strip()
    t = _re.sub(r"\s*[\(\[][^\)\]]*[\)\]]\s*$", "", t).strip()
    return t


def fit(text, font, width, widen=1.0):
    if font.getlength(text) * widen <= width:
        return text
    while len(text) > 1 and font.getlength(text + "…") * widen > width:
        text = text[:-1].rstrip()
    return text + "…"


def stat_rows(theme, rgb):
    lay = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    st = SYS_STATS.get(theme)
    if not st:
        return lay
    total = st.get("visibleGames") or st.get("totalGames") or 0
    most = clean_title(st.get("mostPlayedGame")) if st.get("mostPlayedGame") and (st.get("playedGames") or 0) else ""
    rows = [("Most Played", most or "None yet"),
            ("Played", f"{st.get('playedGames') or 0} of {total}"),
            ("Favorites", f"{st.get('favoriteGames') or 0}")]
    x0, _y, x1, _y2 = DESC_BOX
    col = tuple(page_cols(rgb)[2])
    white = col == (244, 244, 244)
    d = ImageDraw.Draw(lay)
    f = font_px(PS18_CAP)
    fi = ImageFont.truetype(FA6, 39) if os.path.exists(FA6) else None
    lt = line_light(rgb)
    for k in range(4):
        lay.alpha_composite(flat_line(x0 + 4, x1 - 4, ROWS_Y0 + k * ROW_PITCH, 0.29 if k in (1, 2) else 0.16, lt))
    for k, (label, value) in enumerate(rows):
        cy = ROWS_Y0 + k * ROW_PITCH + ROW_PITCH // 2
        lx = x0 + 18
        if fi is not None:
            g = chr(ROW_ICONS[label])
            ic = (lx + 20, cy + 5)
            sh = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
            ImageDraw.Draw(sh).text((ic[0] + 2, ic[1] + 3), g, font=fi, fill=(0, 0, 0, 120), anchor="mm")
            lay.alpha_composite(sh.filter(ImageFilter.GaussianBlur(2)))
            d.text(ic, g, font=fi, fill=(250, 250, 250, 255), anchor="mm")
            lx += 60
        lw = wide_len(label, f)
        val = fit(value, f, (x1 - 18) - (lx + lw + 28), TEXT_WIDEN)
        for (tx, t, anc) in ((lx, label, "ls"), (x1 - 18, val, "rs")):
            draw_wide(lay, (tx, cy + 13), t, f, col + (255,), anc, (0, 0, 0, 110) if white else None)
    return lay


TRAY_X0, TRAY_X1, TRAY_CY, TRAY_H = 292, 1640, 823, 67


def tray_geometry():
    H, cy = TRAY_H, TRAY_CY
    x0 = TRAY_X0 + round(0.23 * H)
    x1 = TRAY_X1
    R = 0.84 * H
    bxg = x0 + 0.51 * H
    _f, last = blade_edges()
    edge = max(A + int(last[y]) for y in range(int(cy - R), int(cy + R) + 1))
    shift = max(0.0, (edge + 6) - (bxg - R))
    return x0 + shift, x1, cy, H, R, bxg + shift


def tray_pill(theme, rgb):
    Q = 4
    x0, x1, cy, H, R, bxg = tray_geometry()
    pad = int(R + 12)
    W, Hh = int(x1 - x0) + 2 * pad, int(2 * R) + 24
    ox, oy = int(x0) - pad, int(cy - Hh / 2)
    S_ = lambda v: round(v * Q)
    lyr = {k: Image.new("L", (W * Q, Hh * Q), 0) for k in ("icon_d", "icon_l")}
    dr = {k: ImageDraw.Draw(v) for k, v in lyr.items()}
    lx0, ly0, lx1, ly1 = x0 - ox, cy - H / 2 - oy, x1 - ox, cy + H / 2 - oy
    r = H / 2
    gx = np.arange(W, dtype=np.float32)[None, :] + 0.5
    gy = np.arange(Hh, dtype=np.float32)[:, None] + 0.5
    d_in = r - np.hypot(gx - np.clip(gx, lx0 + r, lx1 - r), gy - (ly0 + ly1) / 2)
    cov = np.clip(d_in + 0.5, 0, 1)
    pill_d = cov * 0.24 * np.clip(1 - d_in / 7, 0, 1)
    pill_l = cov * 1.8 * max(0.0, line_light(rgb) - 0.03) * np.clip(1 - np.abs(d_in - 2.5), 0, 1)
    bx, by = bxg - ox, cy - oy
    dist = np.hypot(gx - bx, (gy - by) / (18 / 11 * 7 / 12))
    rr = dist / (R / 0.867 - 0.5)
    cpos = [0.553, 0.827, 0.867, 0.886, 0.914, 0.976]
    circ_v = np.interp(rr, cpos, [235, 15, 15, 15, 235, 235])
    circ_a = 0.8 * np.interp(rr, cpos, [0, 50, 80, 0, 40, 0], left=0, right=0) / 255
    circ_a = circ_a * (1 - cov)
    rr3 = dist / (R / 0.867 * 79 / 77)
    c3pos = [0.776, 0.812, 0.855, 0.886, 0.914, 0.929]
    c3_v = np.interp(rr3, c3pos, [15, 15, 15, 15, 235, 235])
    c3_a = 0.3 * np.interp(rr3, c3pos, [0, 50, 150, 0, 40, 0], left=0, right=0) / 255
    t = 0.19 * H
    ix = bx + 0.10 * H
    def icon(d, dx, dy, v):
        d.polygon([(S_(ix - 0.55 * t + dx), S_(by + dy)), (S_(ix + 0.40 * t + dx), S_(by - t + dy)),
                   (S_(ix + 0.40 * t + dx), S_(by + t + dy))], fill=v)
        d.rectangle((S_(ix + 0.58 * t + dx), S_(by - t + dy), S_(ix + 0.98 * t + dx), S_(by + t + dy)), fill=v)
    icon(dr["icon_l"], 0.0, 1.6, 120)
    icon(dr["icon_d"], 0.0, 0.0, 95)
    down = lambda im: np.asarray(im.resize((W, Hh), Image.BOX), np.float32) / 255
    a_d = 1 - (1 - pill_d) * (1 - down(lyr["icon_d"]))
    a_w = 1 - (1 - pill_l) * (1 - down(lyr["icon_l"]) * (1 - down(lyr["icon_d"])))
    out_a = 1 - (1 - a_w) * (1 - a_d)
    v = np.where(out_a > 0, 255 * (a_w * (1 - a_d)) / np.maximum(out_a, 1e-6), 0)
    arr = np.dstack([v, v, v, 255 * out_a]).astype(np.uint8)
    lay = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    circ = np.dstack([circ_v, circ_v, circ_v, 255 * circ_a]).astype(np.uint8)
    lay.alpha_composite(Image.fromarray(circ, "RGBA"), (ox, oy))
    lay.alpha_composite(Image.fromarray(arr, "RGBA"), (ox, oy))
    line3 = np.dstack([c3_v, c3_v, c3_v, 255 * c3_a]).astype(np.uint8)
    lay.alpha_composite(Image.fromarray(line3, "RGBA"), (ox, oy))
    st = SYS_STATS.get(theme) or {}
    title = clean_title(st.get("lastPlayed")) if st.get("lastPlayed") else "Open Tray"
    col = tuple(page_cols(rgb)[2])
    white = col == (244, 244, 244)
    f = font_px(PS18_CAP)
    tx = int(x0 + 1.65 * H)
    title = fit(title, f, (x1 - 40) - tx, TEXT_WIDEN)
    draw_wide(lay, (tx, cy + 13), title, f, col + (255,), "ls", (0, 0, 0, 110) if white else None)
    return lay


ART_BOX, ART_R = (292, 600, 932, 752), 12
ART_PAD = (40, 16)
ART_DIM, ART_BLUR = 0.42, 1.5
ART_SYS_LOGO = (36000, 520, 96)
ART_LOGO_AREA = 40000
ES_API = "http://127.0.0.1:1234"
ART_FRAME_K, ART_FRAME_PAD = 2, 24


def es_media(url):
    if not url:
        return None
    try:
        with urllib.request.urlopen(ES_API + urllib.request.quote(url, safe="/"), timeout=10) as r:
            im = Image.open(io.BytesIO(r.read()))
            im.load()
        return im.convert("RGBA")
    except Exception:
        return None


def keyed_logo(im):
    if im is None or np.asarray(im.getchannel("A")).min() < 250:
        return im
    rgb = np.asarray(im.convert("RGB"), np.int16)
    corners = rgb[[0, 0, -1, -1], [0, -1, 0, -1]]
    if np.abs(corners - corners[0]).max() > 12:
        return im
    near = Image.fromarray(np.where(np.abs(rgb - corners.mean(axis=0)).max(axis=2) <= 24, 255, 0).astype(np.uint8), "L")
    for xy in ((0, 0), (near.width - 1, 0), (0, near.height - 1), (near.width - 1, near.height - 1)):
        ImageDraw.floodfill(near, xy, 128)
    alpha = Image.fromarray(np.where(np.asarray(near) == 128, 0, 255).astype(np.uint8), "L")
    out = im.copy()
    out.putalpha(alpha.filter(ImageFilter.GaussianBlur(0.6)))
    return out


def real_artframe():
    return None


def cover_fit(im, w, h):
    k = max(w / im.width, h / im.height)
    im = im.resize((max(w, round(im.width * k)), max(h, round(im.height * k))), Image.LANCZOS)
    x, y = (im.width - w) // 2, (im.height - h) // 2
    return im.crop((x, y, x + w, y + h))


def last_art(theme, fullname, rgb):
    real = real_artframe()
    x0, y0, x1, y1 = real["pic"] if real else ART_BOX
    e0, f0, e1, f1 = real["ext"] if real else ART_BOX
    w, h, ew, eh, dx, dy = x1 - x0, y1 - y0, e1 - e0, f1 - f0, x0 - e0, y0 - f0
    st = SYS_STATS.get(theme) or {}
    media = (st.get("lastMedia") or {}) if st.get("lastPlayed") else {}
    mark = keyed_logo(es_media(media.get("marquee")))
    if mark is not None and mark.getchannel("A").getbbox() is None:
        mark = None
    if mark is not None:
        back = es_media(media.get("fanart")) or es_media(media.get("image"))
    else:
        back = None
    if back is not None:
        pic = cover_fit(back, ew, eh).filter(ImageFilter.GaussianBlur(ART_BLUR))
        arr = np.asarray(pic, np.float32)[..., :3] * ART_DIM
    else:
        yy = np.clip((np.arange(eh, dtype=np.float32) - dy) / h, 0, 1)[:, None, None]
        arr = np.array(rgb, np.float32)[None, None, :] * (0.34 - 0.14 * yy) * np.ones((1, ew, 1), np.float32)
    pic = Image.fromarray(np.dstack([np.clip(arr, 0, 255), np.full((eh, ew), 255, np.float32)]).astype(np.uint8), "RGBA")
    px, py = ART_PAD
    if mark is not None:
        bb = mark.getchannel("A").point(lambda v: 255 if v > 8 else 0).getbbox()
        mark = mark.crop(bb)
        k = min((w - 2 * px) / mark.width, (h - 2 * py) / mark.height, 2.0,
                (ART_LOGO_AREA / (mark.width * mark.height)) ** 0.5)
        mark = mark.resize((max(1, round(mark.width * k)), max(1, round(mark.height * k))), Image.LANCZOS)
        ox, oy = dx + (w - mark.width) // 2, dy + (h - mark.height) // 2
        PAD = 16
        sa = Image.new("L", (mark.width + 2 * PAD, mark.height + 2 * PAD), 0)
        sa.paste(mark.getchannel("A").point(lambda v: v * 150 // 255), (PAD, PAD))
        shadow = Image.new("RGBA", sa.size, (0, 0, 0, 0))
        shadow.putalpha(sa.filter(ImageFilter.GaussianBlur(5)))
        pic.alpha_composite(shadow, (ox + 3 - PAD, oy + 4 - PAD))
        pic.alpha_composite(mark, (ox, oy))
    else:
        mid = tuple(float(c) for c in np.asarray(pic, np.float32)[dy + h // 4: dy + 3 * h // 4,
                                                                    dx + w // 4: dx + 3 * w // 4, :3].mean(axis=(0, 1)))
        lg = logo(theme, fullname, (x0 + px, y0 + py, x1 - px, y1 - py), mid, ART_SYS_LOGO)
        pic.alpha_composite(lg.crop((e0, f0, e1, f1)))
    lay = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    if real is not None:
        arr = np.asarray(pic, np.float32)
        lay.paste(Image.fromarray(np.dstack([arr[..., :3], 255 * real["alpha"]]).astype(np.uint8), "RGBA"), (e0, f0))
        lay.alpha_composite(real["frame"], real["frame_xy"])
        return lay
    outer = rrect_mask(w, h, ART_R)
    inset = lambda k: np.pad(rrect_mask(w - 2 * k, h - 2 * k, max(2, ART_R - k)), k)
    in1, in3 = inset(1), inset(3)
    col = np.asarray(pic, np.float32)[..., :3]
    ring = np.clip(in1 - in3, 0, 1)[..., None]
    col = col * (1 - 0.35 * ring) + 255 * 0.35 * ring
    edge = np.clip(outer - in1, 0, 1)[..., None]
    col = col * (1 - 0.55 * edge)
    a = outer * (1 - 0.45 * edge[..., 0])
    lay.paste(Image.fromarray(np.dstack([np.clip(col, 0, 255), 255 * np.clip(a, 0, 1)]).astype(np.uint8), "RGBA"), (x0, y0))
    return lay


def content_layer(th, fullname, rgb):
    content = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    content.alpha_composite(page_title(th, fullname))
    content.alpha_composite(boxes())
    save_atomic(logo(th, fullname.lower()).crop(LOGO_LAYER), f"{OUT}/{th}-lg.png")
    content.alpha_composite(divider(rgb))
    content.alpha_composite(description(th, rgb))
    content.alpha_composite(gamercard(rgb))
    content.alpha_composite(stat_rows(th, rgb))
    content.alpha_composite(last_art(th, fullname.lower(), rgb))
    content.alpha_composite(tray_pill(th, rgb))
    content.alpha_composite(help_bar(rgb))
    return content.crop(CONTENT_BOX)


LEFT_X1 = 224
ACT_X0, ACT_X1 = 104, 1920
RIGHT_X0 = 1672


SILVER_ROWS = None


def silver_rows():
    global SILVER_ROWS
    if SILVER_ROWS is None and USE_REAL and not ST.get("real_backdrop"):
        wing = real_load(full=True)["p"]["wing_l"]
        SILVER_ROWS = (wing[:, 2, :3] / np.maximum(wing[:, 2, 3:4], 1e-4) * 255).astype(np.float32)
    if SILVER_ROWS is None:
        top, mid, bot = ST["backdrop"]
        rows = []
        for y in range(1080):
            t = y / 1079
            p, q, u = (top, mid, t / 0.55) if t < 0.55 else (mid, bot, (t - 0.55) / 0.45)
            rows.append([p[j] + (q[j] - p[j]) * u for j in range(3)])
        SILVER_ROWS = np.array(rows, np.float32)
    return SILVER_ROWS


BLADE_LIGHT = ((0.0, 1.0), (0.40, 1.0), (0.667, 0.895), (0.889, 0.787), (0.954, 0.726), (1.0, 0.70))
BACKDROP_LIGHT = ((0.0, 1.0), (0.55, 1.0), (1.0, 0.92))


def bottom_tint(img, rgb, light=BLADE_LIGHT):
    if REAL is not None:
        return img
    a = np.asarray(img.convert("RGBA")).astype(np.float32)
    H = a.shape[0]
    y = np.arange(H, dtype=np.float32) / (H - 1)
    mx = max(1, max(rgb))
    hue = np.array(rgb, np.float32) / mx
    k = min(0.32, 0.32 * (1 - min(rgb) / mx) / 0.63)
    t = np.clip((y - 0.55) / 0.45, 0, 1)
    w = t * t * (3 - 2 * t)
    hf = (1 - k * w)[:, None] + (k * w)[:, None] * hue[None, :]
    hf = hf / np.maximum(hf @ np.array([0.2126, 0.7152, 0.0722], np.float32), 1e-3)[:, None]
    lf = np.interp(y, [p[0] for p in light], [p[1] for p in light]).astype(np.float32)
    c = a[..., :3]
    hi, lo = c.max(axis=2), c.min(axis=2)
    silver = ((hi - lo) / np.maximum(hi, 1) < 0.18)[..., None]
    c = c * np.where(silver, hf[:, None, :], 1.0) * lf[:, None, None]
    c = np.clip(c, 0, 255)
    return Image.fromarray(np.concatenate([c, a[..., 3:4]], axis=2).astype(np.uint8), "RGBA")


def blade_edges(solid=200):
    al = np.asarray(TPL1.getchannel("A"))
    first = np.array([np.argmax(r >= solid) if (r >= solid).any() else TPL1.size[0] for r in al])
    last = np.array([TPL1.size[0] - 1 - np.argmax(r[::-1] >= solid) if (r >= solid).any() else 0 for r in al])
    return first, last


def silver_backdrop(x_from, x_to):
    rows = silver_rows()
    arr = np.zeros((1080, 1920, 4), np.float32)
    xs = np.arange(1920)[None, :]
    inside = (xs >= np.asarray(x_from)[:, None]) & (xs < np.asarray(x_to)[:, None])
    arr[..., :3] = rows[:, None, :]
    arr[..., 3] = np.where(inside, 255, 0)
    im = Image.fromarray(arr.astype(np.uint8), "RGBA")
    im.putalpha(im.getchannel("A").filter(ImageFilter.GaussianBlur(1.5)))
    return im


DITHER = None


def dither(rgb):
    global DITHER
    if DITHER is None:
        n = 256
        d = np.random.RandomState(44).rand(n, n)
        f = np.hypot(*np.meshgrid(np.fft.fftfreq(n), np.fft.fftfreq(n)))
        for _ in range(8):
            d = np.fft.ifft2(np.fft.fft2(d - d.mean()) * (1 - np.exp(-(f / 0.28) ** 4))).real
            d = (np.argsort(np.argsort(d, axis=None)).reshape(n, n) + 0.5) / (n * n)
        DITHER = np.tile(d, (5, 8)).astype(np.float32)
    h, w = rgb.shape[:2]
    return np.clip(np.floor(rgb + DITHER[:h, :w, None]), 0, 255)


REAL_DIR = next((d for d in (f"{T}/_inc/skin-own/{args.style}", f"{T}/_inc/skin/{args.style}")
                 if os.path.exists(f"{d}/skin.json")), f"{T}/_inc/skin/{args.style}")
REAL = None
USE_REAL = True
REAL_APEX = 258
REAL_RIGHT = 1701
PREV_W = A + 72
SOLID = 200 / 255


def skin_hash():
    if not USE_REAL:
        return None
    raw = open(f"{REAL_DIR}/skin.json", "rb").read()
    h = hashlib.sha1(raw)
    for name in sorted(json.loads(raw)["pieces"]):
        h.update(name.encode() + b"\0" + open(f"{REAL_DIR}/{name}.png", "rb").read())
    return h.hexdigest()


def real_place(meta, name, dx2):
    p = meta["pieces"][name]
    im = Image.open(f"{REAL_DIR}/{name}.png").convert("RGBA")
    canvas = Image.new("RGBA", (1920 * 2, 1080 * 2), (0, 0, 0, 0))
    canvas.paste(im, (p["x0"] + dx2, p["y0"]))
    return np.asarray(canvas.convert("RGBa").resize((1920, 1080), Image.LANCZOS)).astype(np.float32) / 255


def real_load(full=True):
    global REAL
    meta = json.load(open(f"{REAL_DIR}/skin.json"))
    if REAL is None:
        lo = real_place(meta, "active_lo", 0)
        apex = max(np.nonzero(r)[0].max() for r in lo[..., 3] >= SOLID if r.any())
        r0 = real_place(meta, "grey_r0", 0)
        first = int(np.argmax(r0[540, :, 3] >= SOLID))
        REAL = {"meta": meta, "dxa": round(2 * (REAL_APEX - apex)), "dxr": round(2 * (REAL_RIGHT - first)), "p": {}}
    for name in (meta["pieces"] if full else ("active_lo", "grey_r0")):
        if name not in REAL["p"]:
            dx = REAL["dxr"] if name.endswith("_r") or name.startswith("grey_r") else REAL["dxa"]
            REAL["p"][name] = real_place(meta, name, dx)
    return REAL


def real_over(dst, src, x0=0, y0=0):
    h, w = src.shape[:2]
    ax0, ay0, ax1, ay1 = max(0, x0), max(0, y0), min(dst.shape[1], x0 + w), min(dst.shape[0], y0 + h)
    if ax1 <= ax0 or ay1 <= ay0:
        return dst
    s = src[ay0 - y0:ay1 - y0, ax0 - x0:ax1 - x0]
    d = dst[ay0:ay1, ax0:ax1]
    dst[ay0:ay1, ax0:ax1] = s + d * (1 - s[..., 3:4])
    return dst


def real_image(arr):
    return Image.fromarray(np.round(np.clip(arr, 0, 1) * 255).astype(np.uint8), "RGBa").convert("RGBA")


def real_from_image(im):
    return np.asarray(im.convert("RGBa")).astype(np.float32) / 255


def map_colour(c, ref, brand, ref_h=None):
    h, s, v = colorsys.rgb_to_hsv(*(x / 255 for x in c))
    rh, rs, rv = colorsys.rgb_to_hsv(*(x / 255 for x in ref))
    if ref_h is not None:
        rh = ref_h
    bh, bs, bv = colorsys.rgb_to_hsv(*(x / 255 for x in brand))
    dh = (h - rh + 0.5) % 1 - 0.5
    ns = min(1.0, bs * s / rs) if rs > 1e-3 else s
    nv = min(1.0, bv * v / rv) if rv > 1e-3 else v
    return tuple(round(x * 255) for x in colorsys.hsv_to_rgb((bh + dh) % 1, ns, nv))


def skin_relation(rgb, pairs):
    return apply_relation(rgb, relations(pairs))


def hsv_relation(ref, sty):
    hsv = lambda c: colorsys.rgb_to_hsv(*(x / 255 for x in c))
    rh, rs, rv = hsv(ref)
    sh, ss, sv = hsv(sty)
    return (rh, (sh - rh + 0.5) % 1 - 0.5, ss / max(rs, 1e-3), sv / max(rv, 1e-3))


def relations(pairs):
    return sorted(hsv_relation(ref, sty) for ref, sty in pairs)


def apply_relation(rgb, rel):
    bh, bs, bv = colorsys.rgb_to_hsv(*(x / 255 for x in rgb))
    if bs < 0.25:
        dh, sk, vk = 0.0, float(np.mean([r[2] for r in rel])), float(np.mean([r[3] for r in rel]))
    else:
        hs = [r[0] for r in rel]
        j = next((k for k, h in enumerate(hs) if h > bh), 0)
        a, b = rel[j - 1], rel[j]
        span = (b[0] - a[0]) % 1 or 1.0
        f = ((bh - a[0]) % 1) / span
        dh, sk, vk = (a[1] + (b[1] - a[1]) * f, a[2] + (b[2] - a[2]) * f, a[3] + (b[3] - a[3]) * f)
    return tuple(round(x * 255) for x in colorsys.hsv_to_rgb((bh + dh) % 1, min(1.0, bs * sk), min(1.0, bv * vk)))


def real_caption(dst, cap, dx, text, dark=True):
    k = 18 / 11 * cap["scale"]
    em = cap["point_size"] * 100 / 72 * k
    f = ImageFont.truetype(FONT, round(em * 2))
    base, pad = 1.0064 * em * 2, 8
    w = int(f.getlength(text)) + 2 * pad + 8
    h = int(base + em * 0.8) + 2 * pad
    tcol, scol = ((15, 15, 15, 150), (235, 235, 235, 128)) if dark else ((240, 240, 240, 235), (15, 15, 15, 128))
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    for (ox, oy), col in (((2 * k, 2 * k), scol), ((0, 0), tcol)):
        lay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        ImageDraw.Draw(lay).text((pad + ox, pad + base + oy), text, font=f, fill=col, anchor="ls")
        im.alpha_composite(lay)
    rot = im.rotate(-90, expand=True)
    X2 = round(2 * (cap["x"] + dx / 2)) - (h - pad)
    Y2 = round(2 * cap["y"]) - pad
    ex, ey = X2 % 2, Y2 % 2
    c2 = Image.new("RGBA", (rot.width + ex + (rot.width + ex) % 2, rot.height + ey + (rot.height + ey) % 2), (0, 0, 0, 0))
    c2.paste(rot, (ex, ey))
    one = np.asarray(c2.convert("RGBa").reduce(2)).astype(np.float32) / 255
    return real_over(dst, one, (X2 - ex) // 2, (Y2 - ey) // 2)


def real_highlight(dst, name, rgb, weight=None):
    m = REAL["meta"]
    if args.style == "glass":
        col = np.array(skin_relation(rgb, [(b["hl_ref"], b["hl"]) for b in m["blades"]]), np.float32) / 255
    else:
        col = np.array(map_colour(m["palette_colour"], m["reference_colour"], rgb), np.float32) / 255
    a = (REAL["p"][name][..., 3:4] if weight is None else weight) * dst[..., 3:4]
    dst[..., :3] = col * a + dst[..., :3] * (1 - a)
    return dst


def even_steps(a, axis, at, sigma):
    line = np.take(a, at, axis=1 - axis)
    on = np.flatnonzero(line > 0.5 / 255)
    if len(on) < 4 * sigma:
        return a
    part = line[on[0]:on[-1] + 1]
    r = int(3 * sigma)
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma) ** 2)
    ends = np.concatenate([2 * part[0] - part[r:0:-1], part, 2 * part[-1] - part[-2:-r - 2:-1]])
    f = np.ones_like(line)
    f[on[0]:on[-1] + 1] = np.convolve(ends, k / k.sum(), "valid") / part
    return a * (f[:, None] if axis == 0 else f[None, :])


def list_left(rgb, x_to):
    P = REAL["p"]
    cover = np.asarray(silver_backdrop(np.zeros(1080, int), x_to).getchannel("A"), np.float32)[..., None] / 255
    arr = np.concatenate([np.broadcast_to(silver_rows()[:, None, :] / 255, (1080, 1920, 3)) * cover, cover], axis=2)
    raw = np.asarray(Image.open(f"{REAL_DIR}/shadow_l.png").convert("RGBA"))
    grey = np.median(raw[raw[..., 3] > 30][:, :3], axis=0) / 255
    a = (even_steps(P["shadow_l"][..., 3], 1, 540, 5)[..., None] * cover).astype(np.float32)
    arr = real_over(arr.astype(np.float32), np.concatenate([a * grey, a], axis=2).astype(np.float32))
    return real_highlight(arr, "hl_l", rgb, even_steps(P["hl_l"][..., 3], 0, 20, 18)[..., None])


def real_window(act, x0):
    win = (act[..., 3:4] >= 0.99).astype(np.float32)
    win[:, :x0] = 0
    return win


REAL_CACHE = {}
REAL_PARTS = {}


def real_active(theme):
    if theme in REAL_CACHE:
        return REAL_CACHE[theme].copy()
    m, P = REAL["meta"], REAL["p"]
    rgb = colour_for(theme)
    tt = P["jewel_t"]
    t = np.where(tt[..., 3] > 1e-4, tt[..., 0] / np.maximum(tt[..., 3], 1e-4), 0)
    body = (P["active_lo"][..., 3] > 0.99) & (tt[..., 3] > 0.5)
    tm = float(np.median(t[body]))
    mid = [np.interp(tm, m["jewel"]["pos"], [c[k] for c in m["jewel"]["rgb"]]) for k in range(3)]
    ref_h = colorsys.rgb_to_hsv(*(x / 255 for x in mid))[0]
    if args.style == "glass":
        at = lambda j: tuple(np.interp(tm, j["pos"], [c[k] for c in j["rgb"]]) for k in range(3))
        target = skin_relation(rgb, [(at(b["jewel_ref"]), at(b["jewel"])) for b in m["blades"]])
        own = at(m["jewel"])
        stops = np.array([map_colour(c, own, target) for c in m["jewel"]["rgb"]], np.float32) / 255
    else:
        stops = np.array([map_colour(c, m["reference_colour"], rgb, ref_h) for c in m["jewel"]["rgb"]], np.float32) / 255
    col = np.stack([np.interp(t, m["jewel"]["pos"], stops[:, k]) for k in range(3)], axis=-1)
    lo, hi = P["active_lo"], P["active_hi"]
    g0, g1 = m["greys"]
    build = lambda c: np.concatenate([lo[..., :3] + (hi[..., :3] - lo[..., :3]) * (c - g0) / (g1 - g0), lo[..., 3:4]], axis=2)
    out = build(col)
    cap = m["captions"]["active"]
    text = LABELS.get(theme, theme.lower())
    em = cap["point_size"] * 100 / 72 * 18 / 11 * cap["scale"]
    x0, x1 = int(cap["x"] + REAL["dxa"] / 2 - 1.3 * em), int(cap["x"] + REAL["dxa"] / 2)
    y0, y1 = int(cap["y"]), int(cap["y"] + ImageFont.truetype(FONT, round(em)).getlength(text))
    zone = np.zeros(lo.shape[:2], bool)
    zone[y0:y1, x0:x1] = True
    zone &= lo[..., 3] > 0.99
    mean = lambda arr: tuple(arr[..., :3][zone].mean(axis=0) * 255)
    if args.style == "carbon":
        dark = True
        if rel_luminance(mean(out)) < ACTIVE_MIN_LUM:
            for u in np.linspace(0, 1, 51):
                lit = build(col + (1 - col) * u)
                if rel_luminance(mean(lit)) >= ACTIVE_MIN_LUM:
                    break
            ys = np.arange(1080, dtype=np.float32)
            wv = np.clip(1 - (ys - y1) / ACTIVE_LIT_FADE, 0, 1)
            wv = (wv * wv * (3 - 2 * wv))[:, None, None]
            out = build(col + (1 - col) * u * wv)
    else:
        bg = mean(out)
        if args.style == "glass":
            ink = tuple(0.412 * c + 0.588 * 15 for c in bg)
            dark = (rel_luminance(bg) + 0.05) / (rel_luminance(ink) + 0.05) >= 2.2
        else:
            dark = luminance(bg) > 0.30
    body = out.copy()
    out = real_caption(out, cap, REAL["dxa"], text, dark)
    out = real_highlight(out, "hl_l", rgb)
    if args.style in BG_STYLES:
        cap_l = real_caption(np.zeros_like(out), cap, REAL["dxa"], text, dark)
        capped = real_over(body.copy(), cap_l)
        hl = real_highlight(np.dstack([np.zeros_like(capped[..., :3]), capped[..., 3:4]]), "hl_l", rgb)
        hl[..., 3:4] = REAL["p"]["hl_l"][..., 3:4] * capped[..., 3:4]
        REAL_PARTS[theme] = (body.astype(np.float32), real_over(cap_l, hl).astype(np.float32))
    REAL_CACHE[theme] = out
    return out.copy()


def real_wing(side):
    out = REAL["p"][f"wing_{side}"].copy()
    if ST.get("real_backdrop"):
        if f"fill_{side}" not in REAL["p"]:
            raise SystemExit(f"{args.style}: the blades in {REAL_DIR} have no fill_{side}")
        w = REAL["p"][f"fill_{side}"][..., 3:4]
        out[..., :3] -= w * (REAL["meta"]["wing_fill"] - silver_rows()[:, None, :]) / 255
    return out


def real_left(i, names, rgb):
    n, P, caps = len(names), REAL["p"], REAL["meta"]["captions"]
    out = real_wing("l")
    for name in ("grey_l1", "grey_l0"):
        out = real_over(out, P[name])
    for slot, k in (("l1", 2), ("l0", 1)):
        out = real_caption(out, caps[slot], REAL["dxa"], LABELS.get(names[(i - k) % n], names[(i - k) % n].lower()))
    out = real_over(out, P["shadow_l"])
    return real_highlight(out, "hl_l", rgb)


def real_right(i, names, rgb):
    n, P, caps = len(names), REAL["p"], REAL["meta"]["captions"]
    out = real_wing("r")
    for slot, k in (("r2", 3), ("r1", 2), ("r0", 1)):
        out = real_over(out, P[f"grey_{slot}"])
        out = real_caption(out, caps[slot], REAL["dxr"], LABELS.get(names[(i + k) % n], names[(i + k) % n].lower()))
    return real_highlight(out, "hl_r", rgb)


def right_edge():
    if REAL is not None:
        al = REAL["p"]["grey_r0"][..., 3] >= SOLID
        return np.array([int(np.argmax(r)) if r.any() else 1920 for r in al])
    W = TPL1.size[0]
    _first, last = blade_edges()
    return R_IN + (W - 1 - last)


def render_stack_real(i, names, fullnames):
    th = names[i]
    rgb = colour_for(th)
    first, _last = blade_edges()
    act = real_active(th)
    win = real_window(act, ACT_X0)
    wf = np.where(win[..., 0].any(axis=1), np.argmax(win[..., 0] > 0, axis=1), A + first)
    left = real_from_image(silver_backdrop(np.zeros(1080, int), np.maximum(A + first, wf)))
    left = real_over(left, real_left(i, names, rgb))
    left = real_over(left, act * (1 - win))
    left *= (1 - win)
    w_ = win[..., 0] > 0
    left[w_.any(axis=1)[:, None] & (np.cumsum(w_[:, ::-1], axis=1)[:, ::-1] == 0)] = 0
    active = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    active.alpha_composite(panel(rgb))
    active.alpha_composite(real_image(act))
    content = content_layer(th, fullnames[i], rgb)
    re = right_edge()
    right = real_from_image(silver_backdrop(re, np.full(1080, 1920)))
    right = real_over(right, real_right(i, names, rgb))
    layers = (real_image(left).crop((0, 0, LEFT_X1, 1080)), active.crop((ACT_X0, 0, ACT_X1, 1080)),
              real_image(right).crop((RIGHT_X0, 0, 1920, 1080)), content)
    if args.style in BG_STYLES:
        glass = REAL_PARTS[th] + (glass_weight(win),)
        layers += (bg_layer(rgb, th, real_image(act), glass).crop((ACT_X0, 0, ACT_X1, 1080)),)
    return layers


def glass_weight(win):
    g0, g1 = REAL["meta"]["greys"]
    lo, hi = REAL["p"]["active_lo"], REAL["p"]["active_hi"]
    x = np.clip(((hi[..., :3] - lo[..., :3]).mean(axis=-1) / (g1 - g0) - 0.07) / 0.18, 0, 1)
    wm = Image.fromarray(np.round(win[..., 0] * 255).astype(np.uint8), "L")
    wm = np.asarray(wm.filter(ImageFilter.MinFilter(5)).filter(ImageFilter.GaussianBlur(1.5)), np.float32) / 255
    return x * x * (3 - 2 * x) * wm * win[..., 0]


def render_stack(i, names, fullnames):
    return render_stack_real(i, names, fullnames)


PAGE_X0, PAGE_X1 = 128, 1850
PAGE_PIV = 0.1
PAGE_ZOOM = None
HEAD_Y, SHEET_Y1 = 196, 851
SHEET_X0, SHEET_X1 = 241, 1714
LIST_X0, LIST_X1, LIST_Y0 = 241, 963, 206
LIST_FONT, LIST_ROWS, ROW_H = 32, 11, 58
LIST_LINE = ROW_H / LIST_FONT
LIST_COVER = (LIST_X0 + 4, LIST_Y0, LIST_X1 - 4, LIST_Y0 + LIST_ROWS * ROW_H + 2)
R_COL0, R_COL1 = 997, 1700
GREY_BOX = (R_COL0, 331, R_COL1, 830)
MEDIA_IN = (1013, 345, 1683, 722)
MEDIA_BOX = (MEDIA_IN[0] - 3, MEDIA_IN[1] - 3, MEDIA_IN[2] + 3, MEDIA_IN[3] + 3)
COVER_W, COVER_H, COVER_INSET = 200, 250, 14
COVER_BOX = (MEDIA_IN[2] - COVER_INSET - COVER_W, MEDIA_IN[3] - COVER_INSET - COVER_H,
             MEDIA_IN[2] - COVER_INSET, MEDIA_IN[3] - COVER_INSET)
COVER_SHADOW = ((2, 0.30), (4, 0.20), (6, 0.12))
META_ROWS = (741, 775, 809)
META_COLS = ((1013, 1128, 1340), (1352, 1482, 1683))
EDGE_X = 1724
EDGE_SHADE, TRIM_W, GROOVE_W = 22, 3.2, 2.0


def page_right_edge():
    return smooth_edge(right_edge() + (EDGE_X - R_IN))
FRAME = 1000 / 60
OPEN_FRAMES = 22
OPEN_MS = round(OPEN_FRAMES * FRAME)
OPEN_KNOTS = (0, 3, 6, 10, 22)
PAGE_IN_KNOTS = (16, 19, 22, 24, 30)


def frame_ms(f):
    return round(f * FRAME) + 8


def open_ease(t):
    return 2 * t * t - t ** 3


def page_in(f):
    return min(1, max(0, (f - 16) / 8)) * min(1, max(0, (f - 13) / 17))


def frame_chain(prop, points):
    out = []
    for (f0, v0), (f1, v1) in zip(points, points[1:]):
        begin = 0 if f0 == 0 else round(f0 * FRAME) + 8
        out.append(f'<animation property="{prop}" from="{v0:.5f}" to="{v1:.5f}" '
                   f'begin="{begin}" duration="{round((f1 - f0) * FRAME) - 2}"/>')
    return "".join(out)


def open_slide(prop, a, b):
    return (frame_chain(prop, [(f, a + (b - a) * open_ease(f / OPEN_FRAMES)) for f in OPEN_KNOTS])
            + f'<animation property="{prop}" from="{b:.5f}" to="{b:.5f}" begin="680" duration="1"/>')


def fade_end(v):
    return f'<animation property="opacity" from="{v}" to="{v}" begin="{frame_ms(PAGE_IN_KNOTS[-2]) + 510}" duration="1"/>'


PAGE_IN = ('<animation property="opacity" from="0" to="0" duration="1"/>'
           + frame_chain("opacity", [(f, page_in(f)) for f in PAGE_IN_KNOTS]) + fade_end(1))
COVER_OUT = ('<animation property="opacity" from="1" to="1" duration="1"/>'
             + frame_chain("opacity", [(f, 1 - page_in(f)) for f in PAGE_IN_KNOTS]) + fade_end(0))
TITLES ={"megadrive": "Genesis", "auto-allgames": "All Games", "auto-favorites": "Favorites"}


def mix(p, q, t):
    return tuple(round(p[j] + (q[j] - p[j]) * t) for j in range(3))


def page_cols(rgb):
    band = page_rgb(rgb, "top")
    prgb = page_rgb(rgb)
    mcol = tuple(min(255, c * 1.05 * PAGE_DIM_MID) for c in prgb)
    lm = rel_luminance(mcol)
    dark = shade(prgb, 0.16) if luminance(prgb) > 0.30 else (22, 22, 24)
    if (lm + 0.05) / (rel_luminance(dark) + 0.05) >= (1.05) / (lm + 0.05):
        text, dim = dark, mix(dark, mcol, 0.35)
    else:
        text, dim = (244, 244, 244), (214, 214, 214)
    box = (245, 245, 245)
    btext, bdim = (17, 17, 17), (96, 96, 96)
    return band, box, text, dim, btext, bdim


def page_sheet(th, rgb, fullname):
    band, box, text, dim, btext, bdim = page_cols(rgb)
    W = TPL1.size[0]
    first, last = blade_edges()
    right = page_right_edge()
    mid, s_bot, s_top = band_split(A + last, right, HEAD_Y, SHEET_Y1)
    col = page_colour(rgb, mid, s_bot, HEAD_Y, SHEET_Y1, s_top)
    xs = np.arange(1920, dtype=np.float32)[None, :]
    dd = xs - right[:, None]
    u = np.clip((dd + EDGE_SHADE) / EDGE_SHADE, 0, 1)
    col = col * (1 - 0.62 * u * u * (3 - 2 * u))[..., None]
    alpha = ((xs >= PAGE_X0) & (dd < 3)).astype(np.float32) * 255
    page = Image.fromarray(np.dstack([np.clip(col, 0, 255), alpha]).astype(np.uint8), "RGBA")
    lay = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    title = TITLES.get(th, fullname if not fullname.islower() else fullname.title())
    draw_wide(lay, (265, 182), title, font_px(PS22_CAP), (244, 244, 244, 255), "ls", (0, 0, 0, 110))
    lt = line_light(rgb)
    seps = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    sep_ys = []
    for k in range(1, LIST_ROWS + 1):
        y = LIST_Y0 + k * ROW_H
        if y >= SHEET_Y1 - 4:
            break
        for dr in (d, ImageDraw.Draw(seps)):
            dr.rectangle((LIST_X0 + 8, y - 3, LIST_X1 - 8, y + 1), fill=(15, 15, 15, round(0.29 * 255)))
            dr.line((LIST_X0 + 8, y + 2, LIST_X1 - 8, y + 2), fill=(255, 255, 255, round(lt * 255)))
        sep_ys.append(y)
    if GAMERPIC is not None:
        pic = GAMERPIC.resize((70, 70), Image.LANCZOS)
        pm = Image.new("L", (280, 280), 0)
        ImageDraw.Draw(pm).rounded_rectangle((0, 0, 279, 279), 34, fill=255)
        pic.putalpha(pm.resize((70, 70), Image.LANCZOS))
        lay.alpha_composite(pic, (R_COL0 + 16, 233))
    if GAMERTAG:
        d.text((R_COL0 + 104, 252), GAMERTAG, font=ImageFont.truetype(FONT, 32), fill=text + (255,), anchor="lm")
    fs = ImageFont.truetype(FONT, 22)
    d.text((R_COL0 + 104, 290), "Times Played", font=fs, fill=dim + (255,), anchor="lm")
    d.text((R_COL0 + 380, 290), "Game Time", font=fs, fill=dim + (255,), anchor="lm")
    x0, y0, x1, y1 = GREY_BOX
    aa_rrect(lay, GREY_BOX, 12, fill=box + (205,), outline=(0, 0, 0, 110), width=2)
    aa_rrect(lay, MEDIA_BOX, 5, fill=(0, 0, 0, 170))
    fm = ImageFont.truetype(FONT, 21)
    for (lx, _a, _b), labels in zip(META_COLS, (("Released", "Developer", "Rating"), ("Genre", "Players", "Last Played"))):
        for label, cy in zip(labels, META_ROWS):
            d.text((lx, cy), label, font=fm, fill=bdim + (255,), anchor="lm")
    f = font_px(PS18_CAP)
    ink, sh = (244, 244, 244, 245), (0, 0, 0, 110)
    rows = (894, 940)

    def hints(lay):
        for icon, label, cy, x in (("start", "Menu", rows[0], 265 + 33), ("select", "Options", rows[1], 265)):
            im = Image.open(f"{T}/_inc/pictures/{icon}.png").convert("RGBA")
            im.thumbnail((36, 36), Image.LANCZOS)
            lay.alpha_composite(im, (x, cy - im.height // 2))
            draw_wide(lay, (x + 48, cy + 13), label, f, ink, "ls", sh)
        for letter, label, cy, ax in (("B", "Back", rows[0], R_COL1 - 18 - 29), ("A", "Launch", rows[1], R_COL1 - 18)):
            g = legend_button(letter)
            lay.alpha_composite(g, (ax - g.width // 2, cy - g.height // 2))
            draw_wide(lay, (ax - 33, cy + 13), label, f, ink, "rs", sh)
    hints(lay)
    bare = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    hints(bare)
    bare = Image.alpha_composite(page, bare)
    cover = page.crop(LIST_COVER)
    _f, _l = blade_edges()
    ca = np.asarray(cover).copy()
    cx = np.arange(LIST_COVER[0], LIST_COVER[2])[None, :]
    ca[..., 3] = np.where(cx > (A + _l[LIST_COVER[1]:LIST_COVER[3]] + 1)[:, None], ca[..., 3], 0)
    cover = Image.fromarray(ca, "RGBA")
    glass = glass_nl = None
    if BG is not None and args.style in BG_STYLES:
        pmask = np.asarray(page)[..., 3] > 0
        _pan, g1, gref, alpha = bg_page(page, pmask)
        BG_LIST[th] = (g1, gref, alpha)
        glass = bg_fill_dark(page, pmask, alpha, gref)
        glass_nl = glass.copy()
        glass.alpha_composite(lay)
        ink = without_seps(lay, seps, sep_ys)
    page.alpha_composite(lay)
    lay = page
    first, _last = blade_edges()
    cut = A + first + 4
    xs = np.arange(1920)[None, :]

    def cut_left(im):
        arr = np.asarray(im).copy()
        arr[..., 3] = np.where(xs < cut[:, None], 0, arr[..., 3])
        return Image.fromarray(arr, "RGBA")
    return (cut_left(lay).crop((PAGE_X0, 0, PAGE_X1, 1080)), cover,
            (cut_left(glass), cut_left(glass_nl), cut_left(seps), cut_left(ink)) if glass is not None else None,
            cut_left(bare).crop((PAGE_X0, 0, PAGE_X1, 1080)))


def sep_boxes(ys):
    return [(LIST_X0 + 8, y - 3, LIST_X1 - 8, y + 2) for y in ys]


def without_seps(lay, seps, ys):
    a, s = np.asarray(lay).copy(), np.asarray(seps)
    for x0, y0, x1, y1 in sep_boxes(ys):
        if not np.array_equal(a[y0:y1 + 1, x0:x1 + 1], s[y0:y1 + 1, x0:x1 + 1]):
            raise SystemExit(f"without_seps: something else is drawn in the separator box at y {y0}")
        a[y0:y1 + 1, x0:x1 + 1] = 0
    return Image.fromarray(a, "RGBA")


GLOW_PEAK, GLOW_CENTRE, GLOW_SIGMA, GLOW_POW = 0.72, 0.30, 0.20, 3.0


def glow_floor(rgb):
    mcol = [min(255, c * 1.05 * PAGE_DIM_MID) for c in page_rgb(rgb)]
    lt = rel_luminance((0x14, 0x18, 0x1C))
    for k in range(0, 73):
        a = k / 100
        c = tuple(m + (255 - m) * a for m in mcol)
        if (rel_luminance(c) + 0.05) / (lt + 0.05) >= 4.5:
            return a
    return GLOW_PEAK


def glow_bar(w, h, floor=0.0):
    u = np.linspace(0, 1, w, dtype=np.float32)[None, :]
    v = np.linspace(0, 1, h, dtype=np.float32)[:, None]
    g = np.exp(-0.5 * (np.abs(u - GLOW_CENTRE) / GLOW_SIGMA) ** GLOW_POW)
    px = np.arange(w, dtype=np.float32)[None, :]
    ends = np.clip(px / 16, 0, 1) * np.clip((w - 1 - px) / 40, 0, 1)
    a = floor * ends + (GLOW_PEAK - floor * ends) * g
    ramp = np.clip(px / 90, 0, 1)
    a = a * ramp * ramp * (3 - 2 * ramp)
    a = a * (1.0 - 0.14 * v)
    a[0, :] = np.minimum(1, a[0, :] * 1.25 + 0.05)
    arr = np.zeros((h, w, 4), np.float32)
    arr[..., :3] = 255
    arr[..., 3] = 255 * np.clip(a, 0, 1)
    return Image.fromarray(np.round(arr).astype(np.uint8), "RGBA")


def hexc(rgb):
    return "%02X%02X%02X" % tuple(rgb)


def warm_twins(parts):
    import re as _re
    out, seen = [], set()
    for p in parts:
        m = _re.match(r'<image name="(\w+)" extra="true"( ifSubset="[^"]*")?>', p)
        if not m:
            continue
        paths = tuple(_re.findall(r'<path(?: ifSubset="[^"]*")?>[^<]*</path>', p))
        if (not paths or any("{game:" in q or "/bg/" in q or q.endswith(('_silver.png</path>', '-r.png</path>')) for q in paths)
                or paths in seen):
            continue
        seen.add(paths)
        size = _re.search(r"<size>[^<]*</size>", p)
        if size is None or _re.search(r"<(tile|shared|maxSize|minSize)\b|<(size|linearSmooth) ifSubset", p):
            raise SystemExit(f"warm_twins: {m.group(1)} has no plain <size>, or a tile/shared/maxSize/minSize or a "
                             f"conditional size/linearSmooth; nothing saved")
        lin = _re.search(r"<linearSmooth>[^<]*</linearSmooth>", p)
        out.append(f'<image name="bladesWarm{m.group(1).removeprefix("blades")}" extra="true"{m.group(2) or ""}>'
                   f'<origin>0 0</origin><pos>0 0</pos>{size.group(0)}{"".join(paths)}{lin.group(0) if lin else ""}'
                   f'<opacity>0</opacity><zIndex>0.5</zIndex></image>')
    return out


def render_list(i, names, fullnames):
    n = len(names)
    th = names[i]
    rgb = colour_for(th)
    os.makedirs(f"{OUT}/list", exist_ok=True)
    sheet, cover, glasses, bare = page_sheet(th, rgb, fullnames[i])
    glass, glass_nl, seps, ink = glasses or (None, None, None, None)
    sheet.save(f"{OUT}/list/{th}.png", optimize=True)
    bare.save(f"{OUT}/list/{th}-bare.png", optimize=True)
    cover.save(f"{OUT}/list/{th}-cover.png", optimize=True)
    mb = MEDIA_BOX
    under = Image.open(f"{OUT}/_silver.png").convert("RGBA").resize((mb[2] - mb[0], 1080)).crop((0, mb[1], mb[2] - mb[0], mb[3]))
    under.alpha_composite(sheet.crop((mb[0] - PAGE_X0, mb[1], mb[2] - PAGE_X0, mb[3])))
    under.save(f"{OUT}/list/{th}-media.png", optimize=True)
    tab = Image.new("RGBA", (TPL1.size[0], 1080), (0, 0, 0, 0))
    if REAL is not None:
        tab.alpha_composite(real_image(real_active(th)).crop((A, 0, A + TPL1.size[0], 1080)))
    else:
        tab.alpha_composite(bottom_tint(blade(th), rgb))
    tab.save(f"{OUT}/list/{th}-tab.png", optimize=True)
    prev = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    if REAL is not None:
        act = real_active(th)
        win = real_window(act, A)
        prev = real_image(real_over(real_left(i, names, rgb), act * (1 - win)) * (1 - win))
    else:
        for k in range(LEFT, 0, -1):
            x, b = A - k * STEP, bottom_tint(blade(names[(i - k) % n], active=False), rgb)
            if x < 0:
                b, x = b.crop((-x, 0, b.width, b.height)), 0
            prev.alpha_composite(b, (x, 0))
        pa = np.asarray(prev, np.float32).copy()
        ta = np.asarray(tab.getchannel("A"), np.float32) / 255
        pa[:, A:A + ta.shape[1], 3] *= (1 - ta[:, :max(0, min(ta.shape[1], 1920 - A))])
        prev = Image.fromarray(np.round(pa).astype(np.uint8), "RGBA")
    prev.crop((0, 0, PREV_W, 1080)).save(f"{OUT}/list/{th}-prev.png", optimize=True)
    right = page_right_edge()
    back = np.asarray(bottom_tint(silver_backdrop(np.zeros(1080, int), np.full(1080, 1920)), rgb,
                                  BACKDROP_LIGHT), np.float32).copy()
    xs = np.arange(1920, dtype=np.float32)[None, :]
    trim_f, groove_f = ST["edge_trim"]
    acc_k = np.zeros((1080, 1920), np.float32)
    acc_a = np.zeros((1080, 1920), np.float32)
    for sub in (-0.375, -0.125, 0.125, 0.375):
        dd = xs + sub - right[:, None]
        inside = dd >= 0
        tu = np.clip(dd / TRIM_W, 0, 1)
        k = np.where(dd < TRIM_W, trim_f * (0.90 + 0.10 * np.sin(np.pi * tu)),
                     np.where(dd < TRIM_W + GROOVE_W, groove_f,
                              1 - (1 - groove_f) * 0.5 * np.clip(1 - (dd - TRIM_W - GROOVE_W) / 3, 0, 1)))
        acc_k += np.where(inside, k, 0)
        acc_a += inside
    cov = acc_a / 4
    kk = np.where(cov > 0, acc_k / np.maximum(acc_a, 1), 1)
    back[..., :3] = np.clip(back[..., :3] * kk[..., None], 0, 255)
    back[..., 3] = 255 * cov
    if REAL is not None:
        back[..., :3] = dither(np.clip(silver_rows()[:, None, :] * kk[..., None], 0, 255))
    Image.fromarray(np.round(back).astype(np.uint8), "RGBA").crop((EDGE_X, 0, 1920, 1080)).save(f"{OUT}/list/{th}-edge.png", optimize=True)
    _f, _l = blade_edges()
    lb = bottom_tint(silver_backdrop(np.zeros(1080, int), A + _f + 4), rgb, BACKDROP_LIGHT)
    if REAL is not None:
        act_l = real_active(th)
        act_l[:, A:] = 0
        arr = real_over(list_left(rgb, A + _f + 4), act_l)
        lb = np.asarray(real_image(arr)).copy()
        full = arr[..., 3] > 0.999
        lb[full, :3] = dither(np.clip(arr[..., :3] * 255, 0, 255))[full]
        lb = Image.fromarray(lb, "RGBA")
    lb.crop((0, 0, A + TPL1.size[0], 1080)).save(f"{OUT}/list/{th}-left.png", optimize=True)
    top = lb.copy()
    top.alpha_composite(tab, (A, 0))
    ta_ = np.asarray(top, np.float32).copy()
    xs_ = np.arange(1920)[None, :]
    ta_[..., 3] = np.where(xs_ < (A + _f)[:, None], ta_[..., 3], 0)
    Image.fromarray(ta_.astype(np.uint8), "RGBA").crop((0, 0, A + TPL1.size[0], 1080)).save(
        f"{OUT}/list/{th}-lefttop.png", optimize=True)
    glow_bar(LIST_X1 - LIST_X0 - 12, ROW_H, glow_floor(rgb)).save(f"{OUT}/list/{th}-bar.png", optimize=True)
    sw = glass is not None
    if sw:
        _f, _l = blade_edges()

        def rest_layer(g):
            base = np.zeros((1080, 1920, 4), np.uint8)
            base[..., :3] = np.round(np.clip(silver_rows(), 0, 255)).astype(np.uint8)[:, None, :]
            base[..., 3] = np.where(np.arange(1920)[None, :] < (A + _f + 4)[:, None], 255, 0)
            base = Image.fromarray(base, "RGBA")
            base.alpha_composite(g)
            g = base
            lbc = lb.crop((0, 0, A + TPL1.size[0], 1080))
            g.alpha_composite(lbc)
            g.alpha_composite(tab, (A, 0))
            over = np.zeros((1080, 1920), bool)
            over[:, :lbc.width] |= np.asarray(lbc)[..., 3] > 0
            tw = min(tab.width, 1920 - A)
            over[:, A:A + tw] |= np.asarray(tab)[:, :tw, 3] > 0
            if REAL is not None:
                g1, _gref, alpha = BG_LIST[th]
                pre = np.asarray(g).copy()
                g = bg_glass(g, *REAL_PARTS[th], glass_weight(real_window(real_active(th), A)),
                             alpha, bg_mean()[..., None] * g1)
                over |= (np.asarray(g) != pre).any(axis=-1)
            return g.crop((0, 0, PAGE_X1, 1080)), over
        t_old, _ = rest_layer(glass)
        _t, over = rest_layer(glass_nl)
        sa = np.asarray(seps)
        under, free = sa.copy(), sa.copy()
        under[~over] = 0
        free[over] = 0
        page_g = glass_nl.copy()
        page_g.alpha_composite(Image.fromarray(under, "RGBA"))
        t, _ = rest_layer(page_g)
        lines = Image.fromarray(free, "RGBA")
        lbox = lines.getchannel("A").getbbox()
        stubs = Image.fromarray(under, "RGBA")
        sbox = stubs.getchannel("A").getbbox()
        kbox = ink.getchannel("A").getbbox()
        sim = t.copy()
        sim.alpha_composite(lines.crop((0, 0, PAGE_X1, 1080)))
        sim.alpha_composite(ink.crop((0, 0, PAGE_X1, 1080)))
        dt = np.abs(np.asarray(sim, int) - np.asarray(t_old, int)).max(axis=-1)
        ov = over[:, :PAGE_X1]
        miss, near = int(np.where(ov, 0, dt).max()), int(np.where(ov, dt, 0).max())
        print(f"{th:16s} list ink: {miss} levels off the whole page, {near} by the tab")
        if lbox is None or sbox is None or kbox is None or miss > 1 or near > INK_MISS:
            raise SystemExit(f"{th}: the row lines and ink over -t miss the whole page by {miss} levels ({near} by the tab; "
                             f"lines {lbox}, stubs {sbox}, ink {kbox}); nothing saved")
        cov = np.asarray(sheet, np.float32)[..., 3:4] / 255
        sil = np.asarray(Image.open(f"{OUT}/_silver.png").convert("RGB"), np.float32)[:, :1, :] / 255

        def see_through(g):
            pg = np.asarray(g.crop((PAGE_X0, 0, PAGE_X1, 1080)), np.float32) / 255
            pa = np.clip(1 - cov + pg[..., 3:4], 0, 1)
            prgb = (pg[..., 3:4] * pg[..., :3] + (1 - cov) * sil) / np.maximum(pa, 1e-6)
            return Image.fromarray(np.round(np.clip(np.dstack([prgb, pa]), 0, 1) * 255).astype(np.uint8), "RGBA")
        pg_img = see_through(glass_nl)
        sim = pg_img.copy()
        for layer in (stubs, lines, ink):
            sim.alpha_composite(layer.crop((PAGE_X0, 0, PAGE_X1, 1080)))
        miss = int(np.abs(np.asarray(sim, int) - np.asarray(see_through(glass), int)).max())
        if miss > 1:
            raise SystemExit(f"{th}: the row lines, stubs and ink over -pg miss the whole page by {miss} levels; nothing saved")
        pg_img.save(f"{OUT}/list/{th}-pg.png", optimize=True)
        t.save(f"{OUT}/list/{th}-t.png", optimize=True)
        lines.crop(lbox).save(f"{OUT}/list/{th}-lines.png", optimize=True)
        stubs.crop(sbox).save(f"{OUT}/list/{th}-stubs.png", optimize=True)
        ink.crop(kbox).save(f"{OUT}/list/{th}-ink.png", optimize=True)
        LIST_INK[th] = kbox
        ROW_LINES[th] = lbox
        ROW_STUBS[th] = sbox

    band, box, text, dim, btext, bdim = page_cols(rgb)
    I = ''
    X = lambda px: "%.5f" % (px / 1920)
    Y = lambda px: "%.5f" % (px / 1080)
    D = f"${{themePath}}/_inc/{OUTNAME}/list"
    font = f"<fontPath{I}>${{themePath}}/_inc/fonts/{FONT_XML}</fontPath>"
    fade = f'<storyboard{I}>{PAGE_IN}</storyboard>'
    def img(name, path, x0, w, z, sb=""):
        return (f'<image name="{name}" extra="true"{I}><origin>0 0</origin><pos>{X(x0)} 0</pos>'
                f'<size>{X(w)} 1</size><path>{path}</path><zIndex>{z}</zIndex>{sb}</image>')
    def txt(tag, name, x0, cy, x1, h, fs, col, align="left"):
        return (f'<{tag} name="{name}"><pos{I}>{X(x0)} {Y(cy - h / 2)}</pos><size{I}>{X(x1 - x0)} {Y(h)}</size>'
                f'<color{I}>{hexc(col)}</color>{font}<fontSize{I}>{fs / 1080:.4f}</fontSize>'
                f'<alignment{I}>{align}</alignment><visible{I}>true</visible>{fade}</{tag}>')
    pw = PAGE_X1 - PAGE_X0
    parts = [
        f'<image name="background"><path{I}>${{themePath}}/_inc/{OUTNAME}/_silver.png</path>'
        f'<zIndex{I}>1</zIndex></image>',
        f'<image name="image"><visible{I}>false</visible></image>',
        f'<image name="avatar"><visible{I}>false</visible></image>',
        f'<webimage name="gamerpic"><visible{I}>false</visible></webimage>',
        f'<text name="username"><visible{I}>false</visible></text>',
    ]
    op = lambda a, b, begin, dur: f'<animation property="opacity" from="{a}" to="{b}" begin="{begin}" duration="{dur}"/>'
    SW = 'ifSubset="ripple:swirl"'

    def sw_off(also=""):
        return f'<storyboard {SW}>{also}{op(1, 1, 0, 1)}{op(0, 0, frame_ms(LIST_SW_AT), SWAP_MS)}</storyboard>' if sw else ""
    widen = f'<animation property="w" from="{page_open_zoom() * pw / 1920:.5f}" to="{pw / 1920:.5f}" duration="{OPEN_MS}" mode="EaseInOut"/>'
    parts.append(f'<image name="bladesPage" extra="true"{I}><origin>{PAGE_PIV} 0</origin>'
                 f'<pos>{X(PAGE_X0 + PAGE_PIV * pw)} 0</pos><size>{X(pw)} 1</size>'
                 f'<path>{D}/{th}.png</path>' + (f'<path ifSubset="ripple:swirl">{D}/{th}-pg.png</path>' if sw else '') +
                 f'<zIndex>2</zIndex>'
                 f'<storyboard>{widen}</storyboard>{sw_off(widen)}</image>')
    if sw:
        parts.append(f'<image name="bladesPageGlass" extra="true" ifSubset="ripple:swirl"><origin>0 0</origin>'
                     f'<pos>0 0</pos><size>{X(PAGE_X1)} 1</size><path>{D}/{th}-t.png</path><opacity>0</opacity><zIndex>1.9</zIndex>'
                     f'<storyboard>{op(0, 0, 0, 1)}{op(1, 1, frame_ms(LIST_SW_AT), SWAP_MS)}</storyboard></image>')
        lx0, ly0, lx1, ly1 = ROW_LINES[th]
        u0, u1 = (lx0 - PAGE_X0) / pw, (lx1 - PAGE_X0) / pw
        lwiden = (f'<animation property="w" from="{page_open_zoom() * pw * (u1 - u0) / 1920:.6f}" to="{pw * (u1 - u0) / 1920:.6f}" '
                  f'duration="{OPEN_MS}" mode="EaseInOut"/>')
        parts.append(f'<image name="bladesRowLines" extra="true" ifSubset="ripple:swirl">'
                     f'<origin>{(PAGE_PIV - u0) / (u1 - u0):.6f} 0</origin><pos>{X(PAGE_X0 + PAGE_PIV * pw)} {Y(ly0)}</pos>'
                     f'<size>{pw * (u1 - u0) / 1920:.6f} {Y(ly1 - ly0)}</size><path>{D}/{th}-lines.png</path>'
                     f'<zIndex>2.05</zIndex><storyboard>{lwiden}</storyboard></image>')
        sx0, sy0, sx1, sy1 = ROW_STUBS[th]
        v0, v1 = (sx0 - PAGE_X0) / pw, (sx1 - PAGE_X0) / pw
        swiden = (f'<animation property="w" from="{page_open_zoom() * pw * (v1 - v0) / 1920:.6f}" to="{pw * (v1 - v0) / 1920:.6f}" '
                  f'duration="{OPEN_MS}" mode="EaseInOut"/>')
        parts.append(f'<image name="bladesRowStubs" extra="true" ifSubset="ripple:swirl">'
                     f'<origin>{(PAGE_PIV - v0) / (v1 - v0):.6f} 0</origin><pos>{X(PAGE_X0 + PAGE_PIV * pw)} {Y(sy0)}</pos>'
                     f'<size>{pw * (v1 - v0) / 1920:.6f} {Y(sy1 - sy0)}</size><path>{D}/{th}-stubs.png</path>'
                     f'<zIndex>2.05</zIndex><storyboard>{swiden}{op(1, 1, 0, 1)}{op(0, 0, frame_ms(LIST_SW_AT), SWAP_MS)}'
                     f'</storyboard></image>')
        kx0, ky0, kx1, ky1 = LIST_INK[th]
        parts.append(f'<image name="bladesInk" extra="true" ifSubset="ripple:swirl"><origin>0 0</origin>'
                     f'<pos>{X(kx0)} {Y(ky0)}</pos><size>{X(kx1 - kx0)} {Y(ky1 - ky0)}</size><path>{D}/{th}-ink.png</path>'
                     f'<zIndex>2.06</zIndex><storyboard>{PAGE_IN}</storyboard></image>')
        parts += bg_elements(BG_LIST[th][:2])
    parts.append(spread_element("bladesRipple", *RIPPLE_LIST, "${themePath}/_inc/ripple/spread-list.png", 5.44,
                                (I, 'ifSubset="ripple:change"'), 0.6, 1000))
    loop_if = 'ifSubset="ripple:continuous"'
    parts += loop_elements("bladesRippleLoop", LOOP_LIST_BOX, RIPPLE_LIST[1], "${themePath}/_inc/ripple/loop-list.png",
                           5.45, (loop_if, loop_if) if sw else (I, 'ifSubset="ripple:continuous|swirl"'))
    mbx0, mby0, mbx1, mby1 = MEDIA_BOX
    parts.append(f'<image name="bladesMediaBox" extra="true"{I}><origin>0 0</origin><pos>{X(mbx0)} {Y(mby0)}</pos>'
                 f'<size>{X(mbx1 - mbx0)} {Y(mby1 - mby0)}</size><path>{D}/{th}-media.png</path><zIndex>5.5</zIndex>'
                 + (f'<visible {SW}>false</visible>' if sw else "") + f'<storyboard>{PAGE_IN}</storyboard></image>')
    cx0, cy0, cx1, cy1 = LIST_COVER
    parts.append(f'<image name="bladesListCover" extra="true"{I}><origin>0 0</origin><pos>{X(cx0)} {Y(cy0)}</pos>'
                 f'<size>{X(cx1 - cx0)} {Y(cy1 - cy0)}</size><path>{D}/{th}-cover.png</path><zIndex>30.5</zIndex>'
                 f'<opacity>0</opacity><storyboard>{COVER_OUT}</storyboard></image>')
    parts.append(img("bladesEdge", f"{D}/{th}-edge.png", EDGE_X, 1920 - EDGE_X, 5.6))
    parts.append(img("bladesLeftBg", f"{D}/{th}-left.png", 0, A + TPL1.size[0], 3, sw_off()))
    parts.append(img("bladesLeftTop", f"{D}/{th}-lefttop.png", 0, A + TPL1.size[0], 5.6))
    parts.append(img("bladesPrev", f"{D}/{th}-prev.png", 0, PREV_W, 5.7,
                     f'<storyboard>{open_slide("x", 0, -(PREV_W + 20) / 1920)}</storyboard>'))
    parts.append(img("bladesTab", f"{D}/{th}-tab.png", A, TPL1.size[0], 5, sw_off()))
    parts.append(img("bladesRight", f"${{themePath}}/_inc/{OUTNAME}/{th}-r.png", RIGHT_X0, 1920 - RIGHT_X0, 6,
                     f'<storyboard>{open_slide("x", RIGHT_X0 / 1920, (1920 + 20) / 1920)}</storyboard>'))
    parts += [
        f'<textlist name="gamelist"><pos{I}>{X(LIST_X0 + 6)} {Y(LIST_Y0)}</pos>'
        f'<size{I}>{X(LIST_X1 - LIST_X0 - 12)} {Y(LIST_ROWS * ROW_H)}</size>{font}'
        f'<fontSize{I}>{LIST_FONT / 1080:.6f}</fontSize><lineSpacing{I}>{LIST_LINE:.4f}</lineSpacing>'
        f'<lines{I}>{LIST_ROWS}</lines>'
        f'<forceUppercase{I}>0</forceUppercase><alignment{I}>left</alignment>'
        f'<horizontalMargin{I}>0.0120</horizontalMargin>'
        f'<selectorImagePath{I}>{D}/{th}-bar.png</selectorImagePath>'
        f'<selectorColor{I}>FFFFFFFF</selectorColor><selectorHeight{I}>{ROW_H / 1080:.6f}</selectorHeight>'
        f'<primaryColor{I}>{hexc(text)}</primaryColor><secondaryColor{I}>{hexc(dim)}</secondaryColor>'
        f'<selectedColor{I}>14181C</selectedColor><zIndex{I}>30</zIndex></textlist>',
        txt("text", "md_playcount", R_COL0 + 104 + 150, 290, R_COL0 + 104 + 250, 30, 22, text),
        txt("text", "md_gametime", R_COL0 + 380 + 125, 290, R_COL1 - 16, 30, 22, text),
        f'<image name="md_image"><visible{I}>false</visible></image>',
        (f'<video name="md_video"><origin{I}>0.5 0.5</origin>'
         f'<pos{I}>{X((MEDIA_IN[0] + MEDIA_IN[2]) / 2)} {Y((MEDIA_IN[1] + MEDIA_IN[3]) / 2)}</pos>'
         f'<size{I}>{X(MEDIA_IN[2] - MEDIA_IN[0])} {Y(MEDIA_IN[3] - MEDIA_IN[1])}</size><zIndex{I}>31</zIndex>'
         f'<showSnapshotDelay{I}>false</showSnapshotDelay>'
         f'<effect{I}>none</effect></video>'),
    ]
    parts.append(f'<image name="bladesShot" extra="true"{I}><origin>0 0</origin><pos>{X(MEDIA_IN[0])} {Y(MEDIA_IN[1])}</pos>'
                 f'<size>{X(MEDIA_IN[2] - MEDIA_IN[0])} {Y(MEDIA_IN[3] - MEDIA_IN[1])}</size>'
                 f'<path>exists({{game:video}}) ? {{game:image}} : ""</path>'
                 f'<autoFade>false</autoFade><linearSmooth>true</linearSmooth><zIndex>30.9</zIndex>'
                 f'<storyboard>{PAGE_IN}</storyboard></image>')
    kx0, ky0, kx1, ky1 = COVER_BOX
    def cover(name, d, z, color=""):
        return (f'<image name="{name}" extra="true" ifSubset="gamecover:video"><origin>0 0</origin>'
                f'<pos>{X(kx0 + d)} {Y(ky0 + d)}</pos><maxSize>{X(kx1 - kx0)} {Y(ky1 - ky0)}</maxSize>'
                f'<horizontalAlignment>right</horizontalAlignment><verticalAlignment>bottom</verticalAlignment>'
                f'<path>{{game:thumbnail}}</path>'
                f'<visible>exists({{game:video}}) || ({{game:image}} != "" &amp;&amp; {{game:image}} != {{game:thumbnail}})</visible>'
                f'{color}'
                f'<shared>true</shared><autoFade>false</autoFade><linearSmooth>true</linearSmooth>'
                f'<zIndex>{z}</zIndex><storyboard>{PAGE_IN}</storyboard></image>')
    for k, (d, a) in enumerate(COVER_SHADOW):
        parts.append(cover(f"bladesCoverShadow{k}", d, 31.3 - 0.1 * k, f"<color>000000{round(a * 255):02X}</color>"))
    parts.append(cover("bladesCover", 0, 31.5))
    parts += [
        (f'<rating name="md_rating"><pos{I}>{X(META_COLS[0][1])} {Y(META_ROWS[2] - 13)}</pos>'
         f'<size{I}>{X(150)} {Y(26)}</size><visible{I}>true</visible><zIndex{I}>30</zIndex>{fade}</rating>'),
        f'<text name="md_description"><visible{I}>false</visible></text>',
        f'<text name="md_publisher"><visible{I}>false</visible></text>',
    ]
    for nm in ("releasedate", "developer", "publisher", "genre", "players", "playcount", "gametime", "lastplayed"):
        parts.append(f'<text name="md_lbl_{nm}"><visible{I}>false</visible></text>')
    for name, tag, c, rr in (("md_releasedate", "datetime", 0, 0), ("md_developer", "text", 0, 1),
                             ("md_genre", "text", 1, 0), ("md_players", "text", 1, 1), ("md_lastplayed", "datetime", 1, 2)):
        _lx, vx0, vx1 = META_COLS[c]
        parts.append(txt(tag, name, vx0, META_ROWS[rr], vx1, 28, 21, btext))
    if os.path.exists(f"{SOUNDS}/open.wav"):
        sp = "${themePath}/_inc/sounds"
        parts[0] = parts[0].replace("</image>", f'<storyboard{I}><sound path="{sp}/open.wav"/></storyboard></image>')
        gi = next(k for k, v in enumerate(parts) if v.startswith('<textlist name="gamelist"'))
        parts[gi] = parts[gi].replace("</textlist>", f"<scrollSound{I}>{sp}/move.wav</scrollSound></textlist>")
        for name, wav in (("launch", "select"), ("menuOpen", "menu")):
            parts.append(f'<sound name="{name}"><path{I}>{sp}/{wav}.wav</path></sound>')
    warm = warm_twins(parts) + [f'<image name="bladesWarmSelector" extra="true"{I}><origin>0 0</origin><pos>0 0</pos>'
                                f'<size>1 1</size><path>{D}/{th}-bar.png</path><opacity>0</opacity><zIndex>0.5</zIndex>'
                                '</image>']
    with open(f"{OUT}/list/{th}.xml", "w") as f:
        f.write(f"<!-- generated by blades.py: {th} game list, a Blades sub-page -->\n"
                "<theme>\n<formatVersion>7</formatVersion>\n<view name=\"detailed\">\n"
                + "\n".join(parts) + "\n</view>\n<view name=\"system\">\n" + "\n".join(warm) + "\n</view>\n"
                + "</theme>\n")


SOUNDS = f"{T}/_inc/sounds"


def switch_sound(i, theme):
    src = f"{SOUNDS}/blade_{i % 4 + 1}.wav"
    if not os.path.exists(src):
        return
    os.makedirs(f"{OUT}/snd", exist_ok=True)
    with open(src, "rb") as f, open(f"{OUT}/snd/{theme}.wav", "wb") as g:
        g.write(f.read())


GUIDE = {
    "silver": dict(body=((200, 200, 197), (172, 172, 169)), cap=(118, 119, 115), tab=(184, 184, 181),
                   ridge=(96, 96, 94), outline=(62, 62, 60), title=(246, 246, 241), text=(34, 34, 32),
                   sep=(236, 236, 232, 170), sel=((255, 255, 255, 220), (255, 255, 255, 36)),
                   group=(78, 78, 76), groupbg=(255, 255, 255, 40), footer=(92, 92, 90), selected=(20, 20, 18)),
    "gold": dict(body=((250, 212, 76), (226, 176, 40)), cap=(170, 132, 20), tab=(236, 196, 84),
                 ridge=(128, 98, 22), outline=(70, 67, 47), title=(246, 245, 217), text=(44, 44, 32),
                 sep=(255, 250, 212, 170), sel=((250, 250, 212, 235), (255, 255, 215, 40)),
                 group=(98, 76, 14), groupbg=(255, 250, 220, 50), footer=(112, 88, 24), selected=(30, 30, 20)),
    "charcoal": dict(body=((70, 70, 70), (50, 50, 50)), cap=(28, 28, 28), tab=(80, 80, 80),
                     ridge=(18, 18, 18), outline=(10, 10, 10), title=(236, 236, 231), text=(222, 222, 218),
                     sep=(255, 255, 255, 38), sel=((255, 255, 255, 72), (255, 255, 255, 10)),
                     group=(168, 168, 164), groupbg=(0, 0, 0, 56), footer=(150, 150, 146), selected=(255, 255, 255)),
}
GUIDE_CORNER = (64, 40)


FA6 = "/usr/share/xemu/data/font_awesome_6_1_1_solid.otf"
MENU_ICONS = {
    "iconGames": 0xf51f, "iconControllers": 0xf11b, "iconUI": 0xe163, "iconAdvanced": 0xf5fd,
    "iconSound": 0xf028, "iconNetwork": 0xf1eb, "iconScraper": 0xf03e, "iconUpdates": 0xf0ed,
    "iconSystem": 0xf013, "iconQuit": 0xf011,
    "iconKodi": 0xf008, "iconRetroachievements": 0xf091, "iconNetplay": 0xf0c0, "iconRestart": 0xf2f9,
    "iconShutdown": 0xf011, "iconFastShutdown": 0xf0e7, "iconPlanemode": 0xf072, "iconManual": 0xf02d,
}


def menu_icon(code, px=96, fill=0.96):
    f = ImageFont.truetype(FA6, 256)
    x0, y0, x1, y1 = f.getbbox(chr(code))
    glyph = Image.new("L", (x1 - x0 + 8, y1 - y0 + 8), 0)
    ImageDraw.Draw(glyph).text((4 - x0, 4 - y0), chr(code), font=f, fill=255)
    glyph = glyph.crop(glyph.getbbox())
    k = px * fill / max(glyph.size)
    glyph = glyph.resize((max(1, round(glyph.width * k)), max(1, round(glyph.height * k))), Image.LANCZOS)
    out = Image.new("RGBA", (px, px), (255, 255, 255, 0))
    out.paste(Image.new("RGBA", glyph.size, (255, 255, 255, 255)), ((px - glyph.width) // 2, (px - glyph.height) // 2), glyph)
    return out


def rgba_hex(c):
    return "".join(f"{v:02X}" for v in (tuple(c) + (255,))[:4])


def guide_frame(g):
    cx, cy = GUIDE_CORNER
    W, H, Q = 2 * cx + 32, 2 * cy + 48, 4
    bx0, by0, bx1, by1 = cx - 16, cy - 16, W - (cx - 16), H - (cy - 16)
    ys, xs = np.mgrid[0:H * Q, 0:W * Q].astype(np.float32) / Q
    top, bot = (np.array(c, np.float32) for c in g["body"])
    t = np.clip((ys - cy) / (H - 2 * cy), 0, 1)[..., None]
    body = top + (bot - top) * t
    body *= (1.03 - 0.06 * np.clip((xs - bx0) / (bx1 - bx0), 0, 1))[..., None]
    body = np.where(((xs >= bx0 - 2) & (xs < bx0))[..., None], body * 1.10, body)
    img = body
    cap = np.array(g["cap"], np.float32)
    img = np.where((ys < by0)[..., None], cap, img)
    img = np.where((ys >= by1)[..., None], cap, img)
    img = np.where(((ys >= by1) & (ys < by1 + 1))[..., None], np.array(g["sep"][:3], np.float32), img)
    u = np.clip((xs - (bx1 + 4)) / 36, 0, 1)
    tab = np.array(g["tab"], np.float32) * (0.94 + 0.16 * np.exp(-((u - 0.35) / 0.16) ** 2))[..., None]
    img = np.where((xs >= bx1 + 4)[..., None], tab, img)
    img = np.where(((xs >= bx1 + 2) & (xs < bx1 + 4))[..., None], np.array(g["ridge"], np.float32), img)
    rgb = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8), "RGB")
    out = Image.new("RGBA", (W * Q, H * Q), (0, 0, 0, 0))
    shadow = Image.new("L", out.size, 0)
    ImageDraw.Draw(shadow).rounded_rectangle((42 * Q, (by0 - 6) * Q, (bx1 + 42) * Q, (by1 + 22) * Q), 14 * Q, fill=90)
    out.putalpha(shadow.filter(ImageFilter.GaussianBlur(3 * Q)))
    edge = Image.new("L", out.size, 0)
    ImageDraw.Draw(edge).rounded_rectangle((44 * Q, (by0 - 4) * Q, (bx1 + 42) * Q, (by1 + 18) * Q - 1), 12 * Q, fill=255)
    out.paste(Image.new("RGBA", out.size, tuple(g["outline"]) + (255,)), (0, 0), edge)
    inner = Image.new("L", out.size, 0)
    ImageDraw.Draw(inner).rounded_rectangle((46 * Q, (by0 - 2) * Q, (bx1 + 40) * Q, (by1 + 16) * Q - 1), 10 * Q, fill=255)
    out.paste(rgb.convert("RGBA"), (0, 0), inner)
    return out.convert("RGBa").resize((W, H), Image.LANCZOS).convert("RGBA")


def guide_button(filled):
    Q, W = 4, 64
    out = Image.new("RGBA", (W * Q, W * Q), (0, 0, 0, 0))
    d = ImageDraw.Draw(out)
    box = (2 * Q, 2 * Q, (W - 2) * Q - 1, (W - 2) * Q - 1)
    if filled:
        grad = Image.new("L", out.size)
        grad.putdata([round(255 - 30 * (y / (W * Q))) for y in range(W * Q) for _ in range(W * Q)])
        m = Image.new("L", out.size, 0)
        ImageDraw.Draw(m).rounded_rectangle(box, 14 * Q, fill=255)
        out.paste(Image.merge("RGBA", (grad, grad, grad, grad.point(lambda v: 255))), (0, 0), m)
        d.rounded_rectangle(box, 14 * Q, outline=(205, 205, 205, 255), width=2 * Q)
    else:
        d.rounded_rectangle(box, 14 * Q, outline=(255, 255, 255, 235), width=2 * Q)
    return out.convert("RGBa").resize((W, W), Image.LANCZOS).convert("RGBA")


def guide_menu_xml(g, alt=None, alt_if="bladestheme:carbon"):
    def prop(tag, key, fmt=rgba_hex):
        s = f"<{tag}>{fmt(g[key])}</{tag}>"
        if alt is not None and alt[key] != g[key]:
            s += f'<{tag} ifSubset="{alt_if}">{fmt(alt[key])}</{tag}>'
        return s
    name = lambda c: [k for k, v in GUIDE.items() if v is c][0]
    frame = f"<path>./frame-{name(g)}.png</path>"
    if alt is not None:
        frame += f'<path ifSubset="{alt_if}">./frame-{name(alt)}.png</path>'
    F = f"<fontPath>./../fonts/{FONT_XML}</fontPath>"
    sel0 = lambda c: rgba_hex(c[0])
    sel1 = lambda c: rgba_hex(c[1])
    return f"""   <view name="menu">
      <menuBackground name="menubg">
         {frame}
         <fadePath>./fade.png</fadePath>
         <color>FFFFFFFF</color><centerColor>FFFFFFFF</centerColor>
         <cornerSize>{GUIDE_CORNER[0]} {GUIDE_CORNER[1]}</cornerSize>
         {prop("scrollbarColor", "text", lambda c: rgba_hex(c)[:6] + "70")}<scrollbarSize>0.003</scrollbarSize><scrollbarAlignment>innerright</scrollbarAlignment>
      </menuBackground>
      <menuText name="menutitle">{F}<fontSize>0.030</fontSize>
         {prop("color", "title")}{prop("selectorColor", "cap")}</menuText>
      <menuText name="menutext">{F}<fontSize>0.027</fontSize>
         {prop("color", "text")}{prop("selectedColor", "selected")}{prop("separatorColor", "sep")}
         {prop("selectorColor", "sel", sel0)}{prop("selectorColorEnd", "sel", sel1)}</menuText>
      <menuText name="menufooter">{F}<fontSize>0.019</fontSize>{prop("color", "footer")}</menuText>
      <menuTextSmall name="menutextsmall">{F}<fontSize>0.021</fontSize>{prop("color", "footer")}</menuTextSmall>
      <menuGroup name="menugroup">{F}<fontSize>0.021</fontSize>
         {prop("color", "group")}{prop("backgroundColor", "groupbg")}{prop("separatorColor", "sep")}</menuGroup>
      <menuGrid name="menugrid">{prop("separatorColor", "sep")}</menuGrid>
      <menuButton name="menubutton"><path>./button.png</path><filledPath>./button-filled.png</filledPath>
         <cornerSize>16 16</cornerSize></menuButton>
      <menuIcons name="menuicons">{"".join(f"<{n}>./icons/{n}.png</{n}>" for n in MENU_ICONS) if os.path.exists(FA6) else ""}</menuIcons>
   </view>
"""


def render_guide():
    out = f"{T}/_inc/guide"
    os.makedirs(out, exist_ok=True)
    head = "<!-- ES menus as a side panel ({}); made by blades.py, do not edit -->\n<theme>\n   <formatVersion>7</formatVersion>\n"
    for name, g in GUIDE.items():
        guide_frame(g).save(f"{out}/frame-{name}.png", optimize=True)
        with open(f"{out}/guide-{name}.xml", "w") as f:
            f.write(head.format(name) + guide_menu_xml(g) + "</theme>\n")
    with open(f"{out}/guide-match.xml", "w") as f:
        f.write(head.format("match: silver, charcoal with Carbon")
                + guide_menu_xml(GUIDE["silver"], alt=GUIDE["charcoal"]) + "</theme>\n")
    guide_button(False).save(f"{out}/button.png")
    guide_button(True).save(f"{out}/button-filled.png")
    Image.new("RGBA", (16, 16), (0, 0, 0, 176)).save(f"{out}/fade.png")
    if os.path.exists(FA6):
        os.makedirs(f"{out}/icons", exist_ok=True)
        for n, code in MENU_ICONS.items():
            menu_icon(code).save(f"{out}/icons/{n}.png", optimize=True)


COLLECTIONS = set()
SYS_STATS = {}
SYS_THEME = {}
SYS_GAMES = {}
ART_MEDIA = ("marquee", "fanart", "image")


LAUNCH = f"{T}/_inc/launch"
PAD_VB_W = 749.62
PAD_AT = {"Y": (589.0, 93.4), "B": (643.7, 148.1), "A": (589.0, 202.8), "X": (534.3, 148.1), "guide": (376.9, 152.4),
          "start": (459.8, 152.2), "dpad": (263.6, 266.8), "LB": (190, 38)}
DPAD_ARM = 46
DPAD_RING = 60.5
FACE = {"A": (92, 170, 45), "B": (205, 40, 40), "X": (40, 110, 215), "Y": (240, 185, 20)}
LAUNCH_INK, LAUNCH_SH, LAUNCH_DIM = (244, 244, 244, 255), (0, 0, 0, 120), (196, 198, 204, 255)
LAUNCH_WARN = (255, 186, 64, 255)


def launch_pad(w):
    q = 3
    k = w * q / PAD_VB_W
    W_, H_ = round(PAD_VB_W * k), round(520 * k)
    P = lambda *xy: [(x * k, y * k) for x, y in xy]

    def curve(pts, n=24):
        out, m = [], len(pts)
        for i in range(m):
            p0, p1, p2, p3 = (np.array(pts[(i + j) % m], float) for j in (-1, 0, 1, 2))
            for t in np.linspace(0, 1, n, endpoint=False):
                out.append(tuple(0.5 * (2 * p1 + (p2 - p0) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t * t
                                        + (3 * p1 - p0 - 3 * p2 + p3) * t ** 3)))
        return out
    half = [(375, 62), (300, 58), (222, 44), (150, 48), (98, 92), (62, 178), (30, 300), (14, 410), (40, 484), (104, 486),
            (168, 424), (232, 362), (300, 344), (375, 342)]
    body = curve(half + [(PAD_VB_W - x, y) for x, y in half[-2:0:-1]])
    im = Image.new("RGBA", (W_, H_), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    ink, lw = (236, 238, 242, 255), max(2, round(5 * k))
    for x0 in (128, PAD_VB_W - 128 - 128):
        d.rounded_rectangle([c * k for c in (x0, 22, x0 + 128, 62)], 16 * k, fill=(58, 61, 68, 255), outline=ink, width=lw)
    d.polygon(P(*body), fill=(34, 37, 43, 235))
    d.line(P(*body, body[0], body[1]), fill=ink, width=lw, joint="curve")

    def ring(cx, cy, r, fill=(52, 55, 62, 255), width=lw):
        d.ellipse([c * k for c in (cx - r, cy - r, cx + r, cy + r)], fill=fill, outline=ink, width=width)
    for cx, cy in ((160.7, 148.1), (483.0, 266.8)):
        ring(cx, cy, 49)
        ring(cx, cy, 31, (74, 78, 86, 255), max(1, lw // 2))
    cx, cy = PAD_AT["dpad"]
    ring(cx, cy, 58, (44, 47, 53, 255), max(1, lw // 2))
    for box in ((cx - 17, cy - 48, cx + 17, cy + 48), (cx - 48, cy - 17, cx + 48, cy + 17)):
        d.rounded_rectangle([c * k for c in box], 6 * k, fill=(92, 96, 105, 255))
    for b in "ABXY":
        ring(*PAD_AT[b], 25)
    for sx in (PAD_AT["start"][0], 2 * PAD_AT["guide"][0] - PAD_AT["start"][0]):
        ring(sx, PAD_AT["start"][1], 14, (92, 96, 105, 255), max(1, lw // 2))
    gx, gy = PAD_AT["guide"]
    ring(gx, gy, 36, (52, 55, 62, 255))
    d.polygon(P((gx, gy - 19), (gx + 21, gy - 1), (gx + 14, gy - 1), (gx + 14, gy + 17), (gx - 14, gy + 17), (gx - 14, gy - 1),
                (gx - 21, gy - 1)), fill=ink)
    return im.resize((round(W_ / q), round(H_ / q)), Image.LANCZOS)


def glyph_start(d):
    D = d * 4
    im = Image.new("RGBA", (D, D), (0, 0, 0, 0))
    dr = ImageDraw.Draw(im)
    dr.ellipse((4, 4, D - 5, D - 5), fill=(52, 54, 60, 255), outline=(236, 236, 236, 255), width=D // 14)
    dr.polygon([(D * 0.40, D * 0.30), (D * 0.40, D * 0.70), (D * 0.72, D * 0.50)], fill=(244, 244, 244, 255))
    return im.resize((d, d), Image.LANCZOS)


def glyph_bumper(text, w, h):
    q = 4
    im = Image.new("RGBA", (w * q, h * q), (0, 0, 0, 0))
    dr = ImageDraw.Draw(im)
    dr.rounded_rectangle((2, 2, w * q - 3, h * q - 3), h * q // 2, fill=(70, 72, 78, 255),
                         outline=(236, 236, 236, 255), width=q * 2)
    f = ImageFont.truetype(FONT, int(h * q * 0.62))
    l, t, r, b = f.getbbox(text)
    dr.text(((w * q - (r - l)) / 2 - l, (h * q - (b - t)) / 2 - t), text, font=f, fill=(244, 244, 244, 255))
    return im.resize((w, h), Image.LANCZOS)


def glyph_dpad(d, arms):
    D = d * 4
    im = Image.new("RGBA", (D, D), (0, 0, 0, 0))
    dr = ImageDraw.Draw(im)
    a = D * 0.34
    dark, lit = (70, 72, 78, 255), (244, 244, 244, 255)
    dr.rounded_rectangle(((D - a) / 2, 0, (D + a) / 2, D - 1), D * 0.06, fill=dark)
    dr.rounded_rectangle((0, (D - a) / 2, D - 1, (D + a) / 2), D * 0.06, fill=dark)
    c = D / 2
    tri = {"up": [(c, D * 0.08), (c - a * 0.32, D * 0.30), (c + a * 0.32, D * 0.30)],
           "down": [(c, D * 0.92), (c - a * 0.32, D * 0.70), (c + a * 0.32, D * 0.70)],
           "left": [(D * 0.08, c), (D * 0.30, c - a * 0.32), (D * 0.30, c + a * 0.32)],
           "right": [(D * 0.92, c), (D * 0.70, c - a * 0.32), (D * 0.70, c + a * 0.32)]}
    for arm, pts in tri.items():
        dr.polygon(pts, fill=lit if arm in arms else (120, 122, 128, 255))
    return im.resize((d, d), Image.LANCZOS)


def glyph_guide(d, pad_im, scale):
    gx, gy = PAD_AT["guide"]
    r = 39 * scale
    crop = pad_im.crop((round(gx * scale - r), round(gy * scale - r), round(gx * scale + r), round(gy * scale + r)))
    crop = crop.resize((d, d), Image.LANCZOS)
    m = Image.new("L", (d * 4, d * 4), 0)
    ImageDraw.Draw(m).ellipse((0, 0, d * 4 - 1, d * 4 - 1), fill=255)
    crop.putalpha(Image.fromarray((np.asarray(crop.getchannel("A"), np.float32)
                                   * np.asarray(m.resize((d, d), Image.LANCZOS), np.float32) / 255).astype(np.uint8)))
    im = Image.new("RGBA", (d, d), (0, 0, 0, 0))
    disc = Image.new("RGBA", (d * 4, d * 4), (0, 0, 0, 0))
    ImageDraw.Draw(disc).ellipse((8, 8, d * 4 - 9, d * 4 - 9), fill=(64, 150, 40, 255))
    im.alpha_composite(disc.resize((d, d), Image.LANCZOS))
    im.alpha_composite(crop)
    return im


LAUNCH_COVER_BOX = (1345, 150, 1815, 880)


def render_launch_help():
    W, H = 1920, 1080
    CX = 680
    PW = 570
    s = PW / PAD_VB_W
    pad = launch_pad(PW)
    ox, oy = round(CX - PW / 2), 300

    def at(k):
        vx, vy = PAD_AT[k]
        return (ox + vx * s, oy + vy * s)

    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    aa_rrect(lay, (70, 120, 1850, 1000), 30, fill=(8, 10, 14, 165))
    gx, gy = at("guide")
    gr = 58 * s
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse((gx - gr, gy - gr, gx + gr, gy + gr), fill=(90, 210, 60, 200))
    lay.alpha_composite(glow.filter(ImageFilter.GaussianBlur(14)))
    ImageDraw.Draw(lay).ellipse((gx - 41 * s, gy - 41 * s, gx + 41 * s, gy + 41 * s), fill=(64, 150, 40, 235))
    lay.alpha_composite(pad, (ox, oy))
    d_face = round(52 * s)
    for k in "ABXY":
        x, y = at(k)
        lay.alpha_composite(button(k, FACE[k], d_face), (round(x - d_face / 2), round(y - d_face / 2)))

    d = ImageDraw.Draw(lay)
    f_head, f_row, f_note = font_for_cap(32), font_for_cap(27), font_for_cap(18)
    line_c = (232, 232, 232, 225)

    def text(x, y, s_, font, fill=LAUNCH_INK, anchor="lm"):
        d.text((x + 2, y + 2), s_, font=font, fill=LAUNCH_SH, anchor=anchor)
        d.text((x, y), s_, font=font, fill=fill, anchor=anchor)

    def leader(pts):
        d.line(pts, fill=line_c, width=3, joint="curve")
        x, y = pts[0]
        d.ellipse((x - 5, y - 5, x + 5, y + 5), fill=line_c)

    g = glyph_guide(52, launch_pad(PW * 2), s * 2)
    hw = f_head.getlength("Hold") + 18 + g.width + 18 + f_head.getlength("then press")
    hx, hy = round(CX - hw / 2), 190
    text(hx, hy, "Hold", f_head)
    hx += f_head.getlength("Hold") + 18
    lay.alpha_composite(g, (round(hx), hy - g.height // 2))
    hx += g.width + 18
    text(hx, hy, "then press", f_head)

    RX, LX = ox + PW + 40, ox - 25
    G = 46
    assert RX + G + 14 + f_row.getlength("Batocera menu") < LAUNCH_COVER_BOX[0] - 20, "labels run into the cover"
    assert LX - G - 14 - f_row.getlength("Fast-forward") > 90, "labels run off the panel"

    def right_row(y, glyph, label, sub=None):
        lay.alpha_composite(glyph, (RX, round(y - glyph.height / 2)))
        text(RX + glyph.width + 14, y, label, f_row)
        if sub:
            text(RX + glyph.width + 14, y + 36, sub, f_note, fill=LAUNCH_WARN)

    def left_row(y, glyph, label):
        lay.alpha_composite(glyph, (LX - glyph.width, round(y - glyph.height / 2)))
        text(LX - glyph.width - 14, y, label, f_row, anchor="rm")

    r = d_face / 2
    for k, ry, label, sub in (("Y", 345, "Load state", None), ("B", 415, "Batocera menu", None),
                              ("A", 485, "Emulator menu", None)):
        x, y = at(k)
        leader([(x + r, y), (RX - 44, ry), (RX - 12, ry)])
        right_row(ry, button(k, FACE[k], G), label, sub)
    x, y = at("X"); yx = 590
    leader([(x + r * 0.5, y + r * 0.86), (x + r * 0.5, yx), (RX - 12, yx)])
    right_row(yx, button("X", FACE["X"], G), "Save state")
    x, y = at("start"); yt = 262
    leader([(x, y - 14), (x, yt), (x + 40, yt)])
    lay.alpha_composite(glyph_start(G), (round(x + 50), yt - G // 2))
    text(x + 50 + G + 14, yt, "Quit game", f_row)
    x, y = at("LB"); leader([(x, y), (LX + 12, y)]); left_row(y, glyph_bumper("LB", 70, 37), "Screenshot")
    x, y = at("dpad")
    yu, yd, xr = y - DPAD_ARM * s, y + DPAD_ARM * s, x + DPAD_ARM * s
    leader([(x, yd), (x, yu), (LX + 12, yu)])
    d.ellipse((x - 5, yu - 5, x + 5, yu + 5), fill=line_c)
    left_row(yu, glyph_dpad(G, ("up", "down")), "Save slot")
    xo, y2 = x + DPAD_RING * s + 18, y + DPAD_RING * s + 42
    assert xo < ox + (483.0 - 49.3) * s - 10, "fast-forward leader hits the right stick"
    leader([(xr, y), (xo, y), (xo, y2), (LX + 12, y2)])
    left_row(y2, glyph_dpad(G, ("right",)), "Fast-forward")

    text(W / 2, 925, "Save / load state: RetroArch, Dolphin, PCSX2, PPSSPP, N64 — not with RetroAchievements hardcore",
         f_note, fill=LAUNCH_DIM, anchor="mm")
    text(W / 2, 963, "Xbox, Xbox 360, Wii U: Quit, Batocera menu, Screenshot",
         f_note, fill=LAUNCH_DIM, anchor="mm")
    os.makedirs(LAUNCH, exist_ok=True)
    save_atomic(lay, f"{LAUNCH}/controller-hotkeys.png")
    save_atomic(launch_nocover(), f"{LAUNCH}/nocover.png")
    print("launch     _inc/launch/controller-hotkeys.png, nocover.png")


def launch_nocover():
    W, H, q = 470, 658, 4
    im = Image.new("RGBA", (W * q, H * q), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    r = 18 * q
    d.rounded_rectangle((0, 0, W * q - 1, H * q - 1), r, fill=(34, 37, 44, 240), outline=(96, 102, 114, 255), width=3 * q)
    band = Image.new("RGBA", im.size, (0, 0, 0, 0))
    ImageDraw.Draw(band).rounded_rectangle((0, 0, W * q - 1, H * q - 1), r, fill=(72, 160, 48, 255))
    im.alpha_composite(band.crop((0, 0, W * q, 64 * q)), (0, 0))
    d.line((0, 64 * q, W * q, 64 * q), fill=(40, 96, 28, 255), width=2 * q)
    if os.path.exists(FA6):
        f = ImageFont.truetype(FA6, 150 * q)
        d.text((W * q / 2, H * q * 0.55), "\uf11b", font=f, fill=(120, 126, 138, 255), anchor="mm")
    return im.resize((W, H), Image.LANCZOS)

TOOL_ENTRIES = {"steam"}


def is_tool(name):
    n = (name or "").strip().lower()
    return n in TOOL_ENTRIES or n.startswith("setup_")


def systems():
    with urllib.request.urlopen("http://127.0.0.1:1234/systems", timeout=10) as r:
        d = json.load(r)
    vis = [s for s in d if s.get("visible", True) not in (False, "false")]
    for s in vis:
        st = {k: s.get(k) for k in ("mostPlayedGame", "playedGames", "totalGames", "visibleGames", "favoriteGames")}
        st["lastPlayed"] = None
        st["lastMedia"] = None
        st["lastPath"] = st["mostPath"] = None
        try:
            with urllib.request.urlopen("http://127.0.0.1:1234/systems/" + urllib.request.quote(s["name"]) + "/games",
                                        timeout=20) as r:
                games = [g for g in json.load(r) if not is_tool(g.get("name"))]
            SYS_GAMES[s.get("theme") or s["name"]] = {
                g.get("path"): (g.get("name"), {k: g[k] for k in ART_MEDIA if g.get(k)}) for g in games}
            played = [g for g in games if str(g.get("lastplayed") or "0")[:1] == "2"]
            if played:
                g = max(played, key=lambda g: str(g["lastplayed"]))
                st["lastPlayed"] = g.get("name")
                st["lastMedia"] = {k: g[k] for k in ART_MEDIA if g.get(k)}
                st["lastPath"] = g.get("path")
            num = lambda v: int(v) if str(v).isdigit() else 0
            if is_tool(st.get("mostPlayedGame")):
                ranked = [g for g in games if num(g.get("playcount")) > 0]
                st["mostPlayedGame"] = max(ranked, key=lambda g: (num(g.get("playcount")), num(g.get("gametime"))))["name"] if ranked else None
            same = [g for g in games if st.get("mostPlayedGame") and g.get("name") == st["mostPlayedGame"]]
            if same:
                st["mostPath"] = max(same, key=lambda g: (num(g.get("playcount")), num(g.get("gametime")))).get("path")
        except Exception:
            pass
        SYS_STATS[s.get("theme") or s["name"]] = st
        if str(s.get("collection")) == "true":
            COLLECTIONS.add(s.get("theme") or s["name"])
        SYS_THEME[s["name"]] = s.get("theme") or s["name"]
    for s in vis:
        th, full = s.get("theme") or s["name"], (s.get("fullname") or s["name"]).strip()
        if th not in LABELS:
            LABELS[th] = full.lower() if len(full) <= 18 else s["name"].lower()
    return [s.get("theme") or s["name"] for s in vis], [s.get("fullname") or s["name"] for s in vis]


def save_atomic(img, path):
    tmp = os.path.join(os.path.dirname(path), f".{os.path.basename(path)}.{os.getpid()}.tmp")
    img.save(tmp, format="PNG", optimize=True)
    os.replace(tmp, path)


def cards_only(names, fullnames, only, all_if_ra_changed=False):
    global RA
    user = None
    try:
        user = next((l.split("=", 1)[1].strip() for l in open("/userdata/system/batocera.conf", errors="replace")
                     if l.startswith("global.retroachievements.username=")), None)
    except OSError:
        pass
    RA = ra_summary(user, max_age=30) if user else None
    if RA is None:
        try:
            RA = json.load(open(f"{OUT}/_state.json")).get("ra")
        except Exception:
            RA = None
    drawn_path = f"{OUT}/_ra_drawn.json"
    try:
        drawn = json.load(open(drawn_path))
    except Exception:
        drawn = None
    everything = all_if_ra_changed and RA is not None and RA != drawn
    prep_geometry()
    prep_gamercard()
    for th, fn in zip(names, fullnames):
        if only and th not in only and not everything:
            continue
        save_atomic(content_layer(th, fn, colour_for(th)), f"{OUT}/{th}-c.png")
        print(f"{th:16s} card")
    if everything:
        with open(drawn_path + ".tmp", "w") as f:
            json.dump(RA, f)
        os.replace(drawn_path + ".tmp", drawn_path)
        print("all systems redrawn: RetroAchievements numbers changed")
    return 0


def own_key():
    h = hashlib.sha1()
    for d in ("pictures", "logos"):
        for f in sorted(os.listdir(f"{T}/_inc/{d}")) if os.path.isdir(f"{T}/_inc/{d}") else []:
            h.update(f"{d}/{f}".encode() + open(f"{T}/_inc/{d}/{f}", "rb").read())
    return h.hexdigest()


def main():
    if args.launch_help:
        render_launch_help()
        return 0
    os.makedirs(OUT, exist_ok=True)
    names, fullnames = systems()
    if args.sounds:
        for i, th in enumerate(names):
            switch_sound(i, th)
        return 0
    only = set(filter(None, args.only.split(",")))
    for o in args.last_played:
        sysname, _, game = o.partition("=")
        th = SYS_THEME.get(sysname, sysname)
        if game and th in SYS_STATS and not is_tool(game):
            if game != SYS_STATS[th]["lastPlayed"]:
                SYS_STATS[th]["lastMedia"] = None
                SYS_STATS[th]["lastPath"] = None
            SYS_STATS[th]["lastPlayed"] = game
    for o in args.last_played_rom:
        sysname, _, rom = o.partition("=")
        th = SYS_THEME.get(sysname, sysname)
        listed = SYS_GAMES.get(th, {})
        key = rom if rom in listed else re.sub(r"\\(.)", r"\1", rom)
        name, media = listed.get(key) or (None, None)
        if name is None and th in SYS_STATS and listed:
            if th != "auto-favorites":
                print(f"WARN last-played ROM not in {th}'s list: {rom}", file=sys.stderr)
        if name and th in SYS_STATS and not is_tool(name):
            SYS_STATS[th]["lastPlayed"], SYS_STATS[th]["lastMedia"] = name, media
            SYS_STATS[th]["lastPath"] = key
    if args.cards_only:
        if args.mode != "stack":
            raise SystemExit("--cards-only needs --mode stack")
        return cards_only(names, fullnames, {SYS_THEME.get(o, o) for o in only}, args.all_if_ra_changed)
    tag = None
    try:
        tag = next((l.split("=", 1)[1].strip() for l in open("/userdata/system/batocera.conf", errors="replace")
                    if l.startswith("global.retroachievements.username=")), None)
    except OSError:
        pass
    global RA, BG
    RA = ra_summary(tag) if args.mode == "stack" else None
    state = {"mode": args.mode, "systems": names, "fullnames": fullnames, "gamertag": tag,
             "card_name": card_name_override(),
             "script": hashlib.sha1(open(__file__, "rb").read()).hexdigest(),
             "font": hashlib.sha1(open(FONT, "rb").read()).hexdigest(),
             "skin": skin_hash(), "ra": RA,
             "bg": hashlib.sha1(open(BG_SCENE, "rb").read()).hexdigest() if os.path.exists(BG_SCENE) else None,
             "own": own_key(), "stats": SYS_STATS}
    state_path = f"{OUT}/_state.json"
    if args.if_changed and not only:
        try:
            old = json.load(open(state_path))
        except Exception:
            old = None
        need = (lambda th: [f"{OUT}/{th}-p.png", f"{OUT}/{th}-c.png", f"{OUT}/{th}-lg.png", f"{OUT}/list/{th}.xml",
                            f"{OUT}/list/{th}-bare.png"]
                + ([f"{OUT}/{th}-pt.png"] if args.style in BG_STYLES else [])
                + ([f"{BG_DIR}/{th}.xml", f"{BG_SHARED}/oval.png", f"{BG_SHARED}/swirl-{SW_PHASES - 1:02d}.png",
                    f"{OUT}/list/{th}-t.png", f"{OUT}/list/{th}-pg.png", f"{OUT}/list/{th}-lines.png",
                    f"{OUT}/list/{th}-stubs.png", f"{OUT}/list/{th}-ink.png"]
                   + ([f"{BG_DIR}/flat-tab.png"] if USE_REAL else [])
                   if args.style in BG_STYLES and os.path.exists(BG_SCENE) else [])) \
            if args.mode == "stack" else (lambda th: [f"{OUT}/{th}.png"])
        missing = [th for th in names if not all(os.path.exists(f) for f in need(th))]
        if old == state and not missing:
            print("unchanged")
            return 0
        if (args.mode == "stack" and isinstance(old, dict) and not missing
                and {k: v for k, v in old.items() if k not in ("ra", "stats")}
                == {k: v for k, v in state.items() if k not in ("ra", "stats")}):
            prep_geometry()
            prep_gamercard()
            for th, fn in zip(names, fullnames):
                save_atomic(content_layer(th, fn, colour_for(th)), f"{OUT}/{th}-c.png")
                print(f"{th:16s} card")
            with open(state_path, "w") as f:
                json.dump(state, f)
            return 4
    prep()
    if args.mode == "stack":
        BG = bg_scene()
        if args.style in BG_STYLES:
            save_bg_shared()
        prep_gamercard()
        rows = np.round(np.clip(silver_rows(), 0, 255)).astype(np.uint8)
        silver = np.dstack([np.repeat(rows[:, None, :], 16, axis=1), np.full((1080, 16), 255, np.uint8)])
        Image.fromarray(silver, "RGBA").save(f"{OUT}/_silver.png")
        render_ripple()
        render_launch_help()
        render_guide()
        for old in ("_ripple.png", "_ripple-list.png"):
            if os.path.exists(f"{OUT}/{old}"):
                os.remove(f"{OUT}/{old}")
    for i, th in enumerate(names):
        if only and th not in only:
            continue
        if args.mode == "single":
            canvas = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
            canvas.alpha_composite(blade(th), (0, 0))
            canvas.save(f"{OUT}/{th}.png", optimize=True)
        else:
            for suffix, layer in zip(("l", "p", "r", "c", "pt"), render_stack(i, names, fullnames)):
                layer.save(f"{OUT}/{th}-{suffix}.png", optimize=True)
            save_bg_colours(th)
            render_list(i, names, fullnames)
            switch_sound(i, th)
        print(f"{th:16s} {LABELS.get(th, th.lower())!r:18s} colour={colour_for(th)}")
    if not only:
        with open(state_path, "w") as f:
            json.dump(state, f)
    return 3 if args.if_changed else 0

sys.exit(main())
