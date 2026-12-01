// ─── SERVICE AREA ────────────────────────────────────────────────────────────
// Mirrors backend/app/core/service_area.py: hubs and delivery points must be in India. A point outside is a data-entry
// mistake (swapped latitude/longitude, a typo) that would otherwise turn a city trip into a "560-hour" route.
export const SERVICE_AREA = { name: 'India', south: 6.5, north: 37.5, west: 68.0, east: 97.5 }

const inside = (lat: number, lon: number) =>
  lat >= SERVICE_AREA.south && lat <= SERVICE_AREA.north && lon >= SERVICE_AREA.west && lon <= SERVICE_AREA.east

/** null when the point is usable, otherwise what is probably wrong with it. */
export function outsideReason(lat: number | null | undefined, lon: number | null | undefined, what = 'This location'): string | null {
  if (lat == null || lon == null || !Number.isFinite(lat) || !Number.isFinite(lon)) return `${what} is not set: search the address or drop the pin on the map.`
  if (inside(lat, lon)) return null
  const where = `(${lat.toFixed(4)}, ${lon.toFixed(4)})`
  if (inside(lon, lat)) return `${what} ${where} is outside ${SERVICE_AREA.name}: latitude and longitude look swapped.`
  return `${what} ${where} is outside ${SERVICE_AREA.name}. Search the address or drop the pin on the map.`
}

/** Straight-line distance in km (haversine). */
export function straightKm(a: [number, number], b: [number, number]): number {
  const R = 6371, rad = Math.PI / 180
  const dLat = (b[0] - a[0]) * rad, dLon = (b[1] - a[1]) * rad
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(a[0] * rad) * Math.cos(b[0] * rad) * Math.sin(dLon / 2) ** 2
  return 2 * R * Math.asin(Math.sqrt(h))
}

/** Farther than this from its hub (straight line), a delivery can't be a same-day trip: one of the two points is wrong. */
export const MAX_HUB_REACH_KM = 400
