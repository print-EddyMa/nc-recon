// Screens for the 30 s film: `node video/launch/capture_v9.mjs <base> <part,...>` (run from web/, for puppeteer-core).
// Every step is driven by state, never by the clock: one typed letter or one camera pose per picture.
import { createRequire } from "node:module";
import { mkdirSync } from "node:fs";
import { fileURLToPath } from "node:url";
const root = fileURLToPath(new URL("../..", import.meta.url));
const puppeteer = createRequire(root + "web/package.json")("puppeteer-core");
const [, , base, parts] = process.argv;
const want = (k) => parts.split(",").includes(k);
const out = root + "video/launch/assets/v9";
const w = (ms) => new Promise((r) => setTimeout(r, ms));
const br = await puppeteer.launch({ executablePath: "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", headless: true, args: ["--no-sandbox", "--hide-scrollbars", "--force-color-profile=srgb", "--use-angle=metal", "--enable-gpu"] });
async function page(vw = 1600, vh = 900, dpr = 2, mobile = false) {
  const p = await br.newPage();
  await p.setViewport({ width: vw, height: vh, deviceScaleFactor: dpr, isMobile: mobile, hasTouch: mobile });
  await p.emulateMediaFeatures([{ name: "prefers-color-scheme", value: "dark" }]);
  return p;
}
const idle = (p, ms = 12000) => p.evaluate((ms) => new Promise((r) => {
  const m = window.__ttMap; if (!m) return r(0); let d = 0; const f = () => { if (!d) { d = 1; setTimeout(r, 60); } };
  if (m.loaded() && m.areTilesLoaded()) f(); else m.once("idle", f); setTimeout(f, ms); }), ms);
async function open(p, h, text) {
  await p.goto("about:blank"); await p.goto(base + "?rec=1" + h, { waitUntil: "load" });
  await p.waitForFunction(() => window.__ttMap?.loaded(), { timeout: 40000 }).catch(() => console.log("map slow", h));
  if (text) await p.waitForFunction((t) => document.body.innerText.includes(t), { timeout: 30000 }, text).catch(() => console.log("no text", text));
  await w(2500); await idle(p);
}
const shot = async (p, n, clip) => { await p.screenshot({ path: `${out}/${n}.jpg`, type: "jpeg", quality: 95, ...(clip ? { clip } : {}) }); };
const click = (p, t) => p.evaluate((t) => { const e = [...document.querySelectorAll("button,a,[role=tab],summary,label")].find((x) => x.offsetParent && (x.innerText || x.ariaLabel || "").trim().startsWith(t)); e?.click(); if (!e) console.log("missing " + t); return !!e; }, t);
const seq = (n) => { mkdirSync(`${out}/${n}`, { recursive: true }); let i = 0; return () => `${n}/${String(i++).padStart(4, "0")}`; };

if (want("now")) {
  const p = await page(); await open(p, "#/", "Flood"); await w(5000); await idle(p); await shot(p, "now"); console.log("now");
  // the search, a letter at a time, then what it opens
  for (const [n, q, wait] of [["helene", "helene", "Hurricane Helene"], ["floyd", "floyd 1999", "Floyd"], ["swan", "swannanoa", "Swannanoa"]]) {
    await open(p, "#/", "Flood"); const next = seq("type_" + n); await p.focus("input[role=combobox]"); await w(1500); await shot(p, next());
    for (const c of q) { await p.keyboard.type(c); await w(c === q.at(-1) ? 2500 : 260); await shot(p, next()); }
    await p.keyboard.press("Enter"); await w(4500); await idle(p); await shot(p, "open_" + n); console.log(n, await p.evaluate(() => location.hash));
  }
}
if (want("area")) {
  const p = await page(); await open(p, "#/ops/swannanoa", "Buildings read"); await w(2500); await shot(p, "area");
  await click(p, "Before"); await w(2500); await idle(p); await shot(p, "area_before"); await click(p, "After"); await w(1500);
  for (const s of ["Response plan", "People and needs"]) { await click(p, s); await w(3500); await p.evaluate((s) => [...document.querySelectorAll("summary,button")].find((x) => x.innerText.trim().startsWith(s))?.scrollIntoView({ block: "start" }), s); await w(900); await idle(p); await shot(p, s === "Response plan" ? "plan" : "people"); await click(p, s); await w(500); }
  await click(p, "Export"); await w(1200); await shot(p, "export"); await p.keyboard.press("Escape");
  await click(p, "Review"); await w(3000); await shot(p, "review");
  await open(p, "#/county/37021", "Buncombe"); await w(3500); await shot(p, "county");
  console.log("area", await p.evaluate(() => location.hash + document.body.innerText.slice(0, 200).replace(/\n/g, " | ")));
}
// one camera move over the 3D buildings, with every level showing (orbit) or none (orbit0)
for (const k of ["orbit", "orbit0"]) if (want(k)) {
  const p = await page(2420, 1240, 1); await open(p, "#/ops/swannanoa", "Buildings read"); await click(p, "3D"); await w(3000);
  if (k === "orbit0") for (const l of ["No damage", "Affected", "Minor", "Major", "Destroyed", "Not assessed"]) { await click(p, l); await w(120); }
  const clip = await p.evaluate(() => {
    const c = document.querySelector("canvas.maplibregl-canvas").getBoundingClientRect();
    for (const e of document.querySelectorAll("*")) { const r = e.getBoundingClientRect(); if (!e.querySelector("canvas") && e.tagName !== "CANVAS" && r.left < c.right - 2 && r.top >= c.top && r.width && r.right <= c.right + 2) e.style.visibility = "hidden"; }
    return { x: Math.round(c.left + (c.width - 1920) / 2), y: Math.round(c.top + (c.height - 1080) / 2), width: 1920, height: 1080, w: c.width, h: c.height }; });
  console.log(k, JSON.stringify(clip)); const next = seq(k), N = 180;
  const only = process.argv[4] ? process.argv[4].split(",").map(Number) : null;
  for (let i = 0; i < N; i++) {
    const n = next(); if (only && !only.includes(i)) continue;
    const u = i / (N - 1), e = u * u * (3 - 2 * u);
    await p.evaluate((u, e) => window.__ttMap.jumpTo({ center: [-82.4008 + 0.0022 * u, 35.5988 + 0.0010 * u], zoom: 16.15 + 0.75 * e, pitch: 62 - 5 * u, bearing: -58 + 62 * u }), u, e);
    for (let k = 0; k < 40; k++) { await idle(p, 1500); if (await p.evaluate(() => window.__ttMap.areTilesLoaded() && window.__ttMap.loaded())) break; }
    await shot(p, n, { x: clip.x, y: clip.y, width: 1920, height: 1080 });
  }
}
// a phone report with no signal, as an inspector would file it (scratch server; the photo is DVIDS 943308, public domain)
if (want("field")) {
  await br.defaultBrowserContext().overridePermissions(new URL(base).origin, ["geolocation"]);
  const p = await page(390, 844, 3, true); await p.setGeolocation({ latitude: 35.6002, longitude: -82.3992, accuracy: 6 });
  await p.goto(base + "#/field"); await w(5000);
  await p.evaluate(() => { for (const e of document.querySelectorAll("span,p,div,button")) if (/^local development/.test(e.innerText || "")) e.style.visibility = "hidden"; });
  await shot(p, "field_0");
  await p.setOfflineMode(true); await w(600);
  await (await p.$("input[type=file]")).uploadFile(root + "video/launch/assets/v5/dv/DOD_110675946_026.jpg"); await w(1500); await shot(p, "field_1");
  await click(p, "Single-family home"); await w(300); await shot(p, "field_2");
  await click(p, "Major"); await w(300);
  await p.evaluate(() => [...document.querySelectorAll("button")].find((b) => /Save report/.test(b.innerText)).scrollIntoView({ block: "end" })); await w(400); await shot(p, "field_3");
  await click(p, "Save report"); await w(900); await shot(p, "field_4");
  console.log("field", await p.evaluate(() => document.querySelector("[data-sonner-toast]")?.innerText));
}
setTimeout(() => process.exit(0), 1500); await br.close(); process.exit(0);
