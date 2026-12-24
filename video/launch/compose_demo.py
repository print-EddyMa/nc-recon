"""NC Recon county demo video: `python3 video/launch/compose_demo.py`.

A plain product demo for county and state emergency managers: what NC Recon is,
what it is built on, then every capability on the real app, one screen at a
time, with captions a viewer can read with the sound off. Screens come from
capture_demo.py (a scratch copy of the live data; building views are the TUNE
area Swannanoa only; the Recovery screen shows exercise data and says so).

Every number on screen is read from a real file (see CREDITS.md, "County demo").
Writes build/composition_demo.html for render.py.
"""
from __future__ import annotations

import base64
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
BUILD = os.path.join(HERE, "build")
D = os.path.join(HERE, "assets", "demo")
W, H = 1920, 1080

# kicker, title, sub. Images are full-window captures (3840x2160) unless noted.
# view: (cx, cy, zoom) keyframes from -> to; zoom 1 shows the whole capture.
SCENES = [
    dict(t=0.0, d=5.0, kind="intro", img="../cap/3e4341f10f55e585.jpg", a=(0.5, 0.5, 1.02), b=(0.5, 0.46, 1.12)),
    dict(t=5.0, d=7.5, kind="creds"),
    dict(t=12.5, d=6.0, kind="why"),
    dict(t=12.5, d=6.0, img="baseline.png", a=(0.42, 0.42, 1.25), b=(0.42, 0.36, 1.45),
         k="Before", title="Every building on record",
         sub="120,341 buildings in Buncombe County, with value, flood zone and people at night, from the USACE National Structure Inventory."),
    dict(t=18.5, d=6.5, img="conditions.png", a=(0.5, 0.5, 1.0), b=(0.46, 0.52, 1.14),
         k="During", title="One live map for the whole state",
         sub="Weather alerts, river forecasts, FIMAN gauges, power outages, shelters, road closures, DOT cameras and fire detections."),
    dict(t=25.0, d=6.0, img="overview.png", a=(0.5, 0.5, 1.0), b=(0.6, 0.45, 1.18),
         k="Assess", title="Know your counts before the request goes out",
         sub="About 806 buildings expected at Major or Destroyed across 8 Helene areas, worst first."),
    dict(t=31.0, d=7.0, kind="wipe", img="before_zoom.png", img2="after_zoom.png", a=(0.4, 0.5, 1.15), b=(0.4, 0.5, 1.3),
         k="Imagery", title="Before and after, building by building",
         sub="Swannanoa: state orthoimagery from 2023 and spring 2025, from NC OneMap, matched to every structure."),
    dict(t=38.0, d=8.0, kind="orbit",
         k="Damage", title="Every building on FEMA's five damage levels",
         sub="893 buildings read in 88 seconds. Each call carries its confidence."),
    dict(t=46.0, d=5.5, img="review.png", a=(0.62, 0.45, 1.05), b=(0.8, 0.4, 1.6),
         k="Review", title="Uncertain calls go to people first",
         sub="298 calls in Swannanoa wait for a person, the most occupied homes first."),
    dict(t=51.5, d=6.0, kind="phone", img="field_phone.png",
         k="Field", title="Inspectors confirm from a phone",
         sub="Photo, nearest building and damage level. Saved without signal, sent when it returns. A volunteer list goes to VOAD partners."),
    dict(t=57.5, d=6.0, img="respond.png", a=(0.6, 0.45, 1.05), b=(0.78, 0.5, 1.45),
         k="Respond", title="Lifelines, access and people",
         sub="Blocked roads, strained lifelines, landing zones, and about 144 people likely displaced."),
    dict(t=63.5, d=6.0, img="brief.png", a=(0.7, 0.4, 1.1), b=(0.86, 0.38, 1.7),
         k="Brief", title="A one-page brief for the EOC",
         sub="Written from the assessment, with every line traced to the evidence behind it."),
    dict(t=69.5, d=6.0, img="packet.png", a=(0.75, 0.25, 1.2), b=(0.88, 0.2, 1.8),
         k="Packet", title="The FEMA damage packet",
         sub="Excel and PDA narrative, Survey123 and ArcGIS layers, GeoPackage. Ready for the state."),
    dict(t=75.5, d=6.5, img="recovery.png", a=(0.45, 0.38, 1.2), b=(0.45, 0.42, 1.45),
         k="After", title="Debris and reimbursement, to the dollar",
         sub="Debris loads by truck and material, Public Assistance projects by category. Shown: exercise data."),
    dict(t=82.0, d=5.5, img="history.png", a=(0.4, 0.4, 1.3), b=(0.4, 0.34, 1.5),
         k="History", title="Every past disaster in your county",
         sub="Buncombe: 11 major disasters, 1,194 flood insurance claims, $104.1M paid. From OpenFEMA."),
    dict(t=87.5, d=6.5, kind="end"),
]
_t = 0.0
for _s in SCENES:            # each scene starts where the last one ends
    _s["t"] = _t
    _t += _s["d"]
DURATION = _t
XF = 0.45  # crossfade seconds


def b64(path: str, mime: str) -> str:
    with open(path, "rb") as fh:
        return f"data:{mime};base64,{base64.b64encode(fh.read()).decode()}"


def main() -> None:
    os.makedirs(BUILD, exist_ok=True)
    imgs = {}
    for s in SCENES:
        for key in ("img", "img2"):
            if s.get(key):
                imgs[s[key]] = "file://" + os.path.join(D, s[key])
    orbit = sorted(os.listdir(os.path.join(D, "orbit")))
    orbit_urls = ["file://" + os.path.join(D, "orbit", f) for f in orbit]
    font = b64(os.path.join(ROOT, "site", "assets", "web", "fonts", "archivo-latin-standard-normal.woff2"), "font/woff2")
    mono = b64(os.path.join(ROOT, "site", "assets", "web", "fonts", "ibm-plex-mono-latin-500-normal.woff2"), "font/woff2")
    logo = open(os.path.join(ROOT, "site", "logo.svg"), encoding="utf-8").read()
    html = TEMPLATE.replace("__FONT__", font).replace("__MONO__", mono).replace("__LOGO__", logo) \
        .replace("__DATA__", json.dumps({"scenes": SCENES, "imgs": imgs, "orbit": orbit_urls, "dur": DURATION, "xf": XF, "W": W, "H": H}))
    clean = "clean" in sys.argv[1:]          # no captions: loops for the home page
    if clean:
        html = html.replace("</style>", ".cap-text,.shade,.tag{display:none!important}</style>", 1)
    out = os.path.join(BUILD, "composition_demo_clean.html" if clean else "composition_demo.html")
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(html)
    print(out, f"{DURATION:.1f} s")


TEMPLATE = r"""<!doctype html><html><head><meta charset="utf-8"><style>
@font-face{font-family:Archivo;src:url(__FONT__) format("woff2");font-weight:100 900;font-stretch:62% 125%}
@font-face{font-family:Mono;src:url(__MONO__) format("woff2");font-weight:500}
html,body{margin:0;background:#0D1012;overflow:hidden}
#f{position:relative;width:1920px;height:1080px;overflow:hidden;background:#0D1012;font-family:Archivo,sans-serif;color:#F5F3EE}
.layer{position:absolute;inset:0;opacity:0;overflow:hidden}
.layer img.cap{position:absolute;left:0;top:0;transform-origin:0 0;will-change:transform}
.shade{position:absolute;inset:0;background:linear-gradient(180deg,rgba(13,16,18,0) 48%,rgba(13,16,18,.82) 78%,rgba(13,16,18,.95) 100%)}
.cap-text{position:absolute;left:96px;right:96px;bottom:84px}
.k{font-family:Mono;font-size:22px;letter-spacing:.14em;text-transform:uppercase;color:#E2A04A;margin-bottom:14px}
.t{font-size:64px;font-weight:700;line-height:1.04;letter-spacing:-.01em;max-width:1500px;font-stretch:96%}
.s{margin-top:16px;font-size:30px;line-height:1.32;color:#D9DCD6;max-width:1380px;font-weight:420}
.center{position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center}
.logo svg{width:132px;height:132px}
.big{font-size:96px;font-weight:760;letter-spacing:-.02em;margin-top:28px;font-stretch:98%}
.lede{font-size:38px;color:#D9DCD6;margin-top:14px;font-weight:420}
.cred{position:absolute;left:150px;right:150px;top:0;bottom:0;display:flex;flex-direction:column;justify-content:center;gap:46px}
.row{display:flex;align-items:baseline;gap:40px;opacity:0}
.num{font-family:Mono;font-size:84px;color:#F5F3EE;min-width:660px;text-align:right;letter-spacing:-.02em}
.what{font-size:34px;line-height:1.3;color:#D9DCD6;max-width:900px}
.src{font-family:Mono;font-size:22px;color:#9EA39C;letter-spacing:.08em;text-transform:uppercase;margin-top:6px}
.phone{position:absolute;top:60px;left:1300px;height:960px;border-radius:28px;outline:1px solid rgba(245,243,238,.18);transform-origin:50% 50%}
.quote{font-size:72px;font-weight:700;line-height:1.1;letter-spacing:-.01em;max-width:1500px;font-stretch:96%}
.phone-cap .cap-text{right:760px}
.phone-cap .shade{background:linear-gradient(90deg,rgba(13,16,18,.0) 0%,rgba(13,16,18,0) 100%)}
.url{font-family:Mono;font-size:46px;margin-top:34px;color:#F5F3EE;letter-spacing:.02em}
.fine{font-size:26px;color:#9EA39C;margin-top:30px}
.wipeline{position:absolute;top:0;bottom:0;width:3px;background:#F5F3EE;box-shadow:0 0 18px rgba(0,0,0,.6)}
.tag{position:absolute;top:40px;font-family:Mono;font-size:24px;padding:8px 14px;background:rgba(13,16,18,.75);letter-spacing:.1em;text-transform:uppercase}
</style></head><body><div id="f"></div><script>
const DATA = __DATA__;
const LOGO = `__LOGO__`;
const f = document.getElementById("f");
const ease = x => x < .5 ? 4*x*x*x : 1 - Math.pow(-2*x+2, 3)/2;
const clamp = (x, a, b) => Math.max(a, Math.min(b, x));
const lerp = (a, b, k) => a + (b - a) * k;
const layers = [];
const loads = [];
function img(src, cls) { const i = new Image(); i.src = src; if (cls) i.className = cls; loads.push(i.decode().catch(() => {})); return i; }
function caption(s) {
  if (!s.title) return "";
  return `<div class="shade"></div><div class="cap-text"><div class="k">${s.k}</div><div class="t">${s.title}</div><div class="s">${s.sub}</div></div>`;
}
for (const s of DATA.scenes) {
  const L = document.createElement("div"); L.className = "layer"; f.appendChild(L);
  const o = { s, L };
  if (s.kind === "creds") {
    L.innerHTML = `<div class="cred">
      <div class="row"><div class="num">850,000</div><div><div class="what">labeled buildings from 19 disasters trained the image model</div><div class="src">xBD dataset, via the xView2 baseline</div></div></div>
      <div class="row"><div class="num">16,933,535</div><div><div class="what">official FEMA and CAL FIRE damage records behind the history, flood curves and dollar figures</div><div class="src">OpenFEMA, CAL FIRE DINS</div></div></div>
      <div class="row"><div class="num">20</div><div><div class="what">public and live data feeds in use, from FEMA, NOAA, USGS, NASA, USACE and NC OneMap</div><div class="src">Every source and licence on the Sources page</div></div></div></div>`;
    o.rows = [...L.querySelectorAll(".row")];
  } else if (s.kind === "why") {
    L.innerHTML = `<div class="center" style="padding:0 180px"><div class="quote">“FEMA validates damage, it does not identify damage.”</div>
      <div class="src" style="margin-top:22px">FEMA Preliminary Damage Assessment Guide, 2025</div>
      <div class="lede" style="margin-top:56px;max-width:1300px">Finding it is the county’s job. NC Recon finds it building by building, in the format the state asks for.</div></div>`;
    o.parts = [...L.querySelectorAll(".quote,.src,.lede")];
  } else if (s.kind === "end") {
    L.innerHTML = `<div class="center"><div class="logo">${LOGO}</div><div class="big">NC Recon</div>
      <div class="lede">Free and open source. Your data stays with your county.</div>
      <div class="url">ncrecon.com</div><div class="fine">Decision support, not an official damage assessment. Verify on the ground.</div></div>`;
  } else if (s.kind === "intro") {
    o.i = img(DATA.imgs[s.img], "cap"); L.appendChild(o.i);
    const d = document.createElement("div"); d.style.cssText = "position:absolute;inset:0;background:rgba(13,16,18,.72)"; L.appendChild(d);
    const c = document.createElement("div"); c.className = "center";
    c.innerHTML = `<div class="logo">${LOGO}</div><div class="big">NC Recon</div><div class="lede">Free damage assessment for North Carolina counties</div>`;
    L.appendChild(c);
  } else if (s.kind === "orbit") {
    o.i = img(DATA.orbit[0], "cap"); L.appendChild(o.i);
    o.frames = DATA.orbit.map(u => img(u));
    L.insertAdjacentHTML("beforeend", caption(s));
  } else if (s.kind === "phone") {
    const bg = document.createElement("div"); bg.style.cssText = "position:absolute;inset:0;background:radial-gradient(ellipse at 50% 35%,#1E2427,#0D1012 70%)"; L.appendChild(bg);
    o.i = img(DATA.imgs[s.img], "phone"); L.appendChild(o.i); L.classList.add("phone-cap");
    L.insertAdjacentHTML("beforeend", caption(s));
  } else if (s.kind === "wipe") {
    o.i = img(DATA.imgs[s.img], "cap"); L.appendChild(o.i);
    o.w = document.createElement("div"); o.w.style.cssText = "position:absolute;inset:0;overflow:hidden"; L.appendChild(o.w);
    o.i2 = img(DATA.imgs[s.img2], "cap"); o.w.appendChild(o.i2);
    o.line = document.createElement("div"); o.line.className = "wipeline"; L.appendChild(o.line);
    L.insertAdjacentHTML("beforeend", `<div class="tag" style="left:40px">Before · 2023</div><div class="tag" style="right:40px">After · spring 2025</div>`);
    L.insertAdjacentHTML("beforeend", caption(s));
  } else {
    o.i = img(DATA.imgs[s.img], "cap"); L.appendChild(o.i);
    L.insertAdjacentHTML("beforeend", caption(s));
  }
  layers.push(o);
}
function place(i, v) {           // v = [cx, cy, zoom]; the capture is 2x the frame
  const iw = i.naturalWidth || 3840, ih = i.naturalHeight || 2160;
  const base = Math.max(DATA.W / iw, DATA.H / ih), sc = base * v[2];
  const w = iw * sc, h = ih * sc;
  const x = clamp(DATA.W / 2 - v[0] * w, DATA.W - w, 0), y = clamp(DATA.H / 2 - v[1] * h, DATA.H - h, 0);
  i.style.transform = `translate(${x}px,${y}px) scale(${sc})`;
}
window.DURATION = DATA.dur;
window.READY = Promise.all(loads);
window.render = async (t) => {
  for (const o of layers) {
    const s = o.s, a = s.t, z = s.t + s.d;
    const inA = clamp((t - a + DATA.xf) / DATA.xf, 0, 1), out = clamp((z + DATA.xf - t) / DATA.xf, 0, 1);
    const op = s === DATA.scenes[0] ? (t < z ? 1 : out) : Math.min(inA, s === DATA.scenes.at(-1) ? 1 : out);
    o.L.style.opacity = op;
    if (op <= 0) continue;
    const k = ease(clamp((t - a) / s.d, 0, 1));
    if (s.a && o.i && s.kind !== "phone") place(o.i, [lerp(s.a[0], s.b[0], k), lerp(s.a[1], s.b[1], k), lerp(s.a[2], s.b[2], k)]);
    if (s.kind === "wipe") {
      place(o.i2, [lerp(s.a[0], s.b[0], k), lerp(s.a[1], s.b[1], k), lerp(s.a[2], s.b[2], k)]);
      const p = clamp((t - a - 1.0) / (s.d - 2.2), 0, 1), x = DATA.W * (1 - ease(p));
      o.w.style.clipPath = `inset(0 0 0 ${x}px)`; o.line.style.left = (x - 1.5) + "px"; o.line.style.opacity = p > 0 && p < 1 ? 1 : 0;
    }
    if (s.kind === "orbit") {
      const n = o.frames.length, fi = Math.min(n - 1, Math.floor(clamp((t - a) / s.d, 0, .999) * n));
      if (o.i.src !== o.frames[fi].src) o.i.src = o.frames[fi].src;
      o.i.style.transform = `scale(1)`;
    }
    if (s.kind === "phone") { const sc = lerp(1.0, 1.04, k); o.i.style.transform = `scale(${sc})`; }
    if (s.kind === "why") o.parts.forEach((r, j) => { const kk = clamp((t - a - 0.3 - [0, 0.9, 1.9][j]) / 0.6, 0, 1); r.style.opacity = kk; });
    if (s.kind === "creds") o.rows.forEach((r, j) => { const kk = clamp((t - a - 0.4 - j * 1.6) / 0.6, 0, 1);
      r.style.opacity = kk; r.style.transform = `translateY(${(1 - ease(kk)) * 24}px)`; });
    const cap = o.L.querySelector(".cap-text");
    if (cap) { const kk = clamp((t - a - 0.25) / 0.5, 0, 1); cap.style.opacity = kk; cap.style.transform = `translateY(${(1 - ease(kk)) * 18}px)`; }
  }
  if (layers.some(o => o.s.kind === "orbit")) { const o = layers.find(o => o.s.kind === "orbit"); if (o.i.decode) await o.i.decode().catch(() => {}); }
};
</script></body></html>"""

if __name__ == "__main__":
    main()
