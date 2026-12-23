"""Build the home page's pictures: `pipeline/.venv/bin/python site/assets/home_art.py`.

Reads site/assets/src_home/ (git-ignored; every source and its credit is in
site/assets/web/home/CREDITS.txt) and writes site/assets/web/home/.

shot_*.webp   opening shots, cropped so each round subject has the same centre and
              radius (300 px in a 1600x1000 frame): the page morphs one into the next
globe/z*.webp the Earth on 26 Sep 2024 and nested views down to the valley
panel_*.webp  the three macro panels
"""
import os
import sys

import numpy as np
from PIL import Image, ImageFilter, ImageOps

Image.MAX_IMAGE_PIXELS = None
HERE = os.path.dirname(os.path.abspath(__file__))
SRC, OUT = os.path.join(HERE, "src_home"), os.path.join(HERE, "web", "home")
W, H, R = 1600, 1000, 300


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


def circle(src, cx, cy, r, crop=None, pad=0):
    """The crop that puts the source's circle at the frame's centre, radius R;
    what the source does not reach is mirrored."""
    if pad:                         # a disc on black: more black, not more discs
        src = ImageOps.expand(src, pad)
        cx, cy = cx + pad, cy + pad
    im = src.crop(crop) if crop else src
    if crop:
        cx, cy = cx - crop[0], cy - crop[1]
    k = r / R
    a = np.asarray(im)
    ys = np.abs((np.arange(H) - H / 2) * k + cy)
    xs = np.abs((np.arange(W) - W / 2) * k + cx)
    mir = lambda v, n: np.where(v > n - 1, 2 * (n - 1) - v, v).clip(0, n - 1)
    ys, xs = mir(ys, im.height), mir(xs, im.width)
    if k > 1:                       # shrinking: smooth first
        a = np.asarray(im.filter(ImageFilter.GaussianBlur(k * .45)))
    y0, x0 = np.floor(ys).astype(int), np.floor(xs).astype(int)
    y1, x1 = np.minimum(y0 + 1, im.height - 1), np.minimum(x0 + 1, im.width - 1)
    fy, fx = (ys - y0)[:, None, None], (xs - x0)[None, :, None]
    b = a.astype(np.float32)
    out = (b[y0][:, x0] * (1 - fx) + b[y0][:, x1] * fx) * (1 - fy) + (b[y1][:, x0] * (1 - fx) + b[y1][:, x1] * fx) * fy
    return Image.fromarray(out.astype(np.uint8))


def shots():
    sun = load("sdo304.jpg")
    sun.paste((0, 0, 0), (0, 1960, 2048, 2048))        # the archive's caption line
    jobs = {
        "eclipse": (circle(load("AFRC2017-0233-007.jpg"), 968, 632, 252), ["#04060a", "#1b2733", "#8fa7b4", "#fff6e2"], 0, .8),
        "sun": (circle(sun, 1024, 1024, 790, None, 1400), ["#070201", "#7a1204", "#f0540f", "#ffd98a"], .1, .9),
        "helix": (circle(load("PIA09178.jpg"), 960, 790, 330), ["#020a0c", "#04444a", "#1fb8a6", "#e8fff0"], .45, .8),
        "jupiter": (circle(load("PIA23558.jpg"), 697, 642, 78, (424, 0, 1496, 1079)), ["#0a0103", "#7d0b10", "#f05a14", "#ffe7a3"], .35, 1),
        "hexagon": (circle(load("PIA21611.jpg"), 512, 512, 250, (4, 4, 1016, 1020)), ["#03140f", "#0b4a35", "#5c9a45", "#f2e39a"], .15, 1.1),
        "richat": (circle(load("iss075e0275000.jpg"), 1005, 640, 330), ["#040b26", "#123a8c", "#4d8fd0", "#f7ead2"], .12, 1.1),
        "trails": (circle(load("iss073e0427643.jpg"), 1108, 430, 300), ["#080302", "#4b1c0a", "#c4641c", "#ffe9bd"], .2, 1),
        "hector": (circle(load("iss056e129868.jpg"), 1000, 575, 140), ["#020a2a", "#0a2f9c", "#4f8bea", "#f4fbff"], 0, 1.9),
        "owl": (circle(load("owl.jpg"), 1284, 1335, 54), ["#0a0503", "#43230f", "#b97b3c", "#ffdfa3"], .3, 1.5),
        "heat": (circle(load("helene_ir.jpg"), 935, 1163, 130), ["#0b0628", "#3b1c8c", "#c2467c", "#ffc59a"], .12, 1),
    }
    for i, (n, (im, inks, keep, g)) in enumerate(jobs.items()):
        save(grain(ramp(im, inks, keep, g, 1, 99.6), 7, i), "shot_" + n, 66)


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
