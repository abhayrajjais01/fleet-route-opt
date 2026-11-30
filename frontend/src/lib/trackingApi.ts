// ─── LIVE GPS (mirrors backend/app/api/v1/tracking.py) ───────────────────────
// The driver app shares the phone's position while the driver has "My location" on; Live Tracking reads the latest
// fresh position of every truck. Positions older than the server's freshness window are never returned as live.
import { API_V1 } from './api'

export interface LivePosition {
  vehicle_id: number; plate_number: string; latitude: number; longitude: number
  accuracy_m: number | null; speed_kmh: number | null; heading: number | null; recorded_at: string; age_s: number
}
export interface ShareResult { stored: boolean; vehicle_id: number; reason: string | null }

async function call<T>(path: string, token: string, init: RequestInit = {}): Promise<T> {
  const res = await fetch(`${API_V1}${path}`, { ...init, headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}`, ...init.headers } })
  if (!res.ok) {
    const detail = await res.json().then(b => (typeof b?.detail === 'string' ? b.detail : null)).catch(() => null)
    throw new Error(detail ?? `Request failed (${res.status})`)
  }
  return res.json() as Promise<T>
}

export const trackingApi = {
  share: (token: string, p: GeolocationPosition) => call<ShareResult>('/tracking/location', token, {
    method: 'POST',
    body: JSON.stringify({
      latitude: p.coords.latitude, longitude: p.coords.longitude, accuracy_m: p.coords.accuracy,
      ...(p.coords.speed != null && p.coords.speed >= 0 ? { speed_kmh: Math.min(200, p.coords.speed * 3.6) } : {}),
      ...(p.coords.heading != null && p.coords.heading >= 0 && p.coords.heading < 360 ? { heading: p.coords.heading } : {}),
      recorded_at: new Date(p.timestamp).toISOString(),
    }),
  }),
  live: (token: string) => call<LivePosition[]>('/tracking/live', token),
}
