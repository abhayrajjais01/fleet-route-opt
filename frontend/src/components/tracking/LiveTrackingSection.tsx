// ─── LIVE TRACKING (US-008 telemetry view & In-Transit FSM) ───────────────────
// Map-first: the map fills the page, a floating trip list sits on the left, a playback bar (play/pause,
// draggable time slider, speed) sits at the bottom, and a tabbed drawer opens only for the selected trip.
// Positions, ETAs and SLA risk are derived from the clock + reported events (see simulation.ts), so dragging
// the slider or reporting a delay instantly re-plays the day.
// Integrates Track A's VRPTW solver stop sequencing with Track B's In-Transit FSM lifecycle.
import React, { useEffect, useMemo, useRef, useState } from 'react'
import type { AuditEntry, Driver, Hub, Shipment, ShipmentStatus, UserRole, Vehicle } from '../../lib/types'
import { clock, estimateLeg, toMinutes, type LatLng } from '../../lib/geo'
import { roadRoute } from '../../lib/roads'
import { optimizeRoutes, routeOpsApi, type DisruptionProposal, type FleetRouteIn, type RouteVehicle } from '../../lib/routesApi'
import { emptyEvents, feedFor, viewAt, type FeedItem, type StopView, type TripEvents, type TripPlan, type TripState, type TripView } from './simulation'
import TrackingMap, { type MapInsets, STOP_COLOR } from './TrackingMap'
import { FsmProgressBar } from './FsmProgressBar'
import SlaAlerts, { type FixKind } from './SlaAlerts'
import { downloadFile } from '../../lib/download'
import { trackingApi, type LivePosition } from '../../lib/trackingApi'
import { arriveAtStop, deliverShipment, failDelivery, reportDelay as apiReportDelay, type TransitFailureReason, departShipment, deliveryProof } from '../../lib/transitApi'
import { proofMethod, proofTime, saveError } from '../../lib/shipmentsApi'
import ProofFields, { emptyProof, proofOf, type ProofDraft } from '../delivery/ProofOfDelivery'

const TRIP_COLORS = ['#7c3aed', '#0891b2', '#ea580c', '#db2777', '#16a34a']
const DEFAULT_DEPART = '08:30'
const DAY_START = 6 * 60, DAY_END = 21 * 60
const RATES = [
  { label: '1×', perSecond: 1 / 60 },  // sim minutes per real second
  { label: '30×', perSecond: 0.5 },
  { label: '120×', perSecond: 2 },
  { label: '600×', perSecond: 10 },
]

const TRIP_STATE: Record<TripState, { label: string; color: string }> = {
  SCHEDULED: { label: 'Scheduled', color: '#64748b' },
  IN_TRANSIT: { label: 'On the road', color: '#2563eb' },
  RETURNING: { label: 'Returning', color: '#7c3aed' },
  COMPLETED: { label: 'Completed', color: '#16a34a' },
  ROUTE_BLOCKED: { label: 'Blocked', color: '#dc2626' },
}
const STOP_LABEL: Record<string, string> = { PENDING: 'Upcoming', NEXT: 'Heading here', ARRIVED: 'On site', DELIVERED: 'Delivered', FAILED: 'Failed', BLOCKED: 'Needs re-route' }

/** Greedy nearest-neighbour order: offline fallback when the VRPTW optimizer API is unreachable. */
function orderStops(hub: Hub, stops: Shipment[]): Shipment[] {
  const left = [...stops]
  const out: Shipment[] = []
  let at: LatLng = [hub.latitude, hub.longitude]
  while (left.length) {
    left.sort((a, b) => estimateLeg(at, [a.latitude!, a.longitude!]).km - estimateLeg(at, [b.latitude!, b.longitude!]).km)
    const next = left.shift()!
    out.push(next)
    at = [next.latitude!, next.longitude!]
  }
  return out
}

const fmtDur = (min: number) => { const m = Math.max(0, Math.round(min)); return m >= 60 ? `${Math.floor(m / 60)}h ${String(m % 60).padStart(2, '0')}m` : `${m} min` }

export interface LiveTrackingSectionProps {
  hubs: Hub[]
  vehicles: Vehicle[]
  drivers: Driver[]
  shipments: Shipment[]
  activeRole: UserRole
  driverId: number
  active?: boolean
  addAudit: (a: Omit<AuditEntry, 'id' | 'timestamp'>) => void
  onOpenPlanner?: () => void
  authToken?: string | null
  setShipments?: React.Dispatch<React.SetStateAction<Shipment[]>>
  /** Shipments are saved on the server: it decides, and nothing changes here until it agrees. */
  online?: boolean
  /** Re-reads the saved plan after a change. */
  onSaved?: () => void
  /** Saves an accepted recovery. Resolves to a note for the dispatcher; throws when it could not be saved. */
  onApplyRecovery?: (p: DisruptionProposal, now: string) => Promise<string | void>
}

export default function LiveTrackingSection({
  hubs,
  vehicles,
  drivers,
  shipments,
  activeRole,
  driverId,
  active = true,
  addAudit,
  onOpenPlanner,
  authToken,
  setShipments,
  online = false,
  onSaved,
  onApplyRecovery,
}: LiveTrackingSectionProps) {
  const [plans, setPlans] = useState<TripPlan[]>([])
  const [events, setEvents] = useState<Record<string, TripEvents>>({})
  const [simMin, setSimMin] = useState(toMinutes('08:20'))
  const clockStarted = useRef(false)
  useEffect(() => {
    if (clockStarted.current || !shipments.length) return
    clockStarted.current = true
    const last = lastRecordedMinute(shipments)
    if (last != null) setSimMin(last)
  }, [shipments])
  const [playing, setPlaying] = useState(true)
  const [rate, setRate] = useState(1)
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [hoveredId, setHoveredId] = useState<string | null>(null)

  // Driver modal state
  const [deliverModal, setDeliverModal] = useState<StopView | null>(null)
  const [proof, setProof] = useState<ProofDraft>(emptyProof)
  const [failModal, setFailModal] = useState<StopView | null>(null)
  const [failReason, setFailReason] = useState<TransitFailureReason>('CONSIGNEE_UNAVAILABLE')
  const [failNotes, setFailNotes] = useState('')
  const [actionLoading, setActionLoading] = useState(false)
  const [actionError, setActionError] = useState<string | null>(null)
  const [fix, setFix] = useState<{ planId: string; plate: string; loading: boolean; proposal?: DisruptionProposal; error?: string } | null>(null)

  const tripInputs = useMemo(() => {
    const OPEN = ['ASSIGNED', 'IN_TRANSIT', 'ARRIVED']
    const byVehicle = new Map<number, Shipment[]>()
    // A truck's trip is its open stops plus the ones already finished on the same dispatch (same departure time),
    // so it shows "2 of 3 delivered" instead of starting over from the remaining stop.
    const departureOf = new Map<number, string>()
    for (const s of shipments) if (s.assigned_vehicle_id && OPEN.includes(s.status) && s.dispatch_time) departureOf.set(s.assigned_vehicle_id, s.dispatch_time)
    for (const s of shipments) {
      if (!s.assigned_vehicle_id) continue
      const finishedOnThisTrip = (s.status === 'DELIVERED' || s.status === 'FAILED') && s.dispatch_time != null && departureOf.get(s.assigned_vehicle_id) === s.dispatch_time
      if (!OPEN.includes(s.status) && !finishedOnThisTrip) continue
      if (!Number.isFinite(s.latitude) || !Number.isFinite(s.longitude)) continue
      byVehicle.set(s.assigned_vehicle_id, [...(byVehicle.get(s.assigned_vehicle_id) ?? []), s])
    }
    return [...byVehicle.entries()].flatMap(([vehicleId, stops]) => {
      const vehicle = vehicles.find(v => v.id === vehicleId)
      const hub = vehicle && hubs.find(h => h.id === vehicle.assigned_hub_id)
      if (!vehicle || !hub) return []
      return [{ vehicle, hub, stops: orderStops(hub, stops), driver: drivers.find(d => d.current_vehicle_id === vehicleId) ?? null }]
    })
  }, [shipments, vehicles, drivers, hubs])
  // Includes the approved visiting order (route_sequence) so an approved re-sequence rebuilds the trip.
  const inputsKey = JSON.stringify(tripInputs.map(t => [t.vehicle.id, t.stops.map(s => [s.id, s.route_sequence ?? null]), t.driver?.id]))

  useEffect(() => {
    let cancelled = false
    Promise.all(tripInputs.map(async (input): Promise<TripPlan> => {
      let t = input
      const departure = t.stops.map(s => s.dispatch_time ?? DEFAULT_DEPART).sort()[0]
      // A route approved in the Route Planner keeps the dispatcher's order (route_sequence). Otherwise sequence
      // the stops with the VRPTW solver (time windows, capacity), falling back to nearest-neighbour offline.
      if (t.stops.every(s => s.route_sequence != null)) {
        t = { ...t, stops: [...t.stops].sort((a, b) => a.route_sequence! - b.route_sequence!) }
      } else try {
        const res = await optimizeRoutes(
          { id: `hub-${t.hub.id}`, latitude: t.hub.latitude, longitude: t.hub.longitude },
          t.stops.map(s => ({ id: String(s.id), latitude: s.latitude!, longitude: s.longitude!, weight_kg: s.weight_kg, volume_m3: s.volume_m3, window_start: s.time_window_start, window_end: s.time_window_end })),
          [{ id: String(t.vehicle.id), capacity_kg: t.vehicle.max_payload_kg, capacity_m3: t.vehicle.max_volume_m3, vehicle_type: t.vehicle.vehicle_type, max_shift_hours: Math.min(14, t.driver?.max_driving_hours_per_day ?? 10) }],
          departure,
        )
        const order = res.routes[0]?.stop_ids ?? []
        const rank = (s: Shipment) => { const i = order.indexOf(String(s.id)); return i < 0 ? order.length + 1 : i }
        t = { ...t, stops: [...t.stops].sort((a, b) => rank(a) - rank(b)) }
      } catch { /* keep nearest-neighbour order */ }
      const pts: LatLng[] = [[t.hub.latitude, t.hub.longitude], ...t.stops.map(s => [s.latitude!, s.longitude!] as LatLng), [t.hub.latitude, t.hub.longitude]]
      const { legs, source } = await roadRoute(pts, t.vehicle.vehicle_type)
      const depart = Math.min(...t.stops.map(s => toMinutes(s.dispatch_time ?? DEFAULT_DEPART)))
      return { id: `trip-${t.vehicle.id}`, vehicle: t.vehicle, driver: t.driver, hub: t.hub, stops: t.stops, legs, departMin: depart, legSource: source }
    })).then(p => { if (!cancelled) setPlans(p) })
    return () => { cancelled = true }
  }, [inputsKey])

  useEffect(() => {
    if (!playing) return
    const id = setInterval(() => setSimMin(m => {
      const next = m + RATES[rate].perSecond * 0.25
      if (next >= DAY_END) { setPlaying(false); return DAY_END }
      return next
    }), 250)
    return () => clearInterval(id)
  }, [playing, rate])

  // Space toggles play/pause while this page is visible (ignored while typing in a field).
  useEffect(() => {
    if (!active) return
    const onKey = (e: KeyboardEvent) => {
      if (e.code !== 'Space' || (e.target as HTMLElement).closest('input, textarea, select, button')) return
      e.preventDefault()
      setPlaying(p => !p)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [active])

  const views: TripView[] = plans.map(p => viewAt(p, events[p.id] ?? emptyEvents(), simMin))
  const colors = Object.fromEntries(plans.map((p, i) => [p.id, TRIP_COLORS[i % TRIP_COLORS.length]]))
  const isDriver = activeRole === 'DRIVER'
  const myTrip = views.find(v => v.plan.driver?.id === driverId) ?? null

  // Drivers see only their vehicle; dispatchers see every dispatched vehicle.
  // Live GPS: dispatchers see a truck at its real position when its driver app has shared a fresh one (checked every
  // 15 s); every other truck stays on the simulated plan. The badge on each truck says which it is.
  const [gps, setGps] = useState<Record<number, LivePosition>>({})
  useEffect(() => {
    if (isDriver || !active || !authToken) return
    let stop = false
    const poll = () => trackingApi.live(authToken).then(list => { if (!stop) setGps(Object.fromEntries(list.map(p => [p.vehicle_id, p]))) }).catch(() => { /* keep the last positions */ })
    poll()
    const id = setInterval(poll, 15000)
    return () => { stop = true; clearInterval(id) }
  }, [isDriver, active, authToken])
  const withGps = views.map(v => {
    const p = gps[v.plan.vehicle.id]
    return p ? { ...v, position: [p.latitude, p.longitude] as LatLng, speedKmh: p.speed_kmh ?? v.speedKmh, gps: { ageS: p.age_s, accuracyM: p.accuracy_m, speedKmh: p.speed_kmh } } : v
  })
  const visible = isDriver ? (myTrip ? [myTrip] : []) : withGps
  const selected = visible.find(v => v.plan.id === (isDriver ? myTrip?.plan.id : selectedId)) ?? null

  function updateEvents(trip: TripView, fn: (e: TripEvents) => TripEvents) {
    setEvents(prev => ({ ...prev, [trip.plan.id]: fn(prev[trip.plan.id] ?? emptyEvents()) }))
  }

  const actor = isDriver ? myTrip?.plan.driver?.full_name ?? 'Driver' : 'Dispatcher'

  // Online, the server's FSM decides: a refusal is shown and nothing changes here. Offline, the simulation carries on
  // in this browser only (deliveries excepted: those need the server to record the proof).
  async function serverSync(call: () => Promise<unknown>, what: string): Promise<boolean> {
    if (!online || !authToken) return true
    try {
      await call()
      setActionError(null)
      onSaved?.()
      return true
    } catch (err) {
      setActionError(`${what} not saved. ${saveError(err)}`)
      return false
    }
  }
  /** A stop that hasn't left the depot yet departs first (the FSM has no shortcut from ASSIGNED). */
  async function departIfNeeded(s: Shipment) {
    if (s.status === 'ASSIGNED') await departShipment(s.id, undefined, 'On the road', authToken)
  }

  const actions = {
    async delay(trip: TripView, minutes: number, reason: string) {
      const next = trip.nextStop
      if (next && !(await serverSync(() => apiReportDelay(next.shipment.id, minutes, reason, authToken), 'Delay'))) return
      updateEvents(trip, e => ({ ...e, delays: [...e.delays, { at: simMin, minutes, reason }] }))
      addAudit({ actor_name: actor, action_type: 'STATUS_CHANGE', entity_type: 'ROUTE', entity_id: trip.plan.vehicle.id, details: `${trip.plan.vehicle.plate_number} delayed +${minutes} min (${reason}) at ${clock(simMin)}; downstream ETAs recalculated` })
    },
    async arrive(trip: TripView) {
      const s = trip.nextStop
      if (!s) return
      if (!(await serverSync(async () => { await departIfNeeded(s.shipment); await arriveAtStop(s.shipment.id, s.shipment.latitude, s.shipment.longitude, 'Driver checked in', authToken) }, 'Arrival'))) return
      if (setShipments) {
        setShipments(prev => prev.map(sh => sh.id === s.shipment.id ? { ...sh, status: 'ARRIVED' } : sh))
      }
      addAudit({ actor_name: actor, action_type: 'STATUS_CHANGE', entity_type: 'SHIPMENT', entity_id: s.shipment.id, details: `${s.shipment.tracking_number} → ARRIVED at ${s.shipment.customer_name} (${clock(simMin)})` })
    },
    fail(trip: TripView) {
      const s = trip.nextStop
      if (!s) return
      setActionError(null)
      setFailModal(s)
      setFailNotes('')
    },
    deliver(trip: TripView) {
      const s = trip.nextStop
      if (!s) return
      setActionError(null)
      setDeliverModal(s)
      setProof(emptyProof())
    },
    breakdown(trip: TripView) {
      updateEvents(trip, e => ({ ...e, blockedAt: simMin }))
      addAudit({ actor_name: actor, action_type: 'STATUS_CHANGE', entity_type: 'ROUTE', entity_id: trip.plan.vehicle.id, details: `${trip.plan.vehicle.plate_number} breakdown → ROUTE_BLOCKED at ${clock(simMin)}; ${trip.stops.filter(s => s.state === 'BLOCKED' || s.state === 'NEXT' || s.state === 'PENDING').length} stops need another vehicle` })
    },
  }

  async function handleConfirmDelivery() {
    if (!deliverModal) return
    const s = deliverModal
    const ready = proofOf(proof)
    if (!ready) return
    if (!online || !authToken) { setActionError('A delivery can only be confirmed while connected: the server records the proof.'); return }
    setActionLoading(true)
    setActionError(null)
    const { recipient } = ready
    const saved = await serverSync(async () => { await departIfNeeded(s.shipment); await deliverShipment(s.shipment.id, recipient, ready.proof, 'Handed over to consignee', authToken) }, 'Delivery')
    if (!saved) { setActionLoading(false); return }

    if (setShipments) {
      setShipments(prev => prev.map(sh => sh.id === s.shipment.id ? { ...sh, status: 'DELIVERED' } : sh))
    }

    addAudit({
      actor_name: actor,
      action_type: 'STATUS_CHANGE',
      entity_type: 'SHIPMENT',
      entity_id: s.shipment.id,
      details: `${s.shipment.tracking_number} → DELIVERED to ${recipient} at ${clock(simMin)}`,
    })

    setActionLoading(false)
    setDeliverModal(null)
  }

  async function handleConfirmFailure() {
    if (!failModal) return
    const s = failModal
    setActionLoading(true)
    setActionError(null)

    if (!(await serverSync(async () => { await departIfNeeded(s.shipment); await failDelivery(s.shipment.id, failReason, failNotes || 'Delivery failed', authToken) }, 'Failed stop'))) { setActionLoading(false); return }

    if (setShipments) {
      setShipments(prev => prev.map(sh => sh.id === s.shipment.id ? { ...sh, status: 'FAILED' } : sh))
    }

    const trip = views.find(v => v.stops.some(st => st.shipment.id === s.shipment.id))
    if (trip) {
      updateEvents(trip, e => ({ ...e, failed: { ...e.failed, [s.shipment.id]: simMin } }))
    }

    addAudit({
      actor_name: actor,
      action_type: 'STATUS_CHANGE',
      entity_type: 'SHIPMENT',
      entity_id: s.shipment.id,
      details: `${s.shipment.tracking_number} → FAILED [${failReason}]: ${failNotes || 'Delivery issue'} at ${clock(simMin)}`,
    })

    setActionLoading(false)
    setFailModal(null)
  }

  const allStops = visible.flatMap(v => v.stops)
  const delivered = allStops.filter(s => s.state === 'DELIVERED').length
  const atRisk = visible.reduce((n, v) => n + v.atRisk, 0)
  const onTheRoad = visible.filter(v => v.state === 'IN_TRANSIT' || v.state === 'RETURNING').length

  const insets: MapInsets = useMemo(() => ({
    left: isDriver ? 0 : 336,
    right: selected ? 400 : 0,
    bottom: 80,
    top: 0,
  }), [isDriver, selected])

  // ── Week 14: customer delivery receipt (proof of delivery) ─────────────────────────────────────────────────
  async function downloadReceipt(v: TripView, s: StopView) {
    try {
      // Only a delivery with recorded proof gets a receipt; a stop the clock has merely passed does not.
      const p = await deliveryProof(s.shipment.id, authToken)
      await downloadFile('/routes/receipt.pdf', authToken ?? null, {
        tracking_number: s.shipment.tracking_number, customer_name: s.shipment.customer_name, address: s.shipment.destination_address,
        delivered_at: proofTime(p), recipient: p.recipient_name, verified_by: proofMethod(p), weight_kg: s.shipment.weight_kg,
        vehicle: v.plan.vehicle.plate_number, driver: v.plan.driver?.full_name ?? null, hub: v.plan.hub.name,
      }, `receipt-${s.shipment.tracking_number}.pdf`)
    } catch (e) { setActionError(e instanceof TypeError ? 'Receipts need the backend to be running.' : (e as Error).message) }
  }

  // ── Week 12: recovery suggestions from the Optimization Agent ──────────────────────────────────────────────
  const toRouteVehicle = (v: Vehicle, d: Driver | null): RouteVehicle => ({ id: String(v.id), label: v.plate_number, capacity_kg: v.max_payload_kg,
    capacity_m3: v.max_volume_m3, vehicle_type: v.vehicle_type, max_shift_hours: Math.min(14, d?.max_driving_hours_per_day ?? 10), ...(d ? { driver_name: d.full_name } : {}) })
  /**
   * The live situation at one hub, in the shape the agent's API takes. Online, only stops really delivered count as
   * completed: one the simulated clock has merely passed must still be moved off a broken-down truck.
   */
  function fleetAtHub(hubId: number): FleetRouteIn[] {
    return views.filter(v => v.plan.hub.id === hubId).map(v => ({
      vehicle: toRouteVehicle(v.plan.vehicle, v.plan.driver),
      stops: v.plan.stops.map(s => ({ id: String(s.id), latitude: s.latitude!, longitude: s.longitude!, weight_kg: s.weight_kg, volume_m3: s.volume_m3,
        window_start: s.time_window_start, window_end: s.time_window_end, name: s.customer_name, address: s.destination_address, priority: s.priority })),
      departure: clock(v.plan.departMin),
      completed: Object.fromEntries(v.stops.filter(s => online ? s.shipment.status === 'DELIVERED' : s.state === 'DELIVERED').map(s => [String(s.shipment.id), clock(s.serviceEnd)])),
    }))
  }
  async function suggestFix(planId: string, kind: FixKind) {
    const v = views.find(x => x.plan.id === planId)
    if (!v) return
    const plate = v.plan.vehicle.plate_number
    // A reported delay is re-sequenced around; a late plan with no delay is re-routed; a blocked truck hands its stops on.
    const message = kind === 'blocked' ? `${plate} broke down` : v.delayMinutes > 0 ? `${plate} delayed ${Math.round(v.delayMinutes)} min` : `reroute ${plate}`
    setFix({ planId, plate, loading: true })
    const busy = new Set(views.map(x => x.plan.vehicle.id))
    const spares = vehicles.filter(x => x.assigned_hub_id === v.plan.hub.id && x.current_status === 'AVAILABLE' && !busy.has(x.id)).map(x => toRouteVehicle(x, null))
    try {
      const proposal = await routeOpsApi.disruption(message, { id: `hub-${v.plan.hub.id}`, latitude: v.plan.hub.latitude, longitude: v.plan.hub.longitude },
        fleetAtHub(v.plan.hub.id), spares, clock(simMin))
      setFix({ planId, plate, loading: false, proposal })
    } catch (e) {
      setFix({ planId, plate, loading: false, error: e instanceof TypeError ? 'The Optimization Agent needs the backend to be running.' : (e as Error).message })
    }
  }
  /** Applies an approved proposal to the live plan: new vehicle for moved stops, new visiting order everywhere. */
  async function approveFix() {
    const p = fix?.proposal
    if (!p || !onApplyRecovery) return
    try {
      const note = await onApplyRecovery(p, clock(simMin))
      if (note) setActionError(note)
      setFix(null)
    } catch (e) {
      setFix(f => (f ? { ...f, error: saveError(e) } : f))
    }
  }

  return (
    <div className="relative w-full h-full overflow-hidden bg-slate-900 select-none">
      {/* ── Background map ── */}
      <TrackingMap
        views={visible}
        colors={colors}
        selectedId={selected?.plan.id ?? null}
        hoveredId={hoveredId}
        onSelect={id => setSelectedId(id)}
        focusKey={plans.map(p => p.id).join()}
        insets={insets}
      />
      <SlaAlerts views={visible} onSuggest={!isDriver ? suggestFix : undefined} />
      {fix && <FixModal fix={fix} onClose={() => setFix(null)} onApprove={approveFix} />}

      {/* ── Floating trip list (dispatchers only) ── */}
      {!isDriver && (
        <div className="absolute top-4 left-4 z-20 w-80 max-h-[calc(100%-110px)] flex flex-col rounded-2xl bg-white/95 backdrop-blur shadow-xl border border-slate-200/80 overflow-hidden">
          <div className="px-4 py-3 border-b border-slate-100 flex items-center justify-between">
            <div>
              <p className="text-xs font-semibold text-slate-800">Fleet telemetry</p>
              <p className="text-[11px] text-slate-500">{onTheRoad} on the road · {delivered}/{allStops.length} delivered</p>
            </div>
            {atRisk > 0 && (
              <span className="text-[11px] font-semibold text-amber-700 bg-amber-50 px-2 py-0.5 rounded-full border border-amber-200">
                {atRisk} at SLA risk
              </span>
            )}
          </div>

          <div className="overflow-y-auto divide-y divide-slate-100">
            {views.length === 0 ? (
              <div className="p-4 text-xs text-slate-500 text-center">
                <p>No trips dispatched yet.</p>
                {onOpenPlanner && (
                  <button onClick={onOpenPlanner} className="mt-2 text-xs font-medium text-blue-600 hover:underline">
                    Open Dispatch Planner
                  </button>
                )}
              </div>
            ) : (
              withGps.map(v => {
                const isSelected = selected?.plan.id === v.plan.id
                const pct = v.kmTotal ? Math.min(100, Math.round((v.kmDone / v.kmTotal) * 100)) : 0
                return (
                  <button
                    key={v.plan.id}
                    onClick={() => setSelectedId(isSelected ? null : v.plan.id)}
                    onMouseEnter={() => setHoveredId(v.plan.id)}
                    onMouseLeave={() => setHoveredId(null)}
                    className={`w-full text-left p-3 transition-colors ${isSelected ? 'bg-blue-50/60' : 'hover:bg-slate-50'}`}
                  >
                    <div className="flex items-center gap-2">
                      <span className="w-2.5 h-2.5 rounded-full" style={{ background: colors[v.plan.id] }} />
                      <span className="font-mono text-xs font-semibold text-slate-900">{v.plan.vehicle.plate_number}</span>
                      <span className="text-xs text-slate-400">·</span>
                      <span className="text-xs text-slate-600 truncate flex-1">{v.plan.driver?.full_name ?? 'Unassigned'}</span>
                      {v.gps && (
                        <span title={`Real position from the driver's phone${v.gps.accuracyM ? `, accurate to ${Math.round(v.gps.accuracyM)} m` : ''}`}
                          className="text-[10px] font-semibold px-1.5 py-0.5 rounded bg-emerald-50 text-emerald-700">Live GPS · {v.gps.ageS < 60 ? `${v.gps.ageS}s` : `${Math.round(v.gps.ageS / 60)}m`} ago</span>
                      )}
                      <span className="text-[10px] font-medium px-1.5 py-0.5 rounded" style={{ color: TRIP_STATE[v.state].color, background: `${TRIP_STATE[v.state].color}15` }}>
                        {TRIP_STATE[v.state].label}
                      </span>
                    </div>

                    <div className="mt-2 flex items-center gap-2">
                      <div className="flex-1 h-1.5 bg-slate-100 rounded-full overflow-hidden">
                        <div className="h-full rounded-full transition-all" style={{ width: `${pct}%`, background: colors[v.plan.id] }} />
                      </div>
                      <span className="text-[10px] text-slate-400 font-mono tabular-nums">{pct}%</span>
                    </div>

                    <div className="mt-1 flex items-center justify-between text-[11px] text-slate-500">
                      <span>{v.stops.filter(s => s.state === 'DELIVERED').length}/{v.stops.length} stops</span>
                      {v.nextStop && v.state !== 'ROUTE_BLOCKED' && (
                        <span>Next: {v.nextStop.shipment.customer_name.slice(0, 16)} · {clock(v.nextStop.eta)}</span>
                      )}
                    </div>
                  </button>
                )
              })
            )}
          </div>
        </div>
      )}

      {/* ── Driver banner if no trip ── */}
      {isDriver && !myTrip && (
        <div className="absolute inset-0 flex items-center justify-center pointer-events-none">
          <div className="rounded-2xl bg-white shadow-lg px-6 py-5 text-center pointer-events-auto">
            <p className="text-sm font-medium text-slate-800">No trip assigned to you right now.</p>
            <p className="text-xs text-slate-500 mt-1">When a dispatcher assigns you to a route, your live stops will appear here.</p>
          </div>
        </div>
      )}

      {/* ── Selected trip drawer (right side) ── */}
      {selected && (
        <TripDrawer
          trip={selected}
          color={colors[selected.plan.id]}
          simMin={simMin}
          actions={actions}
          actionError={actionError}
          onClearError={() => setActionError(null)}
          onReceipt={isDriver ? undefined : s => downloadReceipt(selected, s)}
          onClose={() => setSelectedId(null)}
        />
      )}

      {/* ── Playback bar (bottom) ── */}
      <div className="absolute bottom-4 left-1/2 -translate-x-1/2 z-20 flex items-center gap-3 px-4 py-2.5 rounded-2xl bg-white/95 backdrop-blur shadow-xl border border-slate-200/80">
        <button
          onClick={() => setPlaying(p => !p)}
          title="Space to play / pause"
          className="w-8 h-8 flex items-center justify-center rounded-xl bg-slate-900 text-white hover:bg-slate-800 transition-colors"
        >
          {playing ? (
            <svg viewBox="0 0 24 24" className="w-4 h-4 fill-current"><rect x="6" y="5" width="4" height="14" rx="1" /><rect x="14" y="5" width="4" height="14" rx="1" /></svg>
          ) : (
            <svg viewBox="0 0 24 24" className="w-4 h-4 fill-current translate-x-0.5"><polygon points="6 4 20 12 6 20 6 4" /></svg>
          )}
        </button>

        <span className="font-mono text-sm font-semibold text-slate-900 tabular-nums w-12 text-center">
          {clock(simMin)}
        </span>

        <input
          type="range"
          min={DAY_START}
          max={DAY_END}
          value={simMin}
          onChange={e => setSimMin(Number(e.target.value))}
          className="w-48 sm:w-64 accent-blue-600 cursor-pointer"
        />

        <div className="flex items-center gap-1 bg-slate-100 rounded-xl p-0.5">
          {RATES.map((r, i) => (
            <button
              key={r.label}
              onClick={() => setRate(i)}
              className={`px-2 py-0.5 text-xs font-semibold rounded-lg transition-colors ${rate === i ? 'bg-white text-slate-900 shadow-xs' : 'text-slate-500 hover:text-slate-700'}`}
            >
              {r.label}
            </button>
          ))}
        </div>

        <button
          onClick={() => { setEvents({}); setSimMin(lastRecordedMinute(shipments) ?? toMinutes('08:20')) }}
          title="Reset reported events and rewind to 08:20"
          className="text-xs text-slate-500 hover:text-slate-800 px-2 py-1 rounded-lg hover:bg-slate-100 transition-colors"
        >
          Reset
        </button>
      </div>

      {/* ── Confirm Delivery Modal ── */}
      {deliverModal && (
        <div className="fixed inset-0 z-[1000] flex items-center justify-center p-4 bg-black/40 backdrop-blur-xs">
          <div className="bg-white rounded-2xl shadow-2xl w-full max-w-md p-5 space-y-4">
            <div className="flex items-center justify-between border-b border-slate-100 pb-3">
              <div>
                <p className="font-bold text-slate-900 text-sm">Proof of Delivery Handover</p>
                <p className="text-xs text-slate-500 font-mono">{deliverModal.shipment.tracking_number}</p>
              </div>
              <button onClick={() => setDeliverModal(null)} className="text-slate-400 hover:text-slate-600">✕</button>
            </div>
            <div className="space-y-3">
              {actionError && (
                <div className="rounded-lg bg-rose-50 border border-rose-200 p-2.5 text-xs text-rose-700">
                  ⚠ {actionError}
                </div>
              )}
              <ProofFields draft={proof} onChange={setProof} />
              <div className="bg-slate-50 rounded-lg p-2.5 text-xs text-slate-600 space-y-1">
                <p><b>Address:</b> {deliverModal.shipment.destination_address}</p>
                <p><b>Parcel Weight:</b> {deliverModal.shipment.weight_kg} kg</p>
                <p><b>Handover Time:</b> {clock(simMin)}</p>
              </div>
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button onClick={() => setDeliverModal(null)} className="px-3 py-2 rounded-lg text-xs font-semibold border border-slate-200 text-slate-600 hover:bg-slate-50">Cancel</button>
              <button
                onClick={handleConfirmDelivery}
                disabled={actionLoading || !proofOf(proof)}
                className="px-4 py-2 rounded-lg text-xs font-bold bg-emerald-600 text-white hover:bg-emerald-700 disabled:opacity-50"
              >
                {actionLoading ? 'Confirming...' : 'Confirm Delivery ✓'}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* ── Report Failure Modal ── */}
      {failModal && (
        <div className="fixed inset-0 z-[1000] flex items-center justify-center p-4 bg-black/40 backdrop-blur-xs">
          <div className="bg-white rounded-2xl shadow-2xl w-full max-w-md p-5 space-y-4">
            <div className="flex items-center justify-between border-b border-slate-100 pb-3">
              <div>
                <p className="font-bold text-slate-900 text-sm">Report Delivery Failure</p>
                <p className="text-xs text-slate-500 font-mono">{failModal.shipment.tracking_number}</p>
              </div>
              <button onClick={() => setFailModal(null)} className="text-slate-400 hover:text-slate-600">✕</button>
            </div>
            <div className="space-y-3">
              {actionError && (
                <div className="rounded-lg bg-rose-50 border border-rose-200 p-2.5 text-xs text-rose-700">
                  ⚠ {actionError}
                </div>
              )}
              <div>
                <label className="text-xs font-semibold text-slate-600 block mb-1">Standard Failure Reason</label>
                <select
                  value={failReason}
                  onChange={e => setFailReason(e.target.value as TransitFailureReason)}
                  className="w-full border border-slate-200 rounded-lg px-3 py-2 text-sm text-slate-800 outline-none focus:border-rose-500 bg-white"
                >
                  <option value="CONSIGNEE_UNAVAILABLE">Consignee Unavailable / Door Locked</option>
                  <option value="INCORRECT_ADDRESS">Incorrect / Unreachable Address</option>
                  <option value="DAMAGED_PACKAGE">Damaged Parcel / Cargo Leakage</option>
                  <option value="ACCESS_RESTRICTED">Access Restricted (Gate/Security)</option>
                  <option value="CUSTOMER_REFUSED">Customer Refused Consignment</option>
                  <option value="VEHICLE_ISSUE">Vehicle Breakdown / Equipment Defect</option>
                  <option value="OTHER">Other Operational Issue</option>
                </select>
              </div>
              <div>
                <label className="text-xs font-semibold text-slate-600 block mb-1">Driver Incident Notes</label>
                <textarea
                  value={failNotes}
                  onChange={e => setFailNotes(e.target.value)}
                  placeholder="Explain why delivery could not be completed..."
                  rows={3}
                  className="w-full border border-slate-200 rounded-lg px-3 py-2 text-sm text-slate-800 outline-none focus:border-rose-500"
                />
              </div>
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <button onClick={() => setFailModal(null)} className="px-3 py-2 rounded-lg text-xs font-semibold border border-slate-200 text-slate-600 hover:bg-slate-50">Cancel</button>
              <button
                onClick={handleConfirmFailure}
                disabled={actionLoading}
                className="px-4 py-2 rounded-lg text-xs font-bold bg-rose-600 text-white hover:bg-rose-700 disabled:opacity-50"
              >
                {actionLoading ? 'Logging Failure...' : 'Report Failure ✕'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

type Actions = {
  delay: (t: TripView, minutes: number, reason: string) => void
  arrive: (t: TripView) => void
  deliver: (t: TripView) => void
  fail: (t: TripView) => void
  breakdown: (t: TripView) => void
}

function TripDrawer({ trip, color, simMin, actions, actionError, onClearError, onClose, onReceipt }: {
  onReceipt?: (s: StopView) => void
  trip: TripView; color: string; simMin: number; actions: Actions; actionError?: string | null; onClearError?: () => void; onClose: () => void
}) {
  const [tab, setTab] = useState<'overview' | 'stops' | 'activity'>('overview')
  const p = trip.plan
  const feed = feedFor(trip, emptyEvents(), simMin)

  return (
    <div className="absolute top-4 right-4 z-20 w-96 max-h-[calc(100%-110px)] flex flex-col rounded-2xl bg-white/95 backdrop-blur shadow-2xl border border-slate-200/80 overflow-hidden">
      {/* ── Drawer header ── */}
      <div className="p-4 border-b border-slate-100 flex items-start justify-between" style={{ background: `linear-gradient(135deg, ${color}10, transparent)` }}>
        <div>
          <div className="flex items-center gap-2">
            <span className="w-2.5 h-2.5 rounded-full" style={{ background: color }} />
            <span className="font-mono text-sm font-semibold text-slate-900">{p.vehicle.plate_number}</span>
            <span className="text-xs text-slate-500 font-medium">{p.vehicle.name}</span>
          </div>
          <p className="text-xs text-slate-500 mt-1">Driver: <span className="font-medium text-slate-700">{p.driver?.full_name ?? 'Unassigned'}</span> · Depot: {p.hub.name}</p>
        </div>
        <button onClick={onClose} className="text-slate-400 hover:text-slate-600 p-1 rounded-lg hover:bg-slate-100">
          <svg viewBox="0 0 24 24" className="w-4 h-4 fill-none stroke-current" strokeWidth="2"><line x1="18" y1="6" x2="6" y2="18" /><line x1="6" y1="6" x2="18" y2="18" /></svg>
        </button>
      </div>

      {/* ── Tabs ── */}
      <div className="px-4 border-b border-slate-100 flex gap-4 text-xs">
        {(['overview', 'stops', 'activity'] as const).map(t => (
          <button
            key={t}
            onClick={() => setTab(t)}
            className={`py-2.5 font-medium border-b-2 capitalize transition-colors ${tab === t ? 'border-blue-600 text-blue-600' : 'border-transparent text-slate-500 hover:text-slate-800'}`}
          >
            {t}
          </button>
        ))}
      </div>

      {/* ── Tab body ── */}
      <div className="flex-1 overflow-y-auto p-4 space-y-3">
        {actionError && (
          <div className="rounded-lg bg-rose-50 border border-rose-200 p-2.5 text-xs text-rose-700 flex items-center justify-between">
            <span>⚠ {actionError}</span>
            {onClearError && <button onClick={onClearError} className="text-rose-500 hover:text-rose-800 text-xs font-bold">✕</button>}
          </div>
        )}
        {tab === 'overview' && <Overview trip={trip} simMin={simMin} actions={actions} />}
        {tab === 'stops' && (
          <ol className="space-y-4">
            <Row dot={color} title={`Depart from ${p.hub.name}`} time={clock(p.departMin)} sub="Depot origin" />
            {trip.stops.map(s => <StopRow key={s.shipment.id} s={s} onReceipt={onReceipt} />)}
            <Row dot={color} title={`Return to ${p.hub.name}`} time={Number.isFinite(trip.endMin) ? clock(trip.endMin) : '—'} sub="Trip completion" last />
          </ol>
        )}
        {tab === 'activity' && (
          feed.length === 0
            ? <p className="text-sm text-slate-500">Nothing yet. The trip leaves at {clock(p.departMin)}.</p>
            : <ul className="space-y-3">{feed.map((f, i) => (
              <li key={i} className="flex gap-3 text-sm">
                <span className="font-mono text-xs text-slate-400 pt-0.5 w-11 flex-shrink-0">{clock(f.at)}</span>
                <span className={f.kind === 'blocked' || f.kind === 'failed' ? 'text-red-600' : f.kind === 'delay' ? 'text-amber-700' : 'text-slate-700'}>{f.text}</span>
              </li>
            ))}</ul>
        )}
      </div>
    </div>
  )
}

function Overview({ trip, simMin, actions }: { trip: TripView; simMin: number; actions: Actions }) {
  const [menu, setMenu] = useState<null | 'delay' | 'breakdown'>(null)
  const p = trip.plan
  const next = trip.nextStop
  const limit = (p.driver?.max_driving_hours_per_day ?? 10) * 60
  const blocked = trip.state === 'ROUTE_BLOCKED'
  const done = trip.state === 'COMPLETED'
  const started = simMin >= p.departMin

  const currentFsmStatus: ShipmentStatus = next
    ? (next.state === 'ARRIVED' ? 'ARRIVED' : 'IN_TRANSIT')
    : done
    ? 'DELIVERED'
    : 'ASSIGNED'

  return (
    <div className="space-y-4">
      {/* ── FSM Stepper Lifecycle Component ── */}
      <FsmProgressBar
        status={currentFsmStatus}
        delayMinutes={trip.delayMinutes}
        stopSequence={next ? next.index + 1 : undefined}
        timeWindow={next ? `${next.shipment.time_window_start}–${next.shipment.time_window_end}` : undefined}
      />

      {blocked && (
        <div className="rounded-xl bg-red-50 p-4 text-sm text-red-700">
          <p className="font-semibold">Vehicle broke down</p>
          <p className="mt-1">{trip.stops.filter(s => s.state === 'BLOCKED').length} remaining stops need another vehicle.</p>
        </div>
      )}

      {next && !blocked && !done && (
        <div className="rounded-xl border border-slate-200 p-4 space-y-3">
          <div className="flex items-center justify-between">
            <p className="text-xs font-medium text-slate-500">{next.state === 'ARRIVED' ? 'At stop (On site)' : 'Next stop'} · {next.index + 1} of {trip.stops.length}</p>
            <span className="font-mono text-xs text-blue-700 bg-blue-50 px-2 py-0.5 rounded border border-blue-100">{next.shipment.tracking_number}</span>
          </div>
          <p className="text-base font-semibold text-slate-900">{next.shipment.customer_name}</p>
          <p className="text-xs text-slate-500">{next.shipment.destination_address} · {next.shipment.weight_kg} kg</p>
          <div className="flex items-end justify-between pt-1">
            <div>
              <p className="text-xl font-bold text-slate-900 tabular-nums leading-none">{next.state === 'ARRIVED' ? 'Arrived' : clock(next.eta)}</p>
              <p className="text-xs text-slate-500 mt-1">
                {next.state === 'ARRIVED'
                  ? simMin < toMinutes(next.shipment.time_window_start) ? `waiting for the ${next.shipment.time_window_start} window` : 'ready for handover'
                  : `in ${fmtDur(next.eta - simMin)}`}
              </p>
            </div>
            <div className="text-right">
              <p className="text-xs text-slate-500">window</p>
              <p className="text-xs font-semibold text-slate-800">{next.shipment.time_window_start}–{next.shipment.time_window_end}</p>
            </div>
          </div>
          {next.late && <p className="text-xs text-amber-700 bg-amber-50 rounded-lg px-3 py-1.5 font-medium">Expected {fmtDur(next.lateBy)} after window closes</p>}

          {/* Interactive Driver Action Bar */}
          <div className="pt-2 border-t border-slate-100 flex gap-2">
            {next.state !== 'ARRIVED' && (
              <button
                onClick={() => actions.arrive(trip)}
                className="flex-1 px-3 py-1.5 rounded-lg text-xs font-bold bg-purple-600 text-white hover:bg-purple-700 shadow-xs"
              >
                Mark Arrived 📍
              </button>
            )}
            <button
              onClick={() => actions.deliver(trip)}
              className="flex-1 px-3 py-1.5 rounded-lg text-xs font-bold bg-emerald-600 text-white hover:bg-emerald-700 shadow-xs"
            >
              Confirm Delivery ✓
            </button>
            <button
              onClick={() => actions.fail(trip)}
              className="px-2.5 py-1.5 rounded-lg text-xs font-semibold bg-white border border-rose-300 text-rose-700 hover:bg-rose-50"
            >
              Fail ✕
            </button>
          </div>
        </div>
      )}
      {done && <div className="rounded-xl bg-emerald-50 p-4 text-sm text-emerald-700 font-medium">Trip completed and back at {p.hub.code}.</div>}

      <div className="grid grid-cols-2 gap-x-4 gap-y-3">
        <Metric label="Speed" value={`${Math.round(trip.speedKmh)} km/h`} />
        <Metric label="Driving today" value={fmtDur(trip.driveMinutes)} hint={`of ${limit / 60}h limit`} warn={trip.driveMinutes > limit * 0.85} />
        <Metric label="Fuel used" value={`${(trip.kmDone / p.vehicle.fuel_efficiency_kpl).toFixed(1)} L`} />
        <Metric label="Delays" value={trip.delayMinutes ? `+${trip.delayMinutes} min` : 'None'} warn={trip.delayMinutes > 0} />
      </div>

      {started && !blocked && !done && (
        <div>
          <p className="text-xs font-medium text-slate-500 mb-2">Report en-route disruption</p>
          <div className="grid grid-cols-3 gap-2">
            <IssueButton active={menu === 'delay'} onClick={() => setMenu(m => m === 'delay' ? null : 'delay')} label="Delay" icon="M12 7v5l3 2M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0z" />
            <IssueButton disabled={!next} onClick={() => actions.fail(trip)} label="Failed stop" icon="M6 6l12 12M18 6L6 18" />
            <IssueButton active={menu === 'breakdown'} danger onClick={() => setMenu(m => m === 'breakdown' ? null : 'breakdown')} label="Breakdown" icon="M12 9v4m0 4h.01M10.3 3.9L1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z" />
          </div>
          {menu === 'delay' && (
            <div className="mt-2 flex gap-2">
              {[{ m: 15, r: 'traffic' }, { m: 30, r: 'road closure' }, { m: 60, r: 'loading issue' }].map(o => (
                <button key={o.m} onClick={() => { actions.delay(trip, o.m, o.r); setMenu(null) }} className="flex-1 rounded-lg border border-amber-200 bg-amber-50 py-2 text-sm text-amber-800 hover:bg-amber-100">+{o.m} min<span className="block text-xs text-amber-600">{o.r}</span></button>
              ))}
            </div>
          )}
          {menu === 'breakdown' && (
            <div className="mt-2 rounded-lg bg-red-50 p-3 flex items-center gap-3">
              <p className="text-sm text-red-700 flex-1">Stop this trip and flag its remaining stops?</p>
              <button onClick={() => { actions.breakdown(trip); setMenu(null) }} className="px-3 py-1.5 rounded-lg bg-red-600 text-white text-sm font-medium hover:bg-red-700">Confirm</button>
            </div>
          )}
          <p className="text-xs text-slate-400 mt-2">Later ETAs update immediately and every report is written to the audit log.</p>
        </div>
      )}
    </div>
  )
}

function Metric({ label, value, hint, warn }: { label: string; value: string; hint?: string; warn?: boolean }) {
  return (
    <div>
      <p className="text-xs text-slate-500">{label}</p>
      <p className={`text-base font-semibold tabular-nums ${warn ? 'text-amber-600' : 'text-slate-900'}`}>{value}</p>
      {hint && <p className="text-xs text-slate-400">{hint}</p>}
    </div>
  )
}

function IssueButton({ label, icon, onClick, active, danger, disabled }: { label: string; icon: string; onClick: () => void; active?: boolean; danger?: boolean; disabled?: boolean }) {
  const tone = active
    ? danger ? 'border-red-300 bg-red-50 text-red-700' : 'border-amber-300 bg-amber-50 text-amber-800'
    : danger ? 'border-slate-200 text-red-600 hover:bg-red-50' : 'border-slate-200 text-slate-700 hover:bg-slate-50'
  return (
    <button onClick={onClick} disabled={disabled} className={`flex flex-col items-center gap-1.5 rounded-xl border py-3 text-sm transition-colors disabled:opacity-40 ${tone}`}>
      <svg viewBox="0 0 24 24" className="w-5 h-5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d={icon} /></svg>
      {label}
    </button>
  )
}

function Row({ dot, title, time, sub, last, children }: { dot: string; title: string; time: string; sub: string; last?: boolean; children?: React.ReactNode }) {
  return (
    <li className="relative pl-7 pb-5">
      {!last && <span className="absolute left-[6px] top-4 bottom-0 w-px bg-slate-200" />}
      <span className="absolute left-0 top-1 w-[13px] h-[13px] rounded-full border-2 border-white shadow" style={{ background: dot }} />
      <div className="flex items-baseline gap-3">
        <p className="text-sm font-medium text-slate-900 flex-1">{title}</p>
        <span className="font-mono text-sm text-slate-500">{time}</span>
      </div>
      <p className="text-xs text-slate-500 mt-0.5">{sub}</p>
      {children}
    </li>
  )
}

function mapStopStateToStatus(st: string): ShipmentStatus {
  switch (st) {
    case 'DELIVERED':
      return 'DELIVERED'
    case 'ARRIVED':
      return 'ARRIVED'
    case 'FAILED':
      return 'FAILED'
    case 'NEXT':
      return 'IN_TRANSIT'
    default:
      return 'ASSIGNED'
  }
}

function StopRow({ s, onReceipt }: { s: StopView; onReceipt?: (s: StopView) => void }) {
  return (
    <Row dot={STOP_COLOR[s.state]} title={s.shipment.customer_name} time={Number.isFinite(s.eta) ? clock(s.eta) : '—'} sub={`${STOP_LABEL[s.state]} · window ${s.shipment.time_window_start}–${s.shipment.time_window_end}`}>
      <div className="mt-1 flex items-center justify-between gap-2">
        {s.late && s.state !== 'FAILED' ? (
          <p className={`text-xs ${s.state === 'DELIVERED' ? 'text-red-600' : 'text-amber-700'}`}>
            {s.state === 'DELIVERED' ? `Delivered ${fmtDur(s.lateBy)} late` : `Expected ${fmtDur(s.lateBy)} late`}
          </p>
        ) : <span />}
        {s.state === 'DELIVERED' && onReceipt && (
          <button onClick={() => onReceipt(s)} className="text-xs font-medium text-violet-700 hover:text-violet-900">Receipt</button>
        )}
        <FsmProgressBar compact status={mapStopStateToStatus(s.state)} />
      </div>
    </Row>
  )
}


/** The agent's recovery proposal, for the dispatcher to approve or dismiss. Nothing changes until approved. */
function FixModal({ fix, onClose, onApprove }: {
  fix: { plate: string; loading: boolean; proposal?: DisruptionProposal; error?: string }
  onClose: () => void
  onApprove: () => void
}) {
  const p = fix.proposal
  const moved = p?.changes.filter(c => c.from_vehicle !== c.to_vehicle) ?? []
  const retimed = p?.changes.filter(c => c.from_vehicle === c.to_vehicle && c.old_eta !== c.new_eta) ?? []
  return (
    <div className="absolute inset-0 z-[600] flex items-center justify-center bg-slate-900/30 p-4" role="dialog" aria-modal="true" aria-label={`Recovery plan for ${fix.plate}`}>
      <div className="w-full max-w-lg rounded-2xl bg-white shadow-2xl ring-1 ring-slate-900/5 p-5 max-h-[85vh] overflow-y-auto">
        <div className="flex items-start justify-between gap-3">
          <div><p className="text-xs font-medium text-violet-700">Optimization Agent · suggestion</p><p className="text-base font-semibold text-slate-900">Recovery plan for {fix.plate}</p></div>
          <button onClick={onClose} aria-label="Close" className="text-slate-400 hover:text-slate-700">✕</button>
        </div>
        {fix.loading && <p className="mt-4 text-sm text-slate-500">Working out the best recovery…</p>}
        {fix.error && <p className="mt-4 text-sm text-red-600">{fix.error}</p>}
        {p && (
          <>
            <p className="mt-3 text-sm text-slate-700">{p.summary}</p>
            <div className="mt-3 grid grid-cols-2 gap-2 text-center">
              <div className="rounded-xl bg-slate-50 px-3 py-2"><p className="text-lg font-semibold text-slate-900 tabular-nums">{Math.round(p.late_minutes_before)} min</p><p className="text-xs text-slate-500">late now</p></div>
              <div className="rounded-xl bg-emerald-50 px-3 py-2"><p className="text-lg font-semibold text-emerald-700 tabular-nums">{Math.round(p.late_minutes_after)} min</p><p className="text-xs text-slate-500">late after the fix</p></div>
            </div>
            {moved.length > 0 && (
              <div className="mt-3">
                <p className="text-xs font-medium text-slate-500">Stops moved to another vehicle</p>
                <ul className="mt-1 space-y-1 text-sm text-slate-700">{moved.map(c => <li key={c.stop_id}>{c.name}: {c.from_vehicle} → <b>{c.to_vehicle ?? 'unassigned'}</b>{c.new_eta ? ` · ETA ${c.new_eta}` : ''}</li>)}</ul>
              </div>
            )}
            {retimed.length > 0 && (
              <div className="mt-3">
                <p className="text-xs font-medium text-slate-500">New ETAs</p>
                <ul className="mt-1 space-y-1 text-sm text-slate-700">{retimed.map(c => <li key={c.stop_id}>{c.name}: {c.old_eta ?? '—'} → <b>{c.new_eta ?? '—'}</b></li>)}</ul>
              </div>
            )}
            {Object.keys(p.unassigned).length > 0 && <p className="mt-3 text-xs text-amber-700">Could not place: {Object.entries(p.unassigned).map(([id, why]) => `${id} (${why})`).join(', ')}</p>}
            {p.violations.length > 0 && <p className="mt-2 text-xs text-red-600">{p.violations.join(' · ')}</p>}
            <div className="mt-4 flex justify-end gap-2">
              <button onClick={onClose} className="px-4 py-2 text-sm rounded-lg ring-1 ring-slate-200 text-slate-700">Dismiss</button>
              <button onClick={onApprove} className="px-4 py-2 text-sm rounded-lg bg-violet-600 text-white font-semibold hover:bg-violet-700">Approve</button>
            </div>
          </>
        )}
      </div>
    </div>
  )
}

/** Local time of day (minutes) of the latest delivery or failure recorded in the last 24 hours, if any. */
function lastRecordedMinute(shipments: Shipment[]): number | null {
  const cutoff = Date.now() - 24 * 3600_000
  let latest: Date | null = null
  for (const s of shipments) {
    if ((s.status !== 'DELIVERED' && s.status !== 'FAILED') || !s.updated_at || s.dispatch_time == null) continue
    const at = new Date(/Z|[+-]\d\d:\d\d$/.test(s.updated_at) ? s.updated_at : `${s.updated_at}Z`)
    if (at.getTime() >= cutoff && (!latest || at > latest)) latest = at
  }
  if (!latest) return null
  const ist = new Date(latest.toLocaleString('en-US', { timeZone: 'Asia/Kolkata' }))
  return Math.max(toMinutes('08:20'), ist.getHours() * 60 + ist.getMinutes())
}
