// The home page's own opening and dive, one exact picture at a time: `node video/launch/capture_v9_stage.mjs [stills]`.
// Runs web/home/scene/stage.ts unchanged on a clock this script owns (performance, Date, timers, animation frames).
import { createRequire } from "node:module";
import { createServer } from "node:http";
import { mkdirSync, readFileSync, existsSync } from "node:fs";
import { extname, join } from "node:path";
import { fileURLToPath } from "node:url";
const root = fileURLToPath(new URL("../..", import.meta.url));
const req = createRequire(root + "web/package.json");
const puppeteer = req("puppeteer-core");
const { build } = req("vite");
const stills = process.argv[2] === "stills";
const out = root + "video/launch/assets/v9/stage"; mkdirSync(out, { recursive: true });
const lib = root + "video/launch/build/stage9";
await build({ root: root + "web", configFile: false, logLevel: "error", publicDir: false, build: { outDir: lib, emptyOutDir: false, lib: { entry: root + "web/home/scene/stage.ts", formats: ["es"], fileName: () => "stage.js" } } });
const types = { ".js": "text/javascript", ".webp": "image/webp", ".json": "application/json", ".html": "text/html" };
const html = `<!doctype html><style>html,body{margin:0;background:#04070A;overflow:hidden}div,canvas{width:1920px;height:1080px;display:block}</style><div><canvas id="c"></canvas></div>
<script>
let T=1000,id=0;const raf=new Map(),tm=new Map(),D0=Date.now();
window.realRaf=requestAnimationFrame.bind(window);
performance.now=()=>T;Date.now=()=>D0+T;
window.requestAnimationFrame=f=>(raf.set(++id,f),id);window.cancelAnimationFrame=i=>raf.delete(i);
window.setTimeout=(f,ms=0,...a)=>(tm.set(++id,{at:T+ms,f,a}),id);window.clearTimeout=i=>tm.delete(i);
window.tick=dt=>{T+=dt;for(const[i,x]of[...tm])if(x.at<=T){tm.delete(i);x.f(...x.a)}const q=[...raf.values()];raf.clear();for(const f of q)f(T)};
</script><script type="module">import{Stage}from"/lib/stage.js";window.Stage=Stage;window.go=1</script>`;
const srv = createServer((q, r) => {
  const u = decodeURIComponent(q.url.split("?")[0]);
  if (u === "/") return r.writeHead(200, { "content-type": "text/html" }).end(html);
  const f = u.startsWith("/lib/") ? join(lib, u.slice(5)) : join(root, "site", u);
  if (!existsSync(f)) return r.writeHead(404).end();
  r.writeHead(200, { "content-type": types[extname(f)] ?? "application/octet-stream" }).end(readFileSync(f));
}).listen(0, "127.0.0.1");
await new Promise((ok) => srv.once("listening", ok));
const br = await puppeteer.launch({ executablePath: "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", headless: true, args: ["--no-sandbox", "--hide-scrollbars", "--force-color-profile=srgb", "--use-angle=metal", "--enable-gpu", "--ignore-gpu-blocklist"] });
const p = await br.newPage(); p.on("pageerror", (e) => console.log("page", e.message)); p.on("console", (m) => m.type() === "error" && console.log(m.text()));
await p.setViewport({ width: 1920, height: 1080, deviceScaleFactor: 1 });
await p.goto(`http://127.0.0.1:${srv.address().port}/`); await p.waitForFunction("window.go");
await p.evaluate(async () => {
  const s = (window.s = new Stage(document.getElementById("c")));
  await s.load(true); await s.valley.load(); s.earth.loadNest();
  await s.earth.loadCounties().catch(() => {});
  s.start(true); s.open(() => {}); s.intro.t = 0.54;
});
// the pictures arrive in real time while the film's clock stands still
for (let i = 0; i < 300; i++) { if (await p.evaluate(() => window.s.intro.all)) break; await new Promise((r) => setTimeout(r, 100)); }
await new Promise((r) => setTimeout(r, 2500));
await p.evaluate(() => { s.intro.t = 0.6; });
const FPS = 60, RATE = 1.27;   // film seconds to scene seconds
const CUES = { 186: "storm", 246: "state", 400: "street" };   // by film picture
const N = 640; const t0 = Date.now();
for (let f = 0; f < N; f++) {
  await p.evaluate((c, dt) => { if (c) s.go(c); tick(dt); }, CUES[f] ?? "", (1000 / FPS) * RATE);
  await p.evaluate(() => Promise.resolve());
  if (stills ? f % 32 === 0 : true) await p.screenshot({ path: `${out}/${String(f).padStart(4, "0")}.jpg`, type: "jpeg", quality: 95 });
}
console.log("done", N, ((Date.now() - t0) / 1000).toFixed(0) + " s");
process.exit(0);
