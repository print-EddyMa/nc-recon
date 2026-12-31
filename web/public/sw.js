/* Keeps the app on a crew's phone, so a visit list opens again without signal
 * after the tab is closed or the phone restarts. Only a phone with a visit
 * list installs this (src/lib/keep.ts). It never touches results or anything
 * from the server: those are kept by the app itself (src/lib/count.ts).
 * Online, the page always comes from the network, so a new version is never
 * held back. */
const APP = "ncr-app-1";
const MAPS = "ncr-maps-1";
const HOME = new URL("./", self.location).href;
const MAP_HOST = /(^|\.)(basemaps\.cartocdn\.com|basemap\.nationalmap\.gov)$/;
const TILE = /\/\d+\/\d+\/\d+(\.\w+)?$/;

self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (e) =>
  e.waitUntil(
    (async () => {
      for (const k of await caches.keys()) if (k.startsWith("ncr-") && ![APP, MAPS].includes(k)) await caches.delete(k);
      await self.clients.claim();
    })(),
  ),
);

const keep = async (name, url) => {
  const c = await caches.open(name);
  if (url !== HOME && (await c.match(url))) return true;
  try {
    const r = await fetch(url);
    if (!r.ok) return false;
    await c.put(url, r);
    return true;
  } catch {
    return !!(await c.match(url));
  }
};

/* { app: [urls the page is made of], maps: [tiles of the stops] } -> how many could not be kept */
self.addEventListener("message", (e) => {
  const { app = [], maps = [] } = e.data || {};
  e.waitUntil(
    (async () => {
      const missing = (await Promise.all([HOME, ...app].map((u) => keep(APP, u)))).filter((ok) => !ok).length;
      e.ports[0]?.postMessage({ app: missing });
      if (app.length && !missing) {
        const a = await caches.open(APP); // files of an older version, now replaced
        for (const r of await a.keys()) if (r.url !== HOME && !app.includes(r.url)) await a.delete(r);
      }
      const c = await caches.open(MAPS);
      const want = new Set(maps);
      for (const r of await c.keys()) if (TILE.test(new URL(r.url).pathname) && !want.has(r.url)) await c.delete(r);
      let left = 0;
      for (let i = 0; i < maps.length; i += 6) left += (await Promise.all(maps.slice(i, i + 6).map((u) => keep(MAPS, u)))).filter((ok) => !ok).length;
      e.ports[0]?.postMessage({ app: missing, maps: left });
    })(),
  );
});

const networkThen = async (name, key, req, save) => {
  const c = await caches.open(name);
  try {
    const r = await fetch(req, { signal: AbortSignal.timeout(8000) });
    if (r.ok && save) void c.put(key, r.clone());
    if (r.ok) return r;
    return (await c.match(key)) || r;
  } catch (err) {
    const had = await c.match(key);
    if (had) return had;
    throw err;
  }
};

self.addEventListener("fetch", (e) => {
  const req = e.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (req.mode === "navigate") {
    if (url.origin + url.pathname === HOME) e.respondWith(networkThen(APP, HOME, req, true));
  } else if (url.href.startsWith(HOME + "assets/")) {
    // built files have a hash in their name: the kept copy is always the right one
    e.respondWith(
      (async () => {
        const c = await caches.open(APP);
        const had = await c.match(url.href);
        if (had) return had;
        const r = await fetch(req);
        if (r.ok) await c.put(url.href, r.clone());
        return r;
      })(),
    );
  } else if (MAP_HOST.test(url.hostname)) {
    e.respondWith(networkThen(MAPS, url.href, req, !TILE.test(url.pathname)));
  }
});
