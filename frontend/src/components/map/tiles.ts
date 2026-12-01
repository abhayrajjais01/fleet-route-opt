// ─── BASEMAP ──────────────────────────────────────────────────────────────────
// OpenFreeMap vector tiles (free, no API key, no usage limits, OpenStreetMap data: the same roads the router
// follows), drawn with MapLibre GL inside Leaflet, so the map is sharp on every screen and labels stay readable at
// any zoom. Routes, markers and popups are still plain Leaflet layers on top.
//
// Falls back to standard OpenStreetMap raster tiles when the device has no WebGL, or when the vector style doesn't
// load within a few seconds, so a map is always shown. Set VITE_MAP_STYLE to use another MapLibre style URL.
import L from 'leaflet'

const STYLE_URL = (import.meta.env.VITE_MAP_STYLE as string | undefined) ?? 'https://tiles.openfreemap.org/styles/liberty'
const STYLE_TIMEOUT_MS = 8000
const VECTOR_ATTRIBUTION = '<a href="https://openfreemap.org" target="_blank" rel="noopener">OpenFreeMap</a> '
  + '&copy; <a href="https://www.openmaptiles.org/" target="_blank" rel="noopener">OpenMapTiles</a> '
  + 'Data from <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a>'

function webglAvailable(): boolean {
  try {
    const c = document.createElement('canvas')
    return !!(c.getContext('webgl2') || c.getContext('webgl'))
  } catch { return false }
}

function addRaster(map: L.Map): L.Layer {
  return L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxZoom: 19,
    className: 'fleet-basemap',
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
  }).addTo(map)
}

export function addBasemap(map: L.Map): void {
  if (!webglAvailable()) { addRaster(map); return }

  let removed = false
  map.once('unload', () => { removed = true })
  Promise.all([import('@maplibre/maplibre-gl-leaflet'), import('maplibre-gl'), import('maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url'),
    import('maplibre-gl/dist/maplibre-gl.css')])
    .then(([plugin, maplibre, worker]) => {
      if (removed) return
      // MapLibre finds its worker next to its own file, which a bundle moves: point it at the bundled worker.
      maplibre.setWorkerUrl(worker.default)
      const layer = plugin.maplibreGL({ style: STYLE_URL, attributionControl: false }) as L.Layer & { getMaplibreMap: () => { once: (e: string, f: () => void) => void } }
      ;(layer.options as L.LayerOptions).attribution = VECTOR_ATTRIBUTION
      layer.addTo(map)
      let loaded = false
      layer.getMaplibreMap().once('load', () => { loaded = true })
      window.setTimeout(() => {
        if (loaded || removed) return
        map.removeLayer(layer)      // style or tiles unreachable: show the raster map instead of a blank one
        addRaster(map)
      }, STYLE_TIMEOUT_MS)
    })
    .catch(() => { if (!removed) addRaster(map) })
}
