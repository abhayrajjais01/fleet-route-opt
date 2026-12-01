// ─── LOCATION PICKER ─────────────────────────────────────────────────────────
// Where a hub or delivery point is. Search the address (OpenStreetMap geocoder, India only), pick a common area, or
// drag the pin / click the map. Typing latitude and longitude is still possible but tucked away, because that is how
// points landed on the other side of the world. The pin and a warning make a wrong location obvious before saving.
import { useEffect, useRef, useState } from 'react'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import { addBasemap } from './tiles'
import { geoApi, GeoSearchError, type Place } from '../../lib/geoApi'
import { outsideReason } from '../../lib/serviceArea'
import type { Place as Area } from '../../lib/places'

const DEFAULT_VIEW: [number, number] = [19.076, 72.8777]   // Mumbai, until a point is set

const pinIcon = (kind: 'hub' | 'delivery') => L.divIcon({
  className: '',
  html: `<div style="width:26px;height:26px;border-radius:50% 50% 50% 0;transform:rotate(-45deg);background:${kind === 'hub' ? '#7c3aed' : '#e11d48'};border:3px solid #fff;box-shadow:0 2px 6px rgba(15,23,42,.35)"></div>`,
  iconSize: [26, 26], iconAnchor: [13, 26],
})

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
  const box = useRef<HTMLDivElement>(null)
  const map = useRef<L.Map | null>(null)
  const pin = useRef<L.Marker | null>(null)
  const changeRef = useRef(onChange)
  changeRef.current = onChange
  const [query, setQuery] = useState(address)
  const [results, setResults] = useState<Place[] | null>(null)
  const [searching, setSearching] = useState(false)
  const [searchError, setSearchError] = useState<string | null>(null)
  const [manual, setManual] = useState(false)
  const has = latitude != null && longitude != null && Number.isFinite(latitude) && Number.isFinite(longitude)
  const problem = has ? outsideReason(latitude, longitude, kind === 'hub' ? 'The hub' : 'The delivery point') : null

  // Map: created once; the pin follows the props.
  useEffect(() => {
    if (!box.current || map.current) return
    const m = L.map(box.current, { zoomControl: true, attributionControl: true }).setView(DEFAULT_VIEW, 10)
    addBasemap(m)
    m.on('click', (e: L.LeafletMouseEvent) => changeRef.current(round(e.latlng.lat), round(e.latlng.lng)))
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

  async function find() {
    const q = query.trim()
    if (q.length < 3 || searching) { if (q.length < 3) setSearchError('Type at least 3 characters of the address.'); return }
    setSearching(true); setSearchError(null); setResults(null)
    try {
      const found = await geoApi.search(q)
      setResults(found)
      if (found.length === 0) setSearchError('No match in India. Try the area and city (e.g. "Powai, Mumbai"), or drop the pin on the map.')
      if (found.length === 1) choose(found[0])
    } catch (e) {
      setSearchError(e instanceof GeoSearchError ? e.message : 'Address search failed. Drop the pin on the map instead.')
    } finally { setSearching(false) }
  }

  function choose(p: Place) {
    onChange(round(p.latitude), round(p.longitude), p.label)
    setResults(null)
  }

  return (
    <div className="space-y-2">
      <div className="flex gap-2">
        <input value={query} onChange={e => setQuery(e.target.value)} onKeyDown={e => { if (e.key === 'Enter') { e.preventDefault(); find() } }}
          aria-label="Search the address" placeholder="Search the address, e.g. MIDC Andheri East, Mumbai"
          className="flex-1 min-w-0 rounded-lg border border-slate-200 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500" />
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
      {searchError && <p className="text-xs text-amber-700">{searchError}</p>}
      <div ref={box} className="h-44 w-full rounded-lg overflow-hidden ring-1 ring-slate-200" aria-label="Map: click or drag the pin to set the location" />
      <div className="flex items-center justify-between text-xs">
        <span className="font-mono text-slate-500">{has ? `${latitude!.toFixed(5)}, ${longitude!.toFixed(5)}` : 'No location yet: search, pick an area or click the map'}</span>
        <button type="button" onClick={() => setManual(v => !v)} className="text-blue-600 hover:text-blue-800">{manual ? 'Hide coordinates' : 'Enter coordinates'}</button>
      </div>
      {manual && (
        <div className="grid grid-cols-2 gap-2">
          <label className="text-xs text-slate-500">Latitude
            <input type="number" step="any" value={latitude ?? ''} className="mt-1 w-full rounded-lg border border-slate-200 px-2 py-1.5 text-sm"
              onChange={e => { const v = parseFloat(e.target.value); if (Number.isFinite(v)) onChange(v, longitude ?? DEFAULT_VIEW[1]) }} />
          </label>
          <label className="text-xs text-slate-500">Longitude
            <input type="number" step="any" value={longitude ?? ''} className="mt-1 w-full rounded-lg border border-slate-200 px-2 py-1.5 text-sm"
              onChange={e => { const v = parseFloat(e.target.value); if (Number.isFinite(v)) onChange(latitude ?? DEFAULT_VIEW[0], v) }} />
          </label>
        </div>
      )}
      {problem && <p role="alert" className="rounded-lg bg-red-50 px-3 py-2 text-xs text-red-700">{problem}</p>}
    </div>
  )
}

const round = (v: number) => Math.round(v * 1e6) / 1e6
