/** Ordinary aerial imagery around an assessed square: USGS The National Map,
 * public domain, not from the event. Dimmed so the assessment stands out. */
export const GROUND_TILES =
  "https://basemap.nationalmap.gov/arcgis/rest/services/USGSImageryOnly/MapServer/tile/{z}/{y}/{x}";
export const GROUND_PAINT = {
  "raster-fade-duration": 0,
  "raster-saturation": -0.65,
  "raster-brightness-max": 0.5,
  "raster-opacity": 0.85,
};
