import { useEffect, useRef, useState, type ReactNode } from 'react'
import L from 'leaflet'
import { Check, MapPin, PackageCheck, Pause, Play, RotateCcw, Truck } from 'lucide-react'
import { hubIcon, pinIcon, vehicleIcon } from '../map/markers'
import { haversineKm, type LatLng } from '../../lib/geo'
import geometry from '../../assets/pitch/mumbai-routes.json'
import 'leaflet/dist/leaflet.css'

// Captured OSRM road geometry, independent of authentication and backend availability.
// Accelerated playback illustrates deliveries; it is not solver output or live telemetry.
const routes = geometry.routes.map(route => ({
  ...route,
  legs: route.legs.map(leg => {
    const path = leg.path as LatLng[]
    const cumulative = [0]
    for (let i = 1; i < path.length; i++) cumulative.push(cumulative[i - 1] + haversineKm(path[i - 1], path[i]))
    return { ...leg, path, cumulative }
  }),
}))
const TRAVEL_MS = 10500
const HANDOVER_MS = 1800
const STAGGER_MS = 1900
const LEG_MS = TRAVEL_MS + HANDOVER_MS
const DURATION_MS = Math.max(...routes.map((route, i) => route.legs.length * LEG_MS + i * STAGGER_MS))

function routeState(elapsed: number, index: number) {
  const time = Math.max(0, elapsed - index * STAGGER_MS)
  const route = routes[index]
  const completed = Math.min(route.legs.length, Math.floor(time / LEG_MS))
  const legIndex = Math.min(completed, route.legs.length - 1)
  const fraction = completed === route.legs.length ? 1 : Math.min(1, (time % LEG_MS) / TRAVEL_MS)
  return { completed, legIndex, fraction, arrived: fraction === 1 }
}

function pointAlong(leg: typeof routes[number]['legs'][number], fraction: number): LatLng {
  const distance = leg.cumulative[leg.cumulative.length - 1] * fraction
  const next = leg.cumulative.findIndex(value => value >= distance)
  if (next <= 0) return leg.path[0]
  const span = leg.cumulative[next] - leg.cumulative[next - 1]
  const t = span ? (distance - leg.cumulative[next - 1]) / span : 0
  const [a, b] = [leg.path[next - 1], leg.path[next]]
  return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t]
}

export default function RouteNetwork({ children }: { children: ReactNode }) {
  const container = useRef<HTMLDivElement>(null)
  const frame = useRef<HTMLDivElement>(null)
  const copy = useRef<HTMLDivElement>(null)
  const dock = useRef<HTMLDivElement>(null)
  const mapRef = useRef<L.Map | null>(null)
  const vehicles = useRef<L.Marker[]>([])
  const stops = useRef<L.Marker[][]>([])
  const lines = useRef<L.Polyline[]>([])
  const previousStops = useRef<number[]>([])
  const elapsed = useRef(0)
  const [progress, setProgress] = useState(0)
  const [paused, setPaused] = useState(false)
  const [replay, setReplay] = useState(0)
  const [selected, setSelected] = useState<number | null>(null)
  const selectedRef = useRef(selected)
  const [onScreen, setOnScreen] = useState(true)
  const [visible, setVisible] = useState(() => !document.hidden)
  const [tiles, setTiles] = useState<'loading' | 'ready' | 'unavailable'>('loading')
  const [reducedMotion, setReducedMotion] = useState(() => window.matchMedia('(prefers-reduced-motion: reduce)').matches)
  const complete = progress >= DURATION_MS
  const still = paused || reducedMotion || complete

  useEffect(() => {
    const preference = window.matchMedia('(prefers-reduced-motion: reduce)')
    const updateMotion = () => setReducedMotion(preference.matches)
    const updateVisibility = () => setVisible(!document.hidden)
    preference.addEventListener('change', updateMotion)
    document.addEventListener('visibilitychange', updateVisibility)
    const observer = new IntersectionObserver(([entry]) => setOnScreen(entry.isIntersecting), { threshold: 0.05 })
    if (frame.current) observer.observe(frame.current)
    return () => {
      preference.removeEventListener('change', updateMotion)
      document.removeEventListener('visibilitychange', updateVisibility)
      observer.disconnect()
    }
  }, [])

  const fitMap = () => {
    const map = mapRef.current
    if (!map || !container.current) return
    map.invalidateSize({ pan: false })
    const shown = selectedRef.current === null ? routes : [routes[selectedRef.current]]
    const width = container.current.clientWidth
    const side = width < 640 ? 28 : 80
    map.fitBounds(L.latLngBounds(shown.flatMap(route => route.legs.flatMap(leg => leg.path))), {
      paddingTopLeft: [side, (copy.current?.offsetHeight ?? 300) + 32],
      paddingBottomRight: [side, (dock.current?.offsetHeight ?? 90) + 65],
      animate: false,
    })
  }

  useEffect(() => {
    if (!container.current) return
    const map = L.map(container.current, {
      zoomControl: false, scrollWheelZoom: false, dragging: false, touchZoom: false,
      doubleClickZoom: false, boxZoom: false, keyboard: false, zoomAnimation: false,
      fadeAnimation: false, markerZoomAnimation: false, zoomSnap: .25,
    })
    mapRef.current = map
    map.attributionControl.setPrefix(false)
    let tilesLoaded = false
    const basemap = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19, className: 'fleet-basemap',
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    }).addTo(map)
    basemap.on('tileload', () => { tilesLoaded = true; setTiles('ready') })
    basemap.on('load', () => { if (!tilesLoaded) setTiles('unavailable') })
    const timeout = window.setTimeout(() => { if (!tilesLoaded) setTiles('unavailable') }, 10000)
    routes.forEach((route, index) => {
      const path = route.legs.flatMap(leg => leg.path)
      L.polyline(path, { color: '#fff', weight: 9, opacity: .9, interactive: false }).addTo(map)
      lines.current[index] = L.polyline(path, { color: route.color, weight: 4, opacity: .9, interactive: false }).addTo(map)
      stops.current[index] = route.legs.map((leg, i) => L.marker(leg.path[leg.path.length - 1], {
        icon: pinIcon(route.color, i + 1), interactive: false, keyboard: false,
      }).bindTooltip(leg.destination, { permanent: true, direction: 'bottom', offset: [0, 4], className: 'pitch-place-label' }).addTo(map))
      vehicles.current[index] = L.marker(path[0], {
        icon: vehicleIcon(route.color, route.name, false, false, false),
        interactive: false, keyboard: false, zIndexOffset: 500 + index,
      }).addTo(map)
    })
    L.marker(geometry.depot as LatLng, { icon: hubIcon('ANDHERI DEPOT', false), interactive: false, keyboard: false }).addTo(map)
    fitMap()
    const resize = new ResizeObserver(fitMap)
    resize.observe(container.current)
    if (copy.current) resize.observe(copy.current)
    if (dock.current) resize.observe(dock.current)
    return () => {
      window.clearTimeout(timeout)
      resize.disconnect()
      basemap.off()
      map.remove()
      mapRef.current = null
      vehicles.current = []; stops.current = []; lines.current = []; previousStops.current = []
    }
  }, [])

  // The route controls remain usable with reduced motion: viewport changes are instantaneous.
  useEffect(() => {
    selectedRef.current = selected
    fitMap()
    lines.current.forEach((line, i) => line.setStyle({ opacity: selected === null || selected === i ? .9 : .2 }))
    vehicles.current.forEach((marker, i) => marker.setOpacity(selected === null || selected === i ? 1 : .3))
  }, [selected])

  useEffect(() => {
    let animation = 0
    let lastTime: number | null = null
    let lastUpdate = -Infinity
    const paint = () => routes.forEach((route, index) => {
      const state = routeState(elapsed.current, index)
      vehicles.current[index]?.setLatLng(pointAlong(route.legs[state.legIndex], state.fraction))
      const delivered = state.completed + (state.arrived && state.completed < route.legs.length ? 1 : 0)
      if (previousStops.current[index] !== delivered) {
        stops.current[index]?.forEach((marker, i) => marker.setIcon(pinIcon(route.color, i < delivered ? '✓' : i + 1)))
        previousStops.current[index] = delivered
      }
    })
    paint()
    if (paused || reducedMotion || !onScreen || !visible || elapsed.current >= DURATION_MS) return
    const tick = (time: number) => {
      if (lastTime !== null) elapsed.current = Math.min(DURATION_MS, elapsed.current + Math.min(time - lastTime, 100))
      lastTime = time
      paint()
      if (time - lastUpdate > 200 || elapsed.current === DURATION_MS) {
        setProgress(elapsed.current)
        lastUpdate = time
      }
      if (elapsed.current < DURATION_MS) animation = requestAnimationFrame(tick)
    }
    animation = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(animation)
  }, [paused, reducedMotion, onScreen, visible, replay])

  const restart = () => { elapsed.current = 0; setProgress(0); setPaused(false); setReplay(value => value + 1) }

  return <div ref={frame} className="pitch-delivery-demo">
    <div ref={container} className="pitch-street-map" role="img" aria-label="Real OpenStreetMap streets in Mumbai, with illustrative road routes from Andheri to Bandra, BKC, Powai and Ghatkopar. Truck markers show simulated deliveries." />
    <div className="pitch-map-scrim" aria-hidden="true" />
    <div ref={copy} className="pitch-map-copy">{children}</div>
    {tiles !== 'ready' && <p role="status" className="pitch-tiles-status">{tiles === 'loading' ? 'Loading the street map…' : 'Street map unavailable. Delivery paths are still shown.'}</p>}
    <div ref={dock} className="pitch-map-dock">
      <div className="pitch-map-location"><MapPin size={16} aria-hidden="true" /><div><p>Mumbai delivery demo</p><span>Simulated deliveries · accelerated playback</span></div></div>
      <div className="pitch-map-selector" role="group" aria-label="Focus a delivery route">
        {[{ label: 'All routes', index: null }, ...routes.map((route, index) => ({ label: route.name, index }))].map(({ label, index }) =>
          <button key={label} type="button" aria-pressed={selected === index} onClick={() => setSelected(index)}>{label}</button>)}
      </div>
      <div className="pitch-route-statuses">
      {routes.map((route, index) => {
        const state = routeState(progress, index)
        const finished = state.completed === route.legs.length
        const Icon = finished || state.arrived ? PackageCheck : Truck
        return <div key={route.name} className="pitch-route-status min-w-0">
          <p className="flex items-center gap-2 text-xs font-semibold text-slate-300"><span className="size-2 shrink-0 rounded-full" style={{ background: route.color }} />{route.name}</p>
          <p className="mt-1 flex items-center gap-2 text-sm font-semibold text-white"><Icon size={16} className="shrink-0" style={{ color: route.color }} aria-hidden="true" />{finished ? 'Route complete' : route.legs[state.legIndex].destination}</p>
          <p className="sr-only">{reducedMotion ? 'Route preview' : finished ? 'Demo deliveries completed' : state.arrived ? 'Delivery confirmed · demo' : 'En route · simulated'}</p>
        </div>
      })}
    </div>
    <div className="pitch-playback">
      <div className="flex items-center gap-2 text-xs font-medium text-slate-300">{complete ? <Check size={15} aria-hidden="true" /> : <span className={`pitch-playback-dot ${still ? '' : 'is-playing'}`} aria-hidden="true" />}<span>{reducedMotion ? 'Reduced motion' : complete ? 'Demo complete' : paused ? 'Playback paused' : 'Delivery playback'}</span></div>
      <div className="flex items-center gap-1">
        <button type="button" disabled={reducedMotion || complete} aria-label={paused ? 'Play delivery animation' : 'Pause delivery animation'} onClick={() => setPaused(!paused)} className="pitch-map-control">{still ? <Play size={15} aria-hidden="true" /> : <Pause size={15} aria-hidden="true" />}<span>{paused ? 'Play' : 'Pause'}</span></button>
        <button type="button" disabled={reducedMotion} aria-label="Replay delivery animation" onClick={restart} className="pitch-map-control"><RotateCcw size={15} aria-hidden="true" /><span>Replay</span></button>
      </div>
      <div className="pitch-playback-progress" aria-hidden="true"><span style={{ width: `${progress / DURATION_MS * 100}%` }} /></div>
    </div>
    </div>
  </div>
}
