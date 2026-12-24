// Plain geometry on GeoJSON, good enough for "is this place in that county".

/** centroid of any geometry's vertices, for a fly-to */
export function centroidOf(geom: GeoJSON.Geometry): [number, number] | null {
  const b = bboxOf([geom]);
  if (!b) return null;
  let x = 0;
  let y = 0;
  let n = 0;
  walk(geom, (p) => {
    x += p[0];
    y += p[1];
    n++;
  });
  return n ? [x / n, y / n] : null;
}

function walk(geom: GeoJSON.Geometry, f: (p: [number, number]) => void) {
  const go = (c: unknown): void => {
    if (!Array.isArray(c)) return;
    if (typeof c[0] === "number" && typeof c[1] === "number") f(c as [number, number]);
    else c.forEach(go);
  };
  if ("coordinates" in geom) go(geom.coordinates);
}

export function bboxOf(geoms: GeoJSON.Geometry[]): [number, number, number, number] | null {
  let b: [number, number, number, number] | null = null;
  for (const g of geoms)
    walk(g, ([x, y]) => {
      b = b ? [Math.min(b[0], x), Math.min(b[1], y), Math.max(b[2], x), Math.max(b[3], y)] : [x, y, x, y];
    });
  return b;
}

/** a point inside a polygon or multipolygon, holes respected */
export function contains(geom: GeoJSON.Geometry, [x, y]: [number, number]): boolean {
  const polys = geom.type === "Polygon" ? [geom.coordinates] : geom.type === "MultiPolygon" ? geom.coordinates : [];
  return polys.some((rings) => {
    let inside = false;
    for (const ring of rings)
      for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
        const [xi, yi] = ring[i];
        const [xj, yj] = ring[j];
        if (yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) inside = !inside;
      }
    return inside;
  });
}

/** two areas share ground: a corner of one is inside the other */
export function overlaps(a: GeoJSON.Geometry, b: GeoJSON.Geometry): boolean {
  let hit = false;
  walk(a, (p) => {
    if (!hit && contains(b, p)) hit = true;
  });
  if (!hit)
    walk(b, (p) => {
      if (!hit && contains(a, p)) hit = true;
    });
  return hit;
}

export const miles = ([x1, y1]: [number, number], [x2, y2]: [number, number]) =>
  Math.hypot((x2 - x1) * 69.17 * Math.cos((((y1 + y2) / 2) * Math.PI) / 180), (y2 - y1) * 69.05);
