"""Build the home page's pictures: `pipeline/.venv/bin/python site/assets/home_art.py`.

Reads site/assets/src_home/ (git-ignored; every source and its credit is in
site/assets/web/home/CREDITS.txt) and writes site/assets/web/home/.

arc*_*.webp   opening shots, each bent so its own edge lies on the hero's horizon: the page
              cuts from one to the next and the line never moves (arcs_ is for tall screens)
globe/z*.webp the Earth on 26 Sep 2024 and nested views down to the valley
panel_*.webp  the three macro panels
"""
import os
import sys

import numpy as np
from PIL import Image, ImageFilter

Image.MAX_IMAGE_PIXELS = None
HERE = os.path.dirname(os.path.abspath(__file__))
SRC, OUT = os.path.join(HERE, "src_home"), os.path.join(HERE, "web", "home")


def load(n):
    return Image.open(os.path.join(SRC, n)).convert("RGB")


def save(im, n, q=72):
    im.save(os.path.join(OUT, n + ".webp"), "WEBP", quality=q, method=6)


def ramp(im, stops, keep=0.0, gamma=1.0, lo=1, hi=99, invert=False):
    """One print treatment: brightness goes through a few inks, a little of the
    original colour stays (keep)."""
    a = np.asarray(im, np.float32) / 255
    y = a @ np.array([.3, .59, .11], np.float32)
    a0, a1 = np.percentile(y, [lo, hi])
    y = np.clip((y - a0) / max(a1 - a0, 1e-3), 0, 1) ** gamma
    if invert:
        y = 1 - y
    xs = np.linspace(0, 1, len(stops))
    c = np.array([[int(s[i:i + 2], 16) / 255 for i in (1, 3, 5)] for s in stops])
    out = np.stack([np.interp(y, xs, c[:, k]) for k in range(3)], -1)
    out = out * (1 - keep) + a * keep
    return Image.fromarray((np.clip(out, 0, 1) * 255).astype(np.uint8))


def grain(im, amt=9, seed=1, size=1.0):
    rng = np.random.default_rng(seed)
    g = Image.fromarray(np.clip(rng.normal(128, 42, (int(im.height / size), int(im.width / size))), 0, 255).astype(np.uint8))
    g = np.asarray(g.resize(im.size, Image.BICUBIC).filter(ImageFilter.GaussianBlur(.6)), np.float32) - 128
    a = np.asarray(im, np.float32)
    return Image.fromarray(np.clip(a + g[..., None] * amt / 20 * (0.35 + a / 255), 0, 255).astype(np.uint8))


# The opening's frame, in units of the Earth's radius as the hero shows it: the horizon is
# the circle of radius 1 round (0, 0), and web/home/scene/intro.ts reads the same numbers.
FX, FY0, FY1 = 1.06, .5, 1.6


def arc(im, cx, cy, r, rot=0, k=1.0, kr=None, ry=None, tilt=0, fill=None, wide=True):
    """Bend a picture so its own edge (a circle, or an ellipse with ry and tilt) lies on the
    horizon. rot: which way in the source is up. k, kr: how much of the source fits along
    and across the edge. Past the source it is `fill`, else mirrored."""
    px, x1 = (1000, FX) if wide else (800, .5)
    kr = kr or k
    w, h_ = int(2 * x1 * px), int((FY1 - FY0) * px)
    x, y = np.meshgrid((np.arange(w) + .5) / px - x1, FY1 - (np.arange(h_) + .5) / px)
    p, q = np.arctan2(x, y) * k + np.radians(rot), 1 + (np.hypot(x, y) - 1) * kr
    u, v = q * np.sin(p) * r, -q * np.cos(p) * (ry or r)
    t = np.radians(tilt)
    sx, sy = cx + u * np.cos(t) - v * np.sin(t), cy + u * np.sin(t) + v * np.cos(t)
    s = r * max(k, kr) / px
    if s > 1:                       # shrinking: smooth first
        im = im.filter(ImageFilter.GaussianBlur(s * .45))
    a = np.asarray(im, np.float32)
    hh, ww = a.shape[:2]
    out = (sx < 0) | (sx > ww - 1) | (sy < 0) | (sy > hh - 1)
    mir = lambda c, n: np.where(np.abs(c) > n - 1, 2 * (n - 1) - np.abs(c), np.abs(c)).clip(0, n - 1.001)
    sx, sy = mir(sx, ww), mir(sy, hh)
    i, j = sx.astype(int), sy.astype(int)
    fx, fy = (sx - i)[..., None], (sy - j)[..., None]
    o = (a[j, i] * (1 - fx) + a[j, i + 1] * fx) * (1 - fy) + (a[j + 1, i] * (1 - fx) + a[j + 1, i + 1] * fx) * fy
    if fill is not None:
        o[out] = fill
    return Image.fromarray(o.clip(0, 255).astype(np.uint8))


def shots():
    black = (0, 0, 0)
    sun = load("sdo304.jpg")
    sun.paste(black, (0, 1960, 2048, 2048))            # the archive's caption line
    jobs = {                                           # in the order they play
        "dish": (load("PIA10953.jpg"), dict(cx=471, cy=443, r=407, ry=236, tilt=38.3, rot=-22, fill=black), ["#040303", "#3a2b18", "#c4a266", "#fff0cd"], .1, .72),
        "saturn": (load("PIA20507.jpg"), dict(cx=510, cy=1176, r=722, k=.7, kr=1, fill=black), ["#040303", "#4a2f12", "#c08a3c", "#ffe9b0"], 0, .9),
        "trails": (load("iss073e0427643.jpg"), dict(cx=1108, cy=430, r=300, k=1.2, kr=.68), ["#080302", "#4b1c0a", "#c4641c", "#ffe9bd"], .2, 1.15),
        "sun": (sun, dict(cx=1024, cy=1024, r=815, rot=-60, fill=black), ["#070201", "#7a1204", "#f0540f", "#ffd98a"], .1, .95),
        "jupiter": (load("PIA21381.jpg"), dict(cx=618, cy=650, r=436, rot=-90, k=1.4, fill=black), ["#06020a", "#5a0f35", "#c4476a", "#ffd9c0"], .06, 1.1),
        "richat": (load("iss075e0275000.jpg"), dict(cx=1005, cy=640, r=350, rot=20, k=1.35), ["#0a0626", "#35207e", "#7f6cc4", "#f3e4e0"], .1, 1.3),
        "moon": (load("art002e016318.jpg"), dict(cx=1264, cy=589, r=369, rot=155, k=1.1), ["#03050c", "#142a5c", "#6f93cf", "#f6f4ea"], 0, 1.1),
        "limb": (load("iss056e150297.jpg"), dict(cx=772, cy=7797, r=7736, rot=1.35, k=.112, kr=.2, fill=(2, 4, 8)), ["#03070c", "#123c5c", "#7fa3ad", "#fbf3e2"], .3, 1.25),
    }
    for i, (n, (im, at, inks, keep, g)) in enumerate(jobs.items()):
        for wide in (True, False):
            a = grain(ramp(arc(im, wide=wide, **at), inks, keep, g, 45 if n == "dish" else 1, 99.6), 7, i)
            save(a, ("arc_" if wide else "arcs_") + n, 66)


def earth():
    g = Image.new("RGB", (4096, 2048))
    g.paste(load("gw.jpg"), (0, 0))
    g.paste(load("ge.jpg"), (2048, 0))
    a = np.asarray(g, np.float32)
    # the winter pole is unlit in this pass: fade to the ice colour
    rows = np.arange(2048) / 2048
    dark = a.max(-1) < 14
    pole = np.clip((.09 - rows) / .02, 0, 1)[:, None]
    a = np.where((dark & (rows[:, None] < .12))[..., None], 205, a)
    a = a * (1 - pole[..., None]) + np.array([205, 212, 220]) * pole[..., None]
    g = Image.fromarray(a.astype(np.uint8))
    save(g, "globe", 52)
    save(g.resize((2048, 1024), Image.LANCZOS), "globe_s", 74)
    save(load("night.jpg").resize((2048, 1024), Image.LANCZOS), "night", 60)
    for n, s in (("z1", "helene.jpg"), ("z2", "z2n.jpg"), ("z3", "z3b.jpg"), ("z4", "z4.jpg"), ("z5", "z5.jpg"), ("z6", "z6.jpg")):
        im = load(s)
        if n == "z2":                                    # the clear day, fetched in two halves
            im = Image.new("RGB", (2048, 2048))
            im.paste(load("z2n.jpg"), (0, 0))
            im.paste(load("z2s.jpg"), (0, 1024))
        if n in ("z4", "z5", "z6"):                      # aerial mosaics: calmer, like the satellite's
            im = ramp(im, ["#060a08", "#1c2b20", "#50604a", "#cfd0bd"], .45, 1.05, .5, 99.8)
        save(im.resize((1536, 1536), Image.LANCZOS), n, 62)


def panels():
    t = load("black1941.png")       # the USGS sheet rasterised 7000 px wide: sips --resampleWidth 7000
    c = t.crop((4240, 2560, 5340, 4060))
    save(grain(ramp(c, ["#06184a", "#0c3c98", "#3f8fe0", "#f4fbff"], 0, 1.0, 4, 92, True), 16, 5), "panel_before", 60)
    s = load("helene_ir.jpg").crop((560, 640, 1390, 1772)).resize((1100, 1500), Image.LANCZOS)
    save(grain(ramp(s, ["#0d0530", "#3d1a93", "#d0466f", "#ffcf9d"], .08, 1.05), 18, 6), "panel_during", 60)
    l = load("tulip_tree.jpg")
    w, h = l.size
    l = l.crop((430, 610, 1030, 1428)).rotate(0).resize((1100, 1500), Image.LANCZOS)
    save(grain(ramp(l, ["#04100a", "#0f3a22", "#5d8f3a", "#f3e6a0"], .1, 1.1), 16, 7), "panel_after", 60)


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    todo = sys.argv[1:] or ["shots", "earth", "panels"]
    for t in todo:
        globals()[t]()
