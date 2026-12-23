"""Build the home page's pictures: `pipeline/.venv/bin/python site/assets/home_art.py`.

Reads site/assets/src_home/ (git-ignored; every source and its credit is in
site/assets/web/home/CREDITS.txt) and writes site/assets/web/home/.

in_*_*.webp   opening shots, unrolled round the horizon so the page can spin through them
              (l, m: wide screens; s: tall ones)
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


# The opening's pictures are unrolled round the horizon: across is the angle from straight up,
# down is the distance from the Earth's centre, and distance 1 is the horizon the hero ends on.
# web/home/scene/intro.ts reads the same numbers. (degrees each way, inner, outer, px per radius)
B0, B1 = .5, 1.7
SIZES = {"l": (70, 1700, 90), "m": (70, 1100, 80), "s": (40, 1000, 80)}


def unroll(im, size, cx, cy, r, px=None, rot=0, k=1.0, kr=None, ry=None, sky=None):
    """rot: which way in the source is up. k, kr: how much of the source fits along and
    across the edge. ry: the edge is an ellipse. sky: past the source it is black, else mirrored."""
    a, full, _ = SIZES[size]
    px = px or full
    kr = kr or k
    w, h_ = int(2 * np.radians(a) * px), int((B1 - B0) * px)
    ph, b = np.meshgrid(np.radians(((np.arange(w) + .5) / w - .5) * 2 * a), B1 - (np.arange(h_) + .5) / px)
    p, q = ph * k + np.radians(rot), 1 + (b - 1) * kr
    sx, sy = cx + q * np.sin(p) * r, cy - q * np.cos(p) * (ry or r)
    s = r * max(k, kr) / px
    if s > 1.3:                     # shrinking: halve it first, then sample
        f = int(round(s))
        im, sx, sy = im.reduce(f), sx / f - .5, sy / f - .5
    a_ = np.asarray(im, np.float32)
    hh, ww = a_.shape[:2]
    out = (sx < 0) | (sx > ww - 1) | (sy < 0) | (sy > hh - 1)
    mir = lambda c, n: np.where(np.abs(c) > n - 1, 2 * (n - 1) - np.abs(c), np.abs(c)).clip(0, n - 1.001)
    sx, sy = mir(sx, ww), mir(sy, hh)
    i, j = sx.astype(int), sy.astype(int)
    fx, fy = (sx - i)[..., None], (sy - j)[..., None]
    o = (a_[j, i] * (1 - fx) + a_[j, i + 1] * fx) * (1 - fy) + (a_[j + 1, i] * (1 - fx) + a_[j + 1, i + 1] * fx) * fy
    if sky:
        o[out] = 0
    return o / 255, b, ph


def grade(a, black=0.0, white=1.0, gamma=1.0, sat=1.0, tint=(1, 1, 1)):
    """Their own colours, only cleaned up: a black sky and a full range."""
    a = np.clip((a - black) / (white - black), 0, 1) ** gamma
    y = a @ np.array([.3, .59, .11], np.float32)
    return np.clip((y[..., None] + (a - y[..., None]) * sat) * np.array(tint, np.float32), 0, 1)


def shots():
    o = lambda n: load("orig/" + n)
    sun = o("sun304.jpg")
    sun.paste((0, 0, 0), (0, 3920, 4096, 4096))        # the archive's caption line
    J = [                                              # intro.ts sets the order they play in
        ("moon", o("art002e009287.jpg"), dict(cx=2790, cy=3311, r=2691, rot=-3, sky=1), dict(black=.035, white=.62, gamma=.85, sat=.9)),
        ("eclipse", o("AFRC2017-0233-007.jpg").filter(ImageFilter.MedianFilter(5)).filter(ImageFilter.GaussianBlur(1.6)),  # sensor grain, not detail
          dict(cx=2572, cy=1672, r=674, k=1.4, sky=1), dict(black=.03, white=1, gamma=.95, sat=0, tint=(1, .98, .94))),
        ("dish", o("PIA26716.png"), dict(cx=980, cy=1782, r=914, ry=565), dict(black=.05, white=1, gamma=1.1)),
        ("pluto", o("pluto.jpg"), dict(cx=4037, cy=3963, r=3440, rot=-15, sky=1), dict(black=.02, white=1.05, gamma=1.15, sat=1.25)),
        ("io", o("io.jpg"), dict(cx=1598, cy=1597, r=1391, sky=1), dict(black=.02, white=1, gamma=1.25)),
        ("beetle", o("beetle.jpg"), dict(cx=2380, cy=1527, r=1247, k=.85, kr=.95, sky=1), dict(black=.05, white=.95, gamma=.95, sat=1.05)),
        ("trails", o("iss073e0427643.jpg"), dict(cx=4764, cy=1849, r=1290, k=1.2, kr=.68), dict(black=.12, white=.8, gamma=1.2, sat=1.35)),
        ("venus", o("S91-50688.jpg"), dict(cx=3005, cy=3008, r=2768, rot=20, sky=1), dict(black=.02, white=1, gamma=1.1)),
        ("sun", sun, dict(cx=2053, cy=2048, r=1655, rot=-60, sky=1), dict(black=.02, white=.95, gamma=.85)),
        ("jupiter", o("jupiter.jpg"), dict(cx=1455, cy=1519, r=1107, rot=5, sky=1), dict(black=.02, white=.95, gamma=1.1, sat=1.2)),
        ("richat", o("iss075e0275000.jpg"), dict(cx=4321, cy=2752, r=1505, rot=20, k=1.35), dict(black=.22, white=.82, gamma=1.35, sat=1.7)),
        ("enceladus", o("enceladus.jpg"), dict(cx=1935, cy=1907, r=1886, rot=-75, sky=1), dict(black=.03, white=1.05, gamma=1.5, sat=1.5)),
        ("storm", o("iss056e150297.jpg"), dict(cx=1937, cy=19305, r=19194, rot=.6, k=.105, kr=.2, sky=1), dict(black=.03, white=1, gamma=1.4, sat=1.2)),
        ("night", o("iss058e005282.jpg").filter(ImageFilter.MedianFilter(3)), dict(cx=5485, cy=11307, r=10350, rot=-12, k=.21, kr=.3, sky=1), dict(black=.05, white=.75, gamma=1.0, sat=1.1)),
    ]
    only = os.environ.get("ONLY", "").split()
    for n, im, at, look in J:
        if only and n not in only:
            continue
        for z in os.environ.get("SIZE", "l m s").split():
            if z == "l" and n not in ("moon", "eclipse", "storm", "night"):
                continue                               # the quick ones never need it
            kw = dict(at)
            if n == "moon" and z == "s":
                kw["rot"] = -17                        # the rising Earth stays in a narrow frame
            quick = z == "m" and n in ("venus", "io", "richat", "dish", "pluto", "jupiter")
            a, b, ph = unroll(im, z, px=850 if quick else None, **kw)   # a tenth of a second each, blurred
            if n == "night":                        # the station's own solar panel, out of the sky
                a *= 1 - np.clip((b - 1.09) / .05, 0, 1)[..., None] * np.clip((.1 - ph) / .3, 0, 1)[..., None]
            Image.fromarray((grade(a, **look) * 255 + .5).astype(np.uint8)).save(os.path.join(OUT, f"in_{n}_{z}.webp"), "WEBP", quality=SIZES[z][2], method=6)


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
