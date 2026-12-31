// node deploy/cloudflare/worker.test.mjs : the Worker's own rules, with a stub server behind it
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
const src = readFileSync(new URL("./worker.js", import.meta.url), "utf8");
const worker = (await import("data:text/javascript;base64," + Buffer.from(src).toString("base64"))).default;

let seen;
const env = {
  NCR_PROXY_SECRET: "s", NCR_VPC_ORIGIN: "http://10.0.0.1:8100",
  API: { fetch: async (u, init) => { seen = { url: String(u), ...init, text: init.body ? await new Response(init.body).text() : null }; return new Response("ok"); } },
  ASSETS: { fetch: async (r) => new URL(r.url).pathname === "/app" ? new Response(null, { status: 307, headers: { location: "/app/" } }) : (r.url.includes("nope") ? new Response("no", { status: 404 }) : new Response("page")) },
};
const go = (path, init = {}, host = "https://ncrecon.com") => {
  seen = null;
  return worker.fetch(new Request(host + path, { ...init, ...(init.body ? { duplex: "half" } : {}) }), env);
};
const mine = { origin: "https://ncrecon.com", "sec-fetch-site": "same-origin", "cf-connecting-ip": "203.0.113.9", "x-ncr-client-ip": "1.1.1.1" };

let r = await go("/ops/labels", { method: "POST", body: '{"a":1}', headers: { ...mine, "content-type": "application/json" } });
assert.equal(r.status, 200); assert.equal(seen.text, '{"a":1}'); assert.equal(seen.method, "POST");
assert.equal(seen.headers.get("x-ncr-client-ip"), "203.0.113.9"); assert.equal(seen.headers.get("x-ncr-proxy"), "s");

const fd = new FormData(); fd.append("level", "major"); fd.append("photo", new Blob(["PHOTO"]), "p.jpg");
r = await go("/ops/field/reports", { method: "POST", body: fd, headers: mine });
assert.equal(r.status, 200); assert.match(seen.text, /PHOTO/); assert.match(seen.headers.get("content-type"), /multipart\/form-data; boundary=/);

r = await go("/ops/assess/abc", { method: "DELETE", headers: mine }); assert.equal(r.status, 200); assert.equal(seen.method, "DELETE");
r = await go("/ops/areas?x=1&y=2"); assert.equal(r.status, 200); assert.equal(seen.url, "http://10.0.0.1:8100/ops/areas?x=1&y=2");
r = await go("/ops/areas", { method: "HEAD" }); assert.equal(r.status, 200);
// scripts and other tools send no Origin: allowed, the server still decides
r = await go("/ops/labels", { method: "POST", body: "{}" }); assert.equal(r.status, 200);

for (const h of [{ origin: "https://evil.example" }, { origin: "null" }, { "sec-fetch-site": "cross-site" }]) {
  r = await go("/ops/labels", { method: "POST", body: "{}", headers: h });
  assert.equal(r.status, 403); assert.equal(seen, null);
}
r = await go("/ops/field/reports", { method: "POST", body: "x", headers: { ...mine, "content-length": String(18 * 1024 * 1024) } });
assert.equal(r.status, 413); assert.equal(seen, null);
r = await go("/ops/labels", { method: "PATCH", body: "{}", headers: mine }); assert.equal(r.status, 405);
r = await go("/app/", {}, "https://www.ncrecon.com"); assert.equal(r.status, 301); assert.equal(r.headers.get("location"), "https://ncrecon.com/app/");
for (const [from, path, to] of [
  ["http://ncrecon.com", "/", "https://ncrecon.com/"],
  ["http://www.ncrecon.com", "/video/?a=1", "https://ncrecon.com/video/?a=1"],
  ["http://ncrecon.com", "/ops/areas", "https://ncrecon.com/ops/areas"],
  ["https://ncrecon.com", "/app?x=1", "https://ncrecon.com/app/?x=1"],
]) {
  r = await go(path, {}, from); assert.equal(r.status, 301); assert.equal(r.headers.get("location"), to); assert.equal(seen, null);
}
r = await go("/ops/labels", { method: "POST", body: "{}" }, "http://ncrecon.com"); assert.equal(r.status, 308); assert.equal(seen, null);
r = await go("/about"); assert.equal(r.headers.get("location"), "https://ncrecon.com/");
assert.equal(await (await go("/app/")).text(), "page");
assert.match((await go("/app/assets/a-1.js")).headers.get("cache-control"), /immutable/);
assert.match((await go("/assets/home/a-1.js")).headers.get("cache-control"), /immutable/);
assert.equal((await go("/assets/home/nope.js")).headers.get("cache-control"), "no-store");
assert.equal((await go("/app/assets/nope.js")).headers.get("cache-control"), "no-store");
// a film in pieces, over chunks of 7 bytes
env.NCR_FILMS = { "/film/a.mp4": 50 };
const film = Uint8Array.from({ length: 50 }, (_, i) => i);
env.ASSETS = { fetch: async () => new Response(new ReadableStream({ start(c) { for (let i = 0; i < 50; i += 7) c.enqueue(film.slice(i, i + 7)); c.close(); } }), { headers: { "content-type": "video/mp4", etag: '"a"' } }) };
for (const [range, status, a, b] of [["bytes=0-1", 206, 0, 1], ["bytes=5-20", 206, 5, 20], ["bytes=14-20", 206, 14, 20], ["bytes=40-", 206, 40, 49], ["bytes=-3", 206, 47, 49], ["bytes=48-999", 206, 48, 49], [null, 200, 0, 49], ["bytes=0-1,4-5", 200, 0, 49]]) {
  r = await go("/film/a.mp4", range ? { headers: { range } } : {});
  assert.equal(r.status, status, range); assert.equal(r.headers.get("accept-ranges"), "bytes");
  assert.deepEqual([...new Uint8Array(await r.arrayBuffer())], [...film.slice(a, b + 1)], range);
  if (status === 206) { assert.equal(r.headers.get("content-range"), `bytes ${a}-${b}/50`); assert.equal(r.headers.get("content-length"), String(b - a + 1)); }
}
r = await go("/film/a.mp4", { headers: { range: "bytes=50-" } }); assert.equal(r.status, 416);
r = await go("/film/a.mp4", { headers: { range: "bytes=0-1", "if-range": '"old"' } }); assert.equal(r.status, 200);
r = await go("/film/a.mp4", { headers: { range: "bytes=0-1", "if-range": '"a"' } }); assert.equal(r.status, 206);
console.log("worker ok");
