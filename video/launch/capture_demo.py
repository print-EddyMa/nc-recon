"""Capture NC Recon screens for the county demo video:
`python3 video/launch/capture_demo.py [--base http://localhost:5190] [--only area,review,...]`.

Runs against a scratch copy of the live data (the `ui-api` / `ui-web` entries in
.claude/launch.json, open access, nothing written to the live server). Building
views use the TUNE area Swannanoa only. The Recovery screen shows an incident
named "exercise-tabletop" seeded on the scratch server and labelled as an
exercise on screen.

Writes assets/demo/<name>.png (1920x1080 at 2x unless noted) and
assets/demo/orbit/NNNN.png.
"""
from __future__ import annotations

import argparse
import os
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
BUILD = os.path.join(HERE, "build")
OUT = os.path.join(HERE, "assets", "demo")
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

JS = r"""
import puppeteer from "puppeteer-core";
import { mkdirSync } from "node:fs";
const [,, base, site, out, only] = process.argv;
const want = k => !only || only.split(",").includes(k);
const browser = await puppeteer.launch({ executablePath: CHROME_PATH, headless: true,
  args: ["--no-sandbox", "--hide-scrollbars", "--force-color-profile=srgb", "--use-angle=metal", "--enable-gpu"] });
const sleep = ms => new Promise(r => setTimeout(r, ms));
async function newPage(w = 1920, h = 1080, dpr = 2, mobile = false) {
  const p = await browser.newPage();
  await p.setViewport({ width: w, height: h, deviceScaleFactor: dpr, isMobile: mobile, hasTouch: mobile });
  await p.emulateMediaFeatures([{ name: "prefers-color-scheme", value: "dark" }]);
  await p.evaluateOnNewDocument(() => { try {
    localStorage.setItem("terratriage:verifier", "Demo");
    localStorage.setItem("terratriage:labeler", "Demo");
    localStorage.removeItem("terratriage:responderToken");
  } catch {} });
  return p;
}
async function click(p, pred) {
  const ok = await p.evaluate((src) => { const f = new Function("e", "return " + src);
    const el = [...document.querySelectorAll("button,[role=tab],label,a,summary")].find(e => f(e)); if (el) { el.click(); return true; } return false; }, pred);
  if (!ok) console.log("not found:", pred);
  return ok;
}
const aria = s => `(e.getAttribute('aria-label')||e.title||'').startsWith(${JSON.stringify(s)})`;
const text = s => `(e.textContent||'').trim().startsWith(${JSON.stringify(s)})`;
async function idle(p, ms = 8000) { try { await p.waitForNetworkIdle({ idleTime: 700, timeout: ms }); } catch {} }
async function mapIdle(p, ms = 8000) {
  await p.evaluate(ms => new Promise(r => { const m = window.__ttMap; if (!m) return r();
    let done = false; const fin = () => { if (!done) { done = true; r(); } };
    if (m.loaded() && m.areTilesLoaded()) setTimeout(fin, 80); else m.once("idle", fin); setTimeout(fin, ms); }), ms);
}
async function shot(p, name) { await p.screenshot({ path: `${out}/${name}.png` }); console.log("wrote", name); }
async function openArea(p, area = "swannanoa") {
  await p.goto(base + "/?rec=1#/ops/" + area, { waitUntil: "networkidle2" }); await idle(p, 20000); await sleep(4000);
  await mapIdle(p);
}

if (want("home")) {
  const p = await newPage();
  await p.goto(site + "/", { waitUntil: "networkidle2" }); await sleep(2500);
  await shot(p, "home");
  await p.close();
}
if (want("overview")) {
  const p = await newPage();
  await p.goto(base + "/?rec=1#/", { waitUntil: "networkidle2" }); await idle(p, 15000); await sleep(4500); await mapIdle(p);
  await shot(p, "overview");
  await p.close();
}
if (want("area")) {
  const p = await newPage();
  await openArea(p);
  await shot(p, "area");
  await click(p, aria("Fold the legend")); await sleep(400);
  await p.evaluate(() => window.__ttMap && window.__ttMap.jumpTo({ center: [-82.3990, 35.6000], zoom: 16.6 }));
  await mapIdle(p); await sleep(1500);
  await shot(p, "after_zoom");
  await click(p, text("Before")); await sleep(1500); await mapIdle(p); await sleep(1500);
  await shot(p, "before_zoom");
  await click(p, text("After")); await sleep(800);
  await p.close();
}
if (want("tabs")) {
  const p = await newPage();
  await openArea(p);
  for (const [tab, name, wait] of [["Review", "review", 2500], ["Respond", "respond", 5000], ["People", "people", 2500], ["Brief", "brief", 4000]]) {
    await p.evaluate((t) => { const el = [...document.querySelectorAll("[role=tab]")].find(e => (e.textContent || "").trim().startsWith(t)); el && el.click(); }, tab);
    await sleep(wait); await mapIdle(p);
    await shot(p, name);
  }
  await p.evaluate(() => { const el = [...document.querySelectorAll("[role=tab]")].find(e => (e.textContent || "").trim().startsWith("Overview")); el && el.click(); });
  await sleep(1200);
  await click(p, aria("GeoJSON, CSV with USNG")); await sleep(1500);
  await shot(p, "export");
  await p.keyboard.press("Escape"); await sleep(500);
  await click(p, aria("More actions")); await sleep(1000);
  await shot(p, "packet");
  await p.close();
}
if (want("orbit")) {
  const p = await newPage(1920, 1080, 1);
  await openArea(p);
  await click(p, aria("Fold the legend")); await sleep(300);
  await click(p, text("3D")); await sleep(3000);
  mkdirSync(out + "/orbit", { recursive: true });
  const N = 150, c = [-82.3985, 35.6035];
  for (let i = 0; i < N; i++) {
    const k = i / (N - 1), e = k < .5 ? 2*k*k : 1 - Math.pow(-2*k+2, 2)/2;
    await p.evaluate((c, e) => window.__ttMap && window.__ttMap.jumpTo({ center: [c[0] - 0.004 + 0.008*e, c[1] - 0.001 + 0.002*e],
      zoom: 15.4 + 0.7*e, pitch: 60 - 4*e, bearing: -50 + 46*e }), c, e);
    await mapIdle(p);
    await p.screenshot({ path: `${out}/orbit/${String(i).padStart(4, "0")}.png` });
  }
  await p.close();
}
if (want("conditions")) {
  const p = await newPage();
  await p.goto(base + "/#/conditions", { waitUntil: "networkidle2" }); await idle(p, 20000); await sleep(4000);
  for (const l of ["Road closures", "DOT cameras", "Active fire"]) {
    await p.evaluate((l) => { const lab = [...document.querySelectorAll("label")].find(e => (e.textContent || "").trim().startsWith(l));
      const inp = lab && lab.querySelector("input"); if (inp && !inp.checked) inp.click(); }, l);
    await sleep(600);
  }
  await idle(p, 15000); await sleep(5000);
  await shot(p, "conditions");
  await p.close();
}
if (want("field")) {
  await browser.defaultBrowserContext().overridePermissions(base, ["geolocation"]);
  const p = await newPage(390, 844, 3, true);
  await p.setGeolocation({ latitude: 35.6002, longitude: -82.3992, accuracy: 8 });
  await p.goto(base + "/#/field", { waitUntil: "networkidle2" }); await idle(p); await sleep(4000);
  await shot(p, "field_phone");
  await p.close();
}
if (want("county")) {
  const p = await newPage();
  await p.goto(base + "/#/county", { waitUntil: "networkidle2" }); await idle(p); await sleep(2500);
  await shot(p, "baseline");
  await click(p, text("History")); await sleep(800);
  await p.evaluate(() => { const s = [...document.querySelectorAll("select")].find(s => [...s.options].some(o => o.value === "37021") && s.closest("details,section"));
    if (s) { s.value = "37021"; s.dispatchEvent(new Event("change", { bubbles: true })); } });
  await idle(p); await sleep(2500);
  await shot(p, "history");
  await p.evaluate(() => { const el = [...document.querySelectorAll("[role=tab]")].find(e => (e.textContent || "").trim().startsWith("Recovery")); el && el.click(); });
  await sleep(1200);
  await p.evaluate(() => { const s = [...document.querySelectorAll("select")].find(s => [...s.options].some(o => o.value === "exercise-tabletop"));
    if (s) { s.value = "exercise-tabletop"; s.dispatchEvent(new Event("change", { bubbles: true })); } });
  await idle(p); await sleep(2500);
  await shot(p, "recovery");
  await p.close();
}
if (want("sources")) {
  const p = await newPage();
  await p.goto(base + "/#/sources", { waitUntil: "networkidle2" }); await idle(p, 30000); await sleep(3000);
  await shot(p, "sources");
  await p.close();
}
await browser.close();
"""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:5190")
    ap.add_argument("--site", default="https://ncrecon.com")
    ap.add_argument("--only", default="")
    a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    os.makedirs(BUILD, exist_ok=True)
    js = os.path.join(BUILD, "capture_demo.mjs")
    with open(js, "w", encoding="utf-8") as fh:
        fh.write(JS.replace("CHROME_PATH", repr(CHROME)))
    link = os.path.join(BUILD, "node_modules")
    if not os.path.exists(link):
        os.symlink(os.path.join(ROOT, "web", "node_modules"), link)
    subprocess.run(["node", js, a.base, a.site, OUT, a.only], check=True)
    print(sorted(os.listdir(OUT)))


if __name__ == "__main__":
    main()
