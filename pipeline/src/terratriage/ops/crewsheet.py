"""Paper for crews: the visit list with a map and boxes to tick, and the
damage cards of a drill. Both print from a browser."""
from __future__ import annotations

import base64
import html
import io
import math
import time
from concurrent.futures import ThreadPoolExecutor, wait
from typing import Any

from . import ratings, survey
from .geodesy import usng

BOXES = [("no_damage", "None"), ("affected", "Affected"), ("minor", "Minor"), ("major", "Major"), ("destroyed", "Destroyed"),
         ("unreached", "Not reached"), ("cannot_tell", "Can't tell")]
KIND = {"RES1": "House", "RES2": "Manufactured home", "RES3": "Apartments"}
TOPO = "https://basemap.nationalmap.gov/arcgis/rest/services/USGSTopo/MapServer/tile/{z}/{y}/{x}"   # USGS, public domain
DRILL = "DRILL. The damage on this page is made up."

e = lambda v: html.escape(str(v), quote=True)  # noqa: E731


def what(v: str) -> str:
    return next((n for k, n in KIND.items() if str(v).startswith(k)), None) or ("Home" if str(v).startswith("RES") else str(v) or "Home")


def _tile(z: int, x: int, y: int) -> bytes | None:
    import requests

    try:
        r = requests.get(TOPO.format(z=z, x=x, y=y), timeout=6)
        return r.content if r.ok and r.headers.get("content-type", "").startswith("image/") else None
    except requests.RequestException:
        return None


def topo_map(pts: list[tuple[float, float, str]], w: int = 1000, h: int = 620, budget: float = 9.0) -> str | None:
    """The stops on the USGS topographic map, as a data link; None when the map
    server does not answer in time. The list is printed either way."""
    from PIL import Image, ImageDraw, ImageFont

    if not pts:
        return None
    px = lambda lon, lat, z: ((lon + 180) / 360 * 256 * 2 ** z,  # noqa: E731
                              (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * 256 * 2 ** z)
    for z in range(16, 5, -1):
        q = [px(a, b, z) for a, b, _ in pts]
        xs, ys = [p[0] for p in q], [p[1] for p in q]
        if max(xs) - min(xs) <= w - 90 and max(ys) - min(ys) <= h - 90:
            break
    x0, y0 = (max(xs) + min(xs)) / 2 - w / 2, (max(ys) + min(ys)) / 2 - h / 2
    want = [(tx, ty) for tx in range(int(x0 // 256), int((x0 + w) // 256) + 1) for ty in range(int(y0 // 256), int((y0 + h) // 256) + 1)]
    ex = ThreadPoolExecutor(8)
    jobs = {ex.submit(_tile, z, tx, ty): (tx, ty) for tx, ty in want}
    done, _ = wait(jobs, timeout=budget)
    ex.shutdown(wait=False, cancel_futures=True)
    got = {jobs[j]: j.result() for j in done if j.result()}
    if len(got) < 0.7 * len(want):
        return None
    img = Image.new("RGB", (w, h), "white")
    for (tx, ty), b in got.items():
        try:
            img.paste(Image.open(io.BytesIO(b)).convert("RGB"), (int(tx * 256 - x0), int(ty * 256 - y0)))
        except OSError:
            continue
    img = Image.blend(img, Image.new("RGB", img.size, "white"), 0.25)
    d, f = ImageDraw.Draw(img), ImageFont.load_default(size=19)
    for (x, y), (_, _, n) in zip(q, pts):
        x, y, r = x - x0, y - y0, 13 if len(n) < 3 else 17
        d.ellipse([x - r, y - r, x + r, y + r], fill="white", outline="black", width=3)
        d.text((x, y), n, fill="black", font=f, anchor="mm")
    b = io.BytesIO()
    img.save(b, "JPEG", quality=82)
    return "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode()


CSS = """
body{font:13px/1.4 system-ui,-apple-system,"Segoe UI",sans-serif;color:#111;max-width:52rem;margin:1.2rem auto;padding:0 1rem}
h1{font-size:1.25rem;margin:0} h2{font-size:1rem;margin:1.1rem 0 .3rem} p{margin:.3rem 0}
.drill{border:2px solid #111;padding:.4rem .6rem;font-weight:700;margin:0 0 .6rem}
table{border-collapse:collapse;width:100%} th,td{border:1px solid #999;padding:.28rem .35rem;text-align:left;vertical-align:middle}
th{font-size:.72rem;font-weight:600} .c{font-weight:700;font-size:1.05rem;white-space:nowrap} .b{width:2.9rem;text-align:center}
.b i{display:inline-block;width:.95rem;height:.95rem;border:1.5px solid #111} .g{font-variant-numeric:tabular-nums;white-space:nowrap}
.n{width:7rem} tr.s td{border-top:3px solid #111} img{width:100%;border:1px solid #999} .crew{break-after:page} .crew:last-child{break-after:auto}
.guide td:first-child{font-weight:700;white-space:nowrap}
.cards{display:grid;grid-template-columns:1fr 1fr;gap:.6rem} .card{border:1.5px solid #111;padding:.6rem .75rem;min-height:7.2rem;break-inside:avoid}
.card b{font-size:1.3rem} .card p{font-size:1.02rem;line-height:1.35} .card small{color:#444}
thead{display:table-header-group} tr{break-inside:avoid}
@media print{body{margin:0;max-width:none;padding:0}}
"""


def _page(title: str, body: str) -> str:
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
            f"<title>{e(title)}</title><style>{CSS}</style></head><body>{body}</body></html>\n")


def guide_html() -> str:
    rows = "".join(f"<tr><td>{dict(BOXES)[k] if k != 'no_damage' else 'None'}</td><td>{e(a)}</td><td>{e(b)}</td></tr>" for k, (a, b) in ratings.GUIDE.items())
    return (f'<h2>Which level?</h2><table class="guide"><thead><tr><th>Level</th><th>House</th><th>Manufactured home</th></tr></thead>'
            f"<tbody>{rows}</tbody></table><p>{e(ratings.SOURCE)}</p>")


def crew_list(cid: str, crew: int | None = None, maps: bool = True) -> str:
    """The wave that is out, a page or more per crew."""
    doc = survey.load(cid)
    st = survey.state(cid, homes=True)
    if not st["waves"]:
        raise ValueError("send the first wave first")
    w = st["waves"][-1]
    stops = [s for s in st["visits"] if s["wave"] == w["n"] and (crew is None or s["crew"] == crew)]
    if not stops:
        raise ValueError("no homes are assigned to this crew")
    out = []
    until = time.monotonic() + 20
    for n in sorted({s["crew"] for s in stops}):
        mine = [s for s in stops if s["crew"] == n]
        num = lambda s: s["homes"][0]["code"][1:-1]  # noqa: E731
        pts = [(sum(h["lon"] for h in s["homes"]) / len(s["homes"]), sum(h["lat"] for h in s["homes"]) / len(s["homes"]), num(s)) for s in mine]
        img = topo_map(pts, budget=max(1.0, min(9.0, until - time.monotonic()))) if maps else None
        rows = "".join(
            f'<tr{" class=s" if i == 0 else ""}><td class="c">{h["code"]}</td><td>{e(what(h["what"]))}</td><td class="g">{e(usng(h["lon"], h["lat"], 10))}</td>'
            + "".join('<td class="b"><i></i></td>' for _ in BOXES) + '<td class="n"></td></tr>'
            for s in mine for i, h in enumerate(s["homes"]))
        out.append(
            f'<section class="crew">{f"<p class=drill>{DRILL}</p>" if doc.get("drill") else ""}'
            f"<h1>{e(doc['name'])}: wave {w['n']}, crew {n}</h1><p>{len(mine)} stops, {sum(len(s['homes']) for s in mine)} homes. "
            "Date ________________ Names ______________________________________</p>"
            "<p><b>Visit only these homes, and every one of them.</b> Tick one box. Nobody home is fine: rate what you can see. "
            "If you cannot get there, tick Not reached. Do not swap in another home.</p>"
            "<p><b>Using Survey123 or CrisisTrack?</b> Type the home's code, like R17B, in the damage comments. That is how the result finds its home.</p>"
            + (f'<img src="{img}" alt="Map of the stops"><p>Map: USGS. The numbers are the stops: stop 17 has homes R17A, R17B and so on.</p>' if img else
               "" if not maps else "<p>The map did not load. Use the grid coordinates, or print this page again.</p>")
            + '<table><thead><tr><th>Code</th><th>Home</th><th>US National Grid</th>'
            + "".join(f'<th class="b">{b}</th>' for _, b in BOXES) + f"<th>Notes</th></tr></thead><tbody>{rows}</tbody></table></section>")
    return _page(f"{'DRILL ' if doc.get('drill') else ''}Visit list: {doc['name']}", "".join(out) + guide_html())


def cards(cid: str) -> str:
    """A drill's damage cards for the wave that is out: what a crew would see at
    each door. The level is never named; the answer stays on the server."""
    doc = survey.load(cid)
    if not doc.get("drill"):
        raise ValueError("only a drill has cards")
    st = survey.state(cid, homes=True)
    if not st["waves"]:
        raise ValueError("send the first wave first")
    ans, w, by = survey._answer(cid), st["waves"][-1], []
    for s in st["visits"]:
        if s["wave"] != w["n"]:
            continue
        for h in s["homes"]:
            mh = str(h["what"]).startswith("RES2")
            lv, blocked = ans[h["id"]]
            see = ratings.BLOCKED[doc["drill"]] if blocked else ratings.card(doc["drill"], lv, mh, h["id"])
            by.append(f'<div class="card"><b>{h["code"]}</b> <small><b>DRILL</b> crew {s["crew"]}. {"Manufactured home" if mh else "House"}'
                      f'{"" if str(h["what"]).startswith("RES") or not h["what"] else ", " + e(h["what"])}</small><p>{e(see)}</p></div>')
    return _page(f"DRILL cards: {doc['name']}",
                 f'<p class="drill">{DRILL}</p><h1>{e(doc["name"])}: wave {w["n"]}, {len(by)} cards</h1>'
                 "<p>Each crew takes its own cards. Read the card, decide the level, and record it the way you would in the field, with the home's code. "
                 "Do not show another crew.</p>" + f'<div class="cards">{"".join(by)}</div>' + guide_html())
