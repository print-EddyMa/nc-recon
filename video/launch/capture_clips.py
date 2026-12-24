"""The three looping clips on ncrecon.com's Before / During / After cards:
`python3 video/launch/capture_clips.py --base http://localhost:8098/app`.

Drives the built app on a scratch copy of the live data (nothing written to the
live server; building views use the TUNE area Swannanoa only), takes one
screenshot per frame, and writes site/assets/web/clips/{before,during,after}
as 960x540 H.264 loops with a poster each.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
OUT = os.path.join(ROOT, "site", "assets", "web", "clips")
FPS = 15

JS = r"""
import puppeteer from "puppeteer-core";
import { mkdirSync } from "node:fs";
const [,, base, out] = process.argv;
const b = await puppeteer.launch({ executablePath: "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", headless: true,
  args: ["--no-sandbox", "--hide-scrollbars", "--force-color-profile=srgb", "--use-angle=metal", "--enable-gpu"] });
const sleep = ms => new Promise(r => setTimeout(r, ms));
async function page(w, h, dpr) {
  const p = await (await b.createBrowserContext()).newPage();
  await p.setViewport({ width: w, height: h, deviceScaleFactor: dpr });
  await p.emulateMediaFeatures([{ name: "prefers-color-scheme", value: "dark" }]);
  return p;
}
function film(p, name, clip) {
  let n = 0; mkdirSync(`${out}/${name}`, { recursive: true });
  return async (frames = 1) => { const f = n; const buf = await p.screenshot({ path: `${out}/${name}/${String(n++).padStart(4, "0")}.png`, clip });
    for (let i = 1; i < frames; i++) await (await import("node:fs/promises")).writeFile(`${out}/${name}/${String(n++).padStart(4, "0")}.png`, buf); return f; };
}
const press = (p, t) => p.evaluate(t => [...document.querySelectorAll("button,[role=tab],summary")].find(e => (e.innerText || "").trim().startsWith(t))?.click(), t);
const ease = t => t < .5 ? 2 * t * t : 1 - (-2 * t + 2) ** 2 / 2;
await Promise.all([
  (async () => { // one county after another: buildings, value, past disasters
    const p = await page(800, 498, 2), s = film(p, "before", { x: 0, y: 48, width: 800, height: 450 });
    await p.goto(base + "/#/county/37021", { waitUntil: "networkidle2" });
    for (const f of ["37021", "37111", "37121", "37199"]) { await p.select("select", f); await sleep(2200); await s(Math.round(FPS_ * 1.5)); }
    await p.close(); })(),
  (async () => { // the divider crosses the same ground, before and after
    const p = await page(1500, 800, 1.5); await p.goto(base + "/#/ops/swannanoa", { waitUntil: "networkidle2" }); await sleep(6000);
    await press(p, "Swipe"); await sleep(5000);
    const r = await p.evaluate(() => { const c = document.querySelector("[aria-label='Damage map']").getBoundingClientRect(); return { x: c.x, y: c.y, w: c.width, h: c.height }; });
    const w = Math.min(r.w, r.h * 16 / 9), clip = { x: r.x + (r.w - w) / 2, y: r.y + (r.h - w * 9 / 16) / 2, width: w, height: w * 9 / 16 };
    await p.addStyleTag({ content: ".panel,.maplibregl-ctrl{visibility:hidden!important}" });
    const s = film(p, "during", clip), k = await (await p.$("[role=slider]")).boundingBox(); const y = k.y + k.height / 2;
    let x = k.x + k.width / 2; await p.mouse.move(x, y); await p.mouse.down();
    const lo = clip.x + w * .12, hi = clip.x + w * .88, N = FPS_ * 3;
    await p.mouse.move(lo, y); await sleep(300); await s(8);
    for (let i = 1; i <= N; i++) { await p.mouse.move(lo + (hi - lo) * ease(i / N), y); await s(); } await s(8);
    for (let i = 1; i <= N; i++) { await p.mouse.move(hi + (lo - hi) * ease(i / N), y); await s(); }
    await p.mouse.up(); await p.close(); })(),
  (async () => { // the area's figures, then who is cut off and what to do
    const p = await page(1290, 768, 1.5), s = film(p, "after", { x: 330, y: 48, width: 960, height: 540 });
    await p.goto(base + "/#/ops/swannanoa", { waitUntil: "networkidle2" }); await sleep(7000); await s(FPS_ * 2);
    await press(p, "Respond"); await sleep(4000); await s(FPS_ * 2); await press(p, "Brief"); await sleep(3000); await s(FPS_ * 2); await p.close(); })(),
]);
await b.close();
""".replace("FPS_", str(FPS))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    base = ap.parse_args().base.rstrip("/")
    tmp = tempfile.mkdtemp()
    try:
        # puppeteer-core is a dev tool of web/
        js = os.path.join(ROOT, "web", ".capture_clips.mjs")
        with open(js, "w") as fh:
            fh.write(JS)
        try:
            subprocess.run(["node", js, base, tmp], check=True)
        finally:
            os.remove(js)
        for name in ("before", "during", "after"):
            src = os.path.join(tmp, name, "%04d.png")
            vf = "scale=960:540:flags=lanczos,format=yuv420p"
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(FPS), "-i", src, "-vf", vf, "-c:v", "libx264",
                            "-preset", "slow", "-crf", "25", "-movflags", "+faststart", "-an", os.path.join(OUT, name + ".mp4")], check=True)
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", os.path.join(tmp, name, "0000.png"), "-vf", "scale=960:540:flags=lanczos",
                            "-q:v", "4", os.path.join(OUT, name + ".jpg")], check=True)
            print(name, os.path.getsize(os.path.join(OUT, name + ".mp4")) // 1024, "KB")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
