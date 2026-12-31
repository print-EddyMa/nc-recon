/* Keep the app and the maps of a visit list on this phone (public/sw.js), so
 * the list opens again without signal. */
import { useEffect, useState } from "react";
import { GROUND_TILES } from "./ground";

const Z = 16; // the closest the aerial tiles go
const tile = (lon: number, lat: number): [number, number] => {
  const n = 2 ** Z;
  const r = (lat * Math.PI) / 180;
  return [Math.floor(((lon + 180) / 360) * n), Math.floor(((1 - Math.asinh(Math.tan(r)) / Math.PI) / 2) * n)];
};
/** The aerial tiles around each home: about 200 m each way. */
function tilesOf(homes: { lon: number; lat: number }[]): string[] {
  const out = new Set<string>();
  for (const h of homes) {
    const dx = 200 / (111320 * Math.cos((h.lat * Math.PI) / 180));
    const [x0, y0] = tile(h.lon - dx, h.lat + 0.0018);
    const [x1, y1] = tile(h.lon + dx, h.lat - 0.0018);
    for (let x = x0; x <= x1; x++) for (let y = y0; y <= y1; y++) out.add(GROUND_TILES.replace("{z}", String(Z)).replace("{y}", String(y)).replace("{x}", String(x)));
  }
  return [...out].slice(0, 1200);
}

/** null while working or when this browser cannot; true once the list opens without signal. */
export function useKept(homes: { id: string; lon: number; lat: number }[]): boolean | null {
  const [kept, setKept] = useState<boolean | null>(null);
  const key = homes.map((h) => h.id).join();
  useEffect(() => {
    if (!key || !import.meta.env.PROD || !("serviceWorker" in navigator)) return;
    let live = true;
    void (async () => {
      try {
        await navigator.serviceWorker.register(`${import.meta.env.BASE_URL}sw.js`);
        const reg = await navigator.serviceWorker.ready;
        void navigator.storage?.persist?.();
        await new Promise((r) => setTimeout(r, 4000)); // let the map and its fonts load, so they are on the list below
        const seen = performance.getEntriesByType("resource").map((e) => e.name.split("#")[0]);
        const app = [...new Set(seen.filter((u) => u.startsWith(new URL(`${import.meta.env.BASE_URL}assets/`, location.href).href)))];
        const style = seen.filter((u) => /cartocdn\.com/.test(u) && !/\/\d+\/\d+\/\d+(\.\w+)?(\?|$)/.test(u));
        const ch = new MessageChannel();
        ch.port1.onmessage = (e: MessageEvent<{ app: number }>) => live && setKept(e.data.app === 0);
        reg.active?.postMessage({ app, maps: [...new Set([...style, ...tilesOf(homes)])] }, [ch.port2]);
      } catch {
        if (live) setKept(false);
      }
    })();
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- the homes only change when their ids do
  }, [key]);
  return kept;
}
