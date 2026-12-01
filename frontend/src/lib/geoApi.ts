// ─── ADDRESS SEARCH ──────────────────────────────────────────────────────────
// Mirrors backend/app/api/v1/geo.py: address -> places with coordinates (OpenStreetMap's Nominatim, India only).
import { API_V1, fetchAuthToken } from './api'

export interface Place { label: string; latitude: number; longitude: number }

export class GeoSearchError extends Error {}

export const geoApi = {
  async search(query: string): Promise<Place[]> {
    const token = await fetchAuthToken('DISPATCHER')
    if (!token) throw new GeoSearchError('Address search needs the backend. Drop the pin on the map instead.')
    let res: Response
    try {
      res = await fetch(`${API_V1}/geo/search?${new URLSearchParams({ q: query })}`, { headers: { Authorization: `Bearer ${token}` } })
    } catch {
      throw new GeoSearchError('Address search isn\'t reachable. Drop the pin on the map instead.')
    }
    if (!res.ok) {
      const body = await res.json().catch(() => null)
      const detail = typeof body?.detail === 'string' ? body.detail : Array.isArray(body?.detail) ? body.detail[0]?.msg : null
      throw new GeoSearchError(detail || `Address search failed (${res.status}).`)
    }
    return res.json()
  },
}
