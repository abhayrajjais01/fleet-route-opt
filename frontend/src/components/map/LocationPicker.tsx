// ─── LOCATION PICKER ─────────────────────────────────────────────────────────
// Where a hub or delivery point is. Three ways, chosen with tabs:
//   Search address     OpenStreetMap geocoder (India only), or a common area for deliveries
//   Point on map       click the map, drag the pin, or use this device's current location (standing at the hub)
//   Enter coordinates  latitude and longitude, or one pasted pair such as "19.0760, 72.8777" from Google Maps
// The map below always shows the pin, and a warning appears before saving if the point is outside India or the two
// numbers look swapped (how points used to land on the other side of the world).
import { useEffect, useRef, useState } from 'react'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import { addBasemap } from './tiles'
import { geoApi, GeoSearchError, type Place } from '../../lib/geoApi'
import { outsideReason } from '../../lib/serviceArea'
import type { Place as Area } from '../../lib/places'

const DEFAULT_VIEW: [number, number] = [19.076, 72.8777]   // Mumbai, until a point is set
type Mode = 'search' | 'map' | 'coords'
const MODES: { key: Mode; label: string }[] = [
  { key: 'search', label: 'Search address' },
  { key: 'map', label: 'Point on map' },
  { key: 'coords', label: 'Enter coordinates' },
]

const pinIcon = (kind: 'hub' | 'delivery') => L.divIcon({
  className: '',
  html: `<div style="width:26px;height:26px;border-radius:50% 50% 50% 0;transform:rotate(-45deg);background:${kind === 'hub' ? '#7c3aed' : '#e11d48'};border:3px solid #fff;box-shadow:0 2px 6px rgba(15,23,42,.35)"></div>`,
  iconSize: [26, 26], iconAnchor: [13, 26],
})

/** "19.0760, 72.8777", "19.0760 72.8777" or "19.0760° N, 72.8777° E" -> [lat, lon]; null when it isn't a pair. */
export function parseCoordinatePair(text: string): [number, number] | null {
  const m = text.trim().match(/^\(?\s*(-?\d{1,2}(?:\.\d+)?)\s*°?\s*([NS])?\s*[,;\s]\s*(-?\d{1,3}(?:\.\d+)?)\s*°?\s*([EW])?\s*\)?$/i)
  if (!m) return null
  let lat = parseFloat(m[1]), lon = parseFloat(m[3])
  if (m[2]?.toUpperCase() === 'S') lat = -Math.abs(lat)
  if (m[4]?.toUpperCase() === 'W') lon = -Math.abs(lon)
  return Math.abs(lat) <= 90 && Math.abs(lon) <= 180 ? [lat, lon] : null
}

interface Props {
  latitude?: number | null
  longitude?: number | null
  address: string
  kind: 'hub' | 'delivery'
  areas?: Area[]
  /** label: the place's name when it came from search or an area, so an empty address can be filled in. */
  onChange: (latitude: number, longitude: number, label?: string) => void
}

export default function LocationPicker({ latitude, longitude, address, kind, areas, onChange }: Props) {
  const has = latitude != null && longitude != null && Number.isFinite(latitude) && Number.isFinite(longitude)
  const [mode, setMode] = useState<Mode>(has ? 'map' : 'search')
  const modeRef = useRef(mode)
  modeRef.current = mode
  const box = useRef<HTMLDivElement>(null)
  const map = useRef<L.Map | null>(null)
  const pin = useRef<L.Marker | null>(null)
  const changeRef = useRef(onChange)
  changeRef.current = onChange

  const [query, setQuery] = useState(address)
  const [results, setResults] = useState<Place[] | null>(null)
  const [searching, setSearching] = useState(false)
  const [note, setNote] = useState<string | null>(null)
  const [locating, setLocating] = useState(false)
  const [latText, setLatText] = useState(has ? String(latitude) : '')
  const [lonText, setLonText] = useState(has ? String(longitude) : '')
  const [pasted, setPasted] = useState('')
  const problem = has ? outsideReason(latitude, longitude, kind === 'hub' ? 'The hub' : 'The delivery point') : null

  // Keep the coordinate boxes in step when the point moves some other way (search, map, current location).
  useEffect(() => {
    if (!has) return
    setLatText(t => (parseFloat(t) === latitude ? t : String(latitude)))
    setLonText(t => (parseFloat(t) === longitude ? t : String(longitude)))
  }, [latitude, longitude, has])

  // Map: created once; clicks place the pin in "Point on map"; the pin can be dragged in any mode.
  useEffect(() => {
    if (!box.current || map.current) return
    const m = L.map(box.current, { zoomControl: true, attributionControl: true }).setView(DEFAULT_VIEW, 10)
    addBasemap(m)
    m.on('click', (e: L.LeafletMouseEvent) => {
      if (modeRef.current === 'map') changeRef.current(round(e.latlng.lat), round(e.latlng.lng))
    })
    map.current = m
    const t = window.setTimeout(() => m.invalidateSize(), 120)   // the modal finishes laying out after mount
    return () => { window.clearTimeout(t); m.remove(); map.current = null; pin.current = null }
  }, [])

  useEffect(() => {
    const m = map.current
    if (!m) return
    if (!has) { pin.current?.remove(); pin.current = null; return }
    const at: [number, number] = [latitude!, longitude!]
    if (!pin.current) {
      pin.current = L.marker(at, { draggable: true, icon: pinIcon(kind), autoPan: true }).addTo(m)
      pin.current.on('dragend', () => { const p = pin.current!.getLatLng(); changeRef.current(round(p.lat), round(p.lng)) })
    } else pin.current.setLatLng(at)
    m.setView(at, Math.max(m.getZoom(), 14), { animate: false })
  }, [latitude, longitude, has, kind])

  // The map's cursor says whether a click will place the pin.
  useEffect(() => { if (box.current) box.current.style.cursor = mode === 'map' ? 'crosshair' : '' }, [mode])

  function switchTo(next: Mode) {
    setMode(next); setNote(null); setResults(null)
    if (next === 'search' && !query.trim() && address.trim()) setQuery(address)
  }

  async function find() {
    const q = query.trim()
    if (searching) return
    if (q.length < 3) { setNote('Type at least 3 characters of the address.'); return }
    setSearching(true); setNote(null); setResults(null)
    try {
      const found = await geoApi.search(q)
      setResults(found)
      if (found.length === 0) setNote('No match in India. Try the area and city (e.g. "Powai, Mumbai"), or use Point on map.')
      if (found.length === 1) choose(found[0])
    } catch (e) {
      setNote(e instanceof GeoSearchError ? e.message : 'Address search failed. Use Point on map instead.')
    } finally { setSearching(false) }
  }

  function choose(p: Place) {
    onChange(round(p.latitude), round(p.longitude), p.label)
    setResults(null)
  }

  function useCurrentLocation() {
    if (!('geolocation' in navigator)) { setNote('This browser cannot share its location. Click the map instead.'); return }
    setLocating(true); setNote(null)
    navigator.geolocation.getCurrentPosition(
      pos => {
        setLocating(false)
        onChange(round(pos.coords.latitude), round(pos.coords.longitude))
        setNote(`Placed at this device's location (accurate to about ${Math.round(pos.coords.accuracy)} m). Drag the pin to fine-tune.`)
      },
      err => {
        setLocating(false)
        setNote(err.code === err.PERMISSION_DENIED ? 'Location permission was refused. Allow it in the browser, or click the map.'
          : 'Could not get this device\'s location. Click the map instead.')
      },
      { enableHighAccuracy: true, timeout: 15000, maximumAge: 0 },
    )
  }

  function typedCoordinate(which: 'lat' | 'lon', text: string) {
    which === 'lat' ? setLatText(text) : setLonText(text)
    const lat = parseFloat(which === 'lat' ? text : latText), lon = parseFloat(which === 'lon' ? text : lonText)
    if (Number.isFinite(lat) && Number.isFinite(lon) && Math.abs(lat) <= 90 && Math.abs(lon) <= 180) onChange(lat, lon)
  }

  function pastedPair(text: string) {
    setPasted(text)
    if (!text.trim()) { setNote(null); return }
    const pair = parseCoordinatePair(text)
    if (pair) { onChange(round(pair[0]), round(pair[1])); setNote(null) }
    else setNote('Paste two numbers, latitude first, e.g. 19.0760, 72.8777')
  }

  const tab = (m: Mode) => `flex-1 px-2 py-1.5 text-xs font-medium rounded-md transition-colors ${mode === m ? 'bg-white text-slate-900 shadow-sm' : 'text-slate-500 hover:text-slate-800'}`
  const inputCls = 'w-full rounded-lg border border-slate-200 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500'

  return (
    <div className="space-y-2">
      <div role="tablist" aria-label="How to set the location" className="flex gap-1 rounded-lg bg-slate-100 p-1">
        {MODES.map(m => <button key={m.key} type="button" role="tab" aria-selected={mode === m.key} onClick={() => switchTo(m.key)} className={tab(m.key)}>{m.label}</button>)}
      </div>

      {mode === 'search' && (
        <>
          <div className="flex gap-2">
            <input value={query} onChange={e => setQuery(e.target.value)} onKeyDown={e => { if (e.key === 'Enter') { e.preventDefault(); find() } }}
              aria-label="Search the address" placeholder="e.g. MIDC Andheri East, Mumbai" className={`flex-1 min-w-0 ${inputCls}`} />
            <button type="button" onClick={find} disabled={searching}
              className="px-3 py-2 text-sm font-medium rounded-lg bg-slate-900 text-white disabled:opacity-50">{searching ? 'Finding…' : 'Find'}</button>
          </div>
          {areas && areas.length > 0 && (
            <select value="" aria-label="Pick a common area" className="w-full rounded-lg border border-slate-200 px-3 py-2 text-sm text-slate-600"
              onChange={e => { const a = areas[Number(e.target.value)]; if (a) onChange(a.lat, a.lon, `${a.area}, ${a.city}`) }}>
              <option value="">Or pick a common area…</option>
              {areas.map((a, i) => <option key={a.area + a.city} value={i}>{a.area}, {a.city}</option>)}
            </select>
          )}
          {results && results.length > 1 && (
            <ul className="rounded-lg border border-slate-200 divide-y divide-slate-100 max-h-36 overflow-y-auto" aria-label="Matching places">
              {results.map(p => (
                <li key={`${p.latitude},${p.longitude}`}>
                  <button type="button" onClick={() => choose(p)} className="w-full text-left px-3 py-2 text-xs text-slate-700 hover:bg-slate-50">{p.label}</button>
                </li>
              ))}
            </ul>
          )}
        </>
      )}

      {mode === 'map' && (
        <div className="flex items-center justify-between gap-2">
          <p className="text-xs text-slate-500">Click the map to drop the pin, then drag it to the exact gate.</p>
          <button type="button" onClick={useCurrentLocation} disabled={locating}
            className="shrink-0 px-3 py-1.5 text-xs font-medium rounded-lg border border-slate-200 text-slate-700 hover:bg-slate-50 disabled:opacity-50">
            {locating ? 'Locating…' : 'Use my current location'}
          </button>
        </div>
      )}

      {mode === 'coords' && (
        <div className="space-y-2">
          <div className="grid grid-cols-2 gap-2">
            <label className="text-xs text-slate-500">Latitude
              <input inputMode="decimal" value={latText} onChange={e => typedCoordinate('lat', e.target.value)} placeholder="19.0760" className={`mt-1 ${inputCls}`} />
            </label>
            <label className="text-xs text-slate-500">Longitude
              <input inputMode="decimal" value={lonText} onChange={e => typedCoordinate('lon', e.target.value)} placeholder="72.8777" className={`mt-1 ${inputCls}`} />
            </label>
          </div>
          <label className="block text-xs text-slate-500">Or paste both (e.g. copied from Google Maps)
            <input value={pasted} onChange={e => pastedPair(e.target.value)} placeholder="19.0760, 72.8777" className={`mt-1 ${inputCls}`} />
          </label>
        </div>
      )}

      {note && <p className="text-xs text-amber-700">{note}</p>}
      <div ref={box} className="h-44 w-full rounded-lg overflow-hidden ring-1 ring-slate-200"
        aria-label={mode === 'map' ? 'Map: click to place the pin, or drag it' : 'Map showing the chosen location; drag the pin to adjust'} />
      <p className="text-xs font-mono text-slate-500">
        {has ? `${latitude!.toFixed(5)}, ${longitude!.toFixed(5)}` : 'No location yet'}
      </p>
      {problem && <p role="alert" className="rounded-lg bg-red-50 px-3 py-2 text-xs text-red-700">{problem}</p>}
    </div>
  )
}

const round = (v: number) => Math.round(v * 1e6) / 1e6
