import React, { useState, useEffect, useMemo } from 'react'
import { trackingApi } from '../../lib/trackingApi'
import type { Driver, Hub, Shipment, Vehicle } from '../../lib/types'
import { arriveAtStop, deliverShipment, departShipment, failDelivery, reportDelay as apiReportDelay } from '../../lib/transitApi'
import { API_V1, ApiError } from '../../lib/api'
import ProofFields, { emptyProof, proofOf, type ProofDraft } from '../delivery/ProofOfDelivery'
import DriverRouteMap, { type DriverMapStop } from './DriverRouteMap'

interface MobileDriverCockpitProps {
  shipments: Shipment[]
  vehicle: Vehicle | null
  driver: Driver | null
  hub: Hub | null
  authToken: string | null
  /** Whose device data this is ("user:<id>" or "demo"): cached stops and queued actions are stored per account. */
  accountKey: string
  /** Shown until the manifest names the driver. */
  accountName?: string
  onUpdateShipmentStatus: (shipmentId: number, newStatus: string) => void
  onClose?: () => void
}

type OfflineAction = 'DEPART' | 'ARRIVE' | 'DELIVER' | 'FAIL' | 'DELAY'

interface QueuedAction {
  id: string
  actionType: OfflineAction
  shipmentId: number
  payload: any
  timestamp: string
  lastError?: string // set when the server rejected it on the last sync; kept for retry/review
}

// Subset of GET /transit/driver/manifest used by the cockpit
interface ServerManifest {
  driver_name: string
  vehicle_id: number | null
  vehicle_plate: string | null
  hub_code: string | null
  hub_latitude?: number | null
  hub_longitude?: number | null
  stops: Array<Pick<Shipment, 'tracking_number' | 'customer_name' | 'destination_address' | 'latitude' | 'longitude' | 'weight_kg' | 'volume_m3' | 'time_window_start' | 'time_window_end' | 'priority' | 'status'> & { shipment_id: number; sequence_index: number }>
}

// Phones get shared between drivers, so both entries are scoped to the account that created them. Another account
// never reads or sends them; they wait until their owner signs in again.
const manifestKey = (account: string) => `fleet_driver_manifest_cache:${account}`
const queueKey = (account: string) => `fleet_driver_offline_queue:${account}`
// Entries from before sign-in existed. Only the demo logins could have made them.
const LEGACY_MANIFEST_KEY = 'fleet_driver_manifest_cache'
const LEGACY_QUEUE_KEY = 'fleet_driver_offline_queue'

function readStored<T>(key: string): T | null {
  try {
    const saved = localStorage.getItem(key)
    return saved ? JSON.parse(saved) as T : null
  } catch {
    return null
  }
}

function readQueue(account: string): QueuedAction[] {
  return readStored<QueuedAction[]>(queueKey(account))
    ?? (account === 'demo' ? readStored<QueuedAction[]>(LEGACY_QUEUE_KEY) : null)
    ?? []
}

export default function MobileDriverCockpit({
  shipments,
  vehicle,
  driver,
  hub,
  authToken,
  accountKey,
  accountName,
  onUpdateShipmentStatus,
  onClose,
}: MobileDriverCockpitProps) {
  const [isOnline, setIsOnline] = useState<boolean>(navigator.onLine)
  const [offlineQueue, setOfflineQueue] = useState<QueuedAction[]>(() => readQueue(accountKey))
  const queueRef = React.useRef(offlineQueue)
  queueRef.current = offlineQueue
  const [activeTab, setActiveTab] = useState<'manifest' | 'cockpit' | 'queue'>('cockpit')
  const [actionLoading, setActionLoading] = useState(false)
  const [actionMessage, setActionMessage] = useState<{ type: 'success' | 'error'; text: string } | null>(null)

  // The signed-in driver's manifest from the server (cached for offline use); null in local demo mode
  const [manifest, setManifest] = useState<ServerManifest | null>(() => readStored<ServerManifest>(manifestKey(accountKey)))
  const [manifestState, setManifestState] = useState<'loading' | 'ready' | 'unlinked' | 'unavailable'>('loading')
  const [reload, setReload] = useState(0)
  // Status changes made on this device, applied on top of the server manifest
  const [localStatus, setLocalStatus] = useState<Record<number, Shipment['status']>>({})

  useEffect(() => {
    if (!authToken) return
    let cancelled = false
    fetch(`${API_V1}/transit/driver/manifest`, { headers: { Authorization: `Bearer ${authToken}` } })
      .then(async res => {
        if (cancelled) return
        if (res.status === 403) {
          // The server doesn't tie this account to a driver (any more): cached stops aren't theirs.
          setManifest(null)
          setManifestState('unlinked')
          try { localStorage.removeItem(manifestKey(accountKey)) } catch { /* storage unavailable */ }
          return
        }
        if (!res.ok) { setManifestState('unavailable'); return }
        const data: ServerManifest = await res.json()
        if (cancelled) return
        setManifest(data)
        setManifestState('ready')
        // Keep what is still waiting in the queue; everything else is now the server's word.
        setLocalStatus(prev => Object.fromEntries(Object.entries(prev).filter(([id]) => queueRef.current.some(a => !a.lastError && a.shipmentId === Number(id)))))
        try { localStorage.setItem(manifestKey(accountKey), JSON.stringify(data)) } catch { /* storage unavailable */ }
      })
      .catch(() => { if (!cancelled) setManifestState('unavailable') /* offline: keep the cached manifest */ })
    return () => { cancelled = true }
  }, [authToken, accountKey, reload])

  function updateStatus(id: number, status: Shipment['status']) {
    setLocalStatus(prev => ({ ...prev, [id]: status }))
    onUpdateShipmentStatus(id, status)
  }

  const driverName = manifest?.driver_name ?? driver?.full_name ?? accountName ?? null
  const vehiclePlate = manifest?.vehicle_plate ?? vehicle?.plate_number ?? null
  const hubCode = manifest?.hub_code ?? hub?.code ?? null
  const depot = manifest?.hub_latitude != null && manifest?.hub_longitude != null
    ? { lat: manifest.hub_latitude, lon: manifest.hub_longitude, code: manifest.hub_code ?? 'HUB' }
    : hub ? { lat: hub.latitude, lon: hub.longitude, code: hub.code } : null

  // Live location is opt-in: the browser only asks for permission when the driver taps "My location".
  const [userPos, setUserPos] = useState<{ lat: number; lon: number; accuracy: number } | null>(null)
  const [locating, setLocating] = useState<'off' | 'waiting' | 'on' | 'denied'>('off')
  const watchId = React.useRef<number | null>(null)
  // While location is on, the position is also shared with dispatch (Live Tracking), at most every 15 s.
  const lastShared = React.useRef(0)
  const [sharing, setSharing] = useState<{ ok: boolean; text: string } | null>(null)
  function shareWithDispatch(p: GeolocationPosition) {
    if (!authToken || Date.now() - lastShared.current < 15000) return
    lastShared.current = Date.now()
    trackingApi.share(authToken, p)
      .then(r => setSharing(r.stored || r.reason === 'too soon after the last position' ? { ok: true, text: 'Dispatch can see your location' } : { ok: false, text: `Not shared: ${r.reason}` }))
      .catch(e => setSharing({ ok: false, text: (e as Error).message }))
  }
  function toggleLocation() {
    if (watchId.current !== null) {
      navigator.geolocation.clearWatch(watchId.current); watchId.current = null; setUserPos(null); setLocating('off'); setSharing(null); return
    }
    if (!('geolocation' in navigator)) { setLocating('denied'); return }
    setLocating('waiting')
    watchId.current = navigator.geolocation.watchPosition(
      p => { setUserPos({ lat: p.coords.latitude, lon: p.coords.longitude, accuracy: p.coords.accuracy }); setLocating('on'); shareWithDispatch(p) },
      () => { if (watchId.current !== null) navigator.geolocation.clearWatch(watchId.current); watchId.current = null; setLocating('denied') },
      { enableHighAccuracy: true, maximumAge: 10000 },
    )
  }
  useEffect(() => () => { if (watchId.current !== null) navigator.geolocation.clearWatch(watchId.current) }, [])

  // Delivery Modal
  const [deliverModalStop, setDeliverModalStop] = useState<Shipment | null>(null)
  const [proof, setProof] = useState<ProofDraft>(emptyProof)

  // Fail Modal
  const [failModalStop, setFailModalStop] = useState<Shipment | null>(null)
  const [failReason, setFailReason] = useState('CONSIGNEE_UNAVAILABLE')
  const [failNotes, setFailNotes] = useState('')

  // Save queue to local storage
  useEffect(() => {
    try {
      localStorage.setItem(queueKey(accountKey), JSON.stringify(offlineQueue))
      localStorage.removeItem(LEGACY_MANIFEST_KEY)
      if (accountKey === 'demo') localStorage.removeItem(LEGACY_QUEUE_KEY)   // now held under the demo account
    } catch (e) {
      console.error('Failed to persist offline queue:', e)
    }
  }, [offlineQueue, accountKey])

  // Track online/offline status
  useEffect(() => {
    const handleOnline = () => {
      setIsOnline(true)
      syncOfflineQueue()
    }
    const handleOffline = () => setIsOnline(false)

    window.addEventListener('online', handleOnline)
    window.addEventListener('offline', handleOffline)
    return () => {
      window.removeEventListener('online', handleOnline)
      window.removeEventListener('offline', handleOffline)
    }
  }, [offlineQueue, authToken])

  // Driver stops for assigned vehicle
  const assignedStops = useMemo<Shipment[]>(() => {
    if (manifest) {
      return [...manifest.stops]
        .sort((a, b) => a.sequence_index - b.sequence_index)
        .map(st => ({
          ...st,
          id: st.shipment_id,
          hub_id: 0,
          assigned_vehicle_id: manifest.vehicle_id,
          status: localStatus[st.shipment_id] ?? st.status,
        }))
    }
    if (!vehicle) return []
    return shipments
      .filter(s => s.assigned_vehicle_id === vehicle.id)
      .sort((a, b) => a.time_window_start.localeCompare(b.time_window_start))
  }, [manifest, localStatus, shipments, vehicle])

  const nextStop = assignedStops.find(s => s.status === 'ASSIGNED' || s.status === 'IN_TRANSIT' || s.status === 'ARRIVED') ?? null
  // The driver can browse any stop; actions stay on the current one so stops are still served in order.
  const [viewStopId, setViewStopId] = useState<number | null>(null)
  const shown = assignedStops.find(s => s.id === viewStopId) ?? nextStop
  const shownIndex = shown ? assignedStops.findIndex(s => s.id === shown.id) : -1
  const isShownCurrent = !!shown && shown.id === nextStop?.id
  const mapStops: DriverMapStop[] = assignedStops
    .filter(s => s.latitude != null && s.longitude != null)
    .map((s, i) => ({ id: s.id, seq: i + 1, name: s.customer_name, address: s.destination_address, lat: s.latitude as number, lon: s.longitude as number, window: `${s.time_window_start}–${s.time_window_end}`, status: s.status }))
  const browse = (step: number) => {
    const target = assignedStops[shownIndex + step]
    if (target) setViewStopId(target.id === nextStop?.id ? null : target.id)
  }
  const completedCount = assignedStops.filter(s => s.status === 'DELIVERED').length
  const progressPct = assignedStops.length > 0 ? Math.round((completedCount / assignedStops.length) * 100) : 0

  // Batch sync offline queue to backend
  async function syncOfflineQueue() {
    if (offlineQueue.length === 0 || !authToken) return
    const sent = offlineQueue
    setActionLoading(true)
    try {
      const res = await fetch(`${API_V1}/transit/driver/offline-sync`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${authToken}`,
        },
        body: JSON.stringify({
          actions: sent.map(a => ({
            action_id: a.id,
            action_type: a.actionType,
            shipment_id: a.shipmentId,
            client_timestamp: a.timestamp,
            payload: a.payload,
          })),
        }),
      })

      if (res.ok) {
        const data: { applied_count: number; failed_count: number; results: Array<{ action_id: string; success: boolean; error?: string | null }> } = await res.json()
        const outcome = new Map(data.results.map(r => [r.action_id, r]))
        const sentIds = new Set(sent.map(a => a.id))
        // Remove only what the server applied; rejected actions stay queued with their error.
        // Actions queued while this request was in flight are left untouched.
        setOfflineQueue(prev => prev.flatMap(a => {
          if (!sentIds.has(a.id)) return [a]
          const r = outcome.get(a.id)
          if (r?.success) return []
          return [{ ...a, lastError: r?.error ?? 'Not processed by server' }]
        }))
        // A refused action didn't happen: show the server's status for that stop again, and re-read the manifest.
        setLocalStatus(prev => {
          const next = { ...prev }
          for (const r of data.results) if (!r.success) delete next[sent.find(a => a.id === r.action_id)?.shipmentId ?? -1]
          return next
        })
        setReload(n => n + 1)
        if (data.failed_count > 0) {
          const firstError = data.results.find(r => !r.success)?.error
          setActionMessage({
            type: 'error',
            text: `Synced ${data.applied_count}; ${data.failed_count} action(s) were rejected and kept in the queue${firstError ? `: ${firstError}` : ''}`,
          })
        } else {
          setActionMessage({ type: 'success', text: `Synced ${data.applied_count} offline actions successfully!` })
        }
      }
    } catch (err: any) {
      console.error('Offline sync error:', err)
    } finally {
      setActionLoading(false)
    }
  }

  /**
   * Sends one action. 'sent': the server applied it. 'queue': it never reached the server (no signal, or the server is
   * down), so it waits on this phone. 'refused': the server said no; nothing happened, and the driver sees why.
   */
  async function send(call: () => Promise<unknown>): Promise<'sent' | 'queue' | 'refused'> {
    if (!isOnline || !authToken) return 'queue'
    try {
      await call()
      return 'sent'
    } catch (err) {
      if (err instanceof ApiError && err.status < 500) {
        setActionMessage({ type: 'error', text: err.message })
        return 'refused'
      }
      return 'queue'
    }
  }
  /** A stop still at the depot departs first; there is no shortcut from ASSIGNED. */
  const departFirst = async (s: Shipment) => { if (s.status === 'ASSIGNED') await departShipment(s.id, undefined, 'On the road', authToken) }
  const queueDepartFirst = (s: Shipment) => { if (s.status === 'ASSIGNED') queueOfflineAction('DEPART', s.id, {}) }

  // Handle Arrive
  async function handleArrive(s: Shipment) {
    setActionLoading(true)
    setActionMessage(null)
    const lat = s.latitude || 19.0760
    const lng = s.longitude || 72.8777
    const outcome = await send(async () => { await departFirst(s); await arriveAtStop(s.id, lat, lng, 'Driver checked in on mobile', authToken) })
    if (outcome !== 'refused') {
      if (outcome === 'queue') { queueDepartFirst(s); queueOfflineAction('ARRIVE', s.id, { latitude: lat, longitude: lng, notes: 'Queued arrive' }) }
      else setActionMessage({ type: 'success', text: `Checked in at ${s.customer_name}!` })
      updateStatus(s.id, 'ARRIVED')
    }
    setActionLoading(false)
  }

  // Handle Confirm Delivery: only with real proof (the customer's code or a drawn signature)
  async function handleConfirmDelivery() {
    const ready = proofOf(proof)
    if (!deliverModalStop || !ready) return
    const s = deliverModalStop
    setActionLoading(true)
    setActionMessage(null)
    const outcome = await send(() => deliverShipment(s.id, ready.recipient, ready.proof, 'Handed over on mobile cockpit', authToken))
    setActionLoading(false)
    if (outcome === 'refused') return          // keep the form open so the driver can fix it
    if (outcome === 'queue') queueOfflineAction('DELIVER', s.id, { recipient_name: ready.recipient, ...ready.proof })
    else setActionMessage({ type: 'success', text: `Delivered to ${ready.recipient}!` })
    updateStatus(s.id, 'DELIVERED')
    setDeliverModalStop(null)
    setProof(emptyProof())
  }

  // Handle Confirm Failure
  async function handleConfirmFailure() {
    if (!failModalStop) return
    const s = failModalStop
    setActionLoading(true)

    const notes = failNotes.trim().length >= 3 ? failNotes : 'Reported from the driver app'
    const outcome = await send(async () => { await departFirst(s); await failDelivery(s.id, failReason as any, notes, authToken) })
    if (outcome === 'refused') { setActionLoading(false); return }
    if (outcome === 'queue') { queueDepartFirst(s); queueOfflineAction('FAIL', s.id, { reason_code: failReason, notes }) }
    else setActionMessage({ type: 'error', text: `Marked stop failed: ${failReason}` })
    updateStatus(s.id, 'FAILED')

    setFailModalStop(null)
    setFailNotes('')
    setActionLoading(false)
  }

  // Handle Delay
  async function handleReportDelay(s: Shipment, minutes: number, reason: string) {
    setActionLoading(true)
    const outcome = await send(async () => { await departFirst(s); await apiReportDelay(s.id, minutes, reason, authToken) })
    if (outcome === 'queue') { queueDepartFirst(s); queueOfflineAction('DELAY', s.id, { delay_minutes: minutes, reason }) }
    else if (outcome === 'sent') setActionMessage({ type: 'success', text: `+${minutes} min delay reported (${reason})` })
    if (outcome !== 'refused' && s.status === 'ASSIGNED') updateStatus(s.id, 'IN_TRANSIT')
    setActionLoading(false)
  }

  function queueOfflineAction(actionType: OfflineAction, shipmentId: number, payload: any) {
    const item: QueuedAction = {
      id: `act-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
      actionType,
      shipmentId,
      payload,
      timestamp: new Date().toISOString(),
    }
    setOfflineQueue(prev => [...prev, item])
    setActionMessage({
      type: 'success',
      text: `Action saved offline. Queued (${offlineQueue.length + 1} pending).`,
    })
  }

  return (
    <div className="w-full max-w-md mx-auto bg-slate-900 min-h-screen text-slate-100 flex flex-col font-sans select-none pb-20">
      {/* ── Top Header Bar ── */}
      <header className="sticky top-0 z-30 bg-slate-900/95 backdrop-blur border-b border-slate-800 px-4 py-3 flex items-center justify-between">
        <div className="flex items-center gap-2.5">
          <div className="w-9 h-9 rounded-xl bg-emerald-500/20 text-emerald-400 border border-emerald-500/30 flex items-center justify-center font-bold text-sm">
            {driverName ? driverName.slice(0, 2).toUpperCase() : 'DR'}
          </div>
          <div>
            <h1 className="text-sm font-bold text-white flex items-center gap-1.5">
              {driverName || 'Driver'}
              <span className={`inline-block w-2 h-2 rounded-full ${isOnline ? 'bg-emerald-400' : 'bg-amber-400 animate-pulse'}`} />
            </h1>
            <p className="text-[11px] text-slate-400">
              {vehiclePlate || 'No vehicle'} · {hubCode || '—'}
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          {offlineQueue.length > 0 && (
            <button
              onClick={syncOfflineQueue}
              disabled={actionLoading}
              title={offlineQueue.filter(a => a.lastError).map(a => `${a.actionType} #${a.shipmentId}: ${a.lastError}`).join('\n') || 'Tap to sync now'}
              className="px-2 py-1 rounded-lg bg-amber-500/20 text-amber-300 border border-amber-500/40 text-[11px] font-semibold flex items-center gap-1"
            >
              <span>⚡</span> {offlineQueue.length} queued
              {offlineQueue.some(a => a.lastError) && <span className="text-rose-300">· {offlineQueue.filter(a => a.lastError).length} rejected</span>}
            </button>
          )}
          {onClose && (
            <button onClick={onClose} className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800">
              ✕
            </button>
          )}
        </div>
      </header>

      {/* ── Network & Notification Banner ── */}
      {!isOnline && (
        <div className="bg-amber-500/15 border-b border-amber-500/30 px-4 py-2 text-xs text-amber-300 flex items-center justify-between">
          <span>📡 Offline Mode Active — Actions will queue & auto-sync.</span>
          <span className="font-mono text-[10px] uppercase font-bold px-1.5 py-0.5 rounded bg-amber-500/30">Local Cache</span>
        </div>
      )}

      {actionMessage && (
        <div
          className={`px-4 py-2 text-xs border-b flex items-center justify-between ${
            actionMessage.type === 'success' ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30' : 'bg-rose-500/15 text-rose-300 border-rose-500/30'
          }`}
        >
          <span>{actionMessage.text}</span>
          <button onClick={() => setActionMessage(null)} className="text-xs font-bold opacity-60 hover:opacity-100">✕</button>
        </div>
      )}

      {/* ── Trip Progress Bar ── */}
      <div className="px-4 py-3 bg-slate-800/40 border-b border-slate-800 flex items-center justify-between text-xs">
        <div>
          <span className="text-slate-400">Shift Progress:</span>
          <span className="ml-1.5 font-bold text-white">{completedCount} of {assignedStops.length} stops</span>
        </div>
        <div className="w-28 h-2 rounded-full bg-slate-700 overflow-hidden">
          <div className="h-full bg-emerald-500 transition-all duration-300" style={{ width: `${progressPct}%` }} />
        </div>
      </div>

      {/* ── Route map: the approved plan, stops in order, truck at its last known point ── */}
      {mapStops.length > 0 && (
        <div className="relative h-72 border-b border-slate-800">
          <DriverRouteMap depot={depot} stops={mapStops} currentId={nextStop?.id ?? null} selectedId={shown?.id ?? null}
            plate={vehiclePlate ?? ''} userPos={userPos} onSelect={setViewStopId} />
          <button onClick={toggleLocation}
            className={`absolute top-2 right-2 z-[400] px-2.5 py-1 rounded-lg text-[11px] font-semibold shadow ${locating === 'on' ? 'bg-sky-500 text-white' : 'bg-white/95 text-slate-700'}`}>
            {locating === 'on' ? '● Live location on' : locating === 'waiting' ? 'Locating…' : locating === 'denied' ? 'Location unavailable' : '◎ My location'}
          </button>
          {locating === 'on' && sharing && (
            <p role="status" className={`absolute top-10 right-2 z-[400] max-w-[70%] px-2 py-1 rounded-lg text-[10px] font-medium shadow ${sharing.ok ? 'bg-emerald-50 text-emerald-800' : 'bg-amber-50 text-amber-800'}`}>{sharing.text}</p>
          )}
          <div className="absolute bottom-2 left-2 z-[400] flex items-center gap-2 px-2 py-1 rounded-lg bg-white/95 text-[10px] text-slate-600 shadow">
            <span className="flex items-center gap-1"><span className="w-2 h-2 rounded-full bg-blue-600" />Current</span>
            <span className="flex items-center gap-1"><span className="w-2 h-2 rounded-full bg-slate-500" />Upcoming</span>
            <span className="flex items-center gap-1"><span className="w-2 h-2 rounded-full bg-green-600" />Done</span>
          </div>
        </div>
      )}

      {/* ── Main View Content ── */}
      <div className="flex-1 p-4 space-y-4 overflow-y-auto">
        {/* Cockpit Card for Next Stop */}
        {shown ? (
          <div className="rounded-2xl bg-gradient-to-b from-slate-800 to-slate-800/80 border border-slate-700 p-4 shadow-xl">
            <div className="flex items-center justify-between mb-2 gap-2">
              <span className={`px-2 py-0.5 rounded-full text-[10px] font-bold tracking-wider uppercase border ${isShownCurrent ? 'bg-blue-500/20 text-blue-400 border-blue-500/30' : 'bg-slate-700/60 text-slate-300 border-slate-600'}`}>
                {isShownCurrent ? 'Current Active Stop' : `Stop ${shownIndex + 1} of ${assignedStops.length} · ${shown.status.replace(/_/g, ' ')}`}
              </span>
              <div className="flex items-center gap-1">
                <button onClick={() => browse(-1)} disabled={shownIndex <= 0} aria-label="Previous stop"
                  className="w-7 h-7 rounded-lg bg-slate-700/60 hover:bg-slate-700 text-slate-200 disabled:opacity-30 disabled:hover:bg-slate-700/60">‹</button>
                <button onClick={() => browse(1)} disabled={shownIndex >= assignedStops.length - 1} aria-label="Next stop"
                  className="w-7 h-7 rounded-lg bg-slate-700/60 hover:bg-slate-700 text-slate-200 disabled:opacity-30 disabled:hover:bg-slate-700/60">›</button>
              </div>
            </div>
            <p className="font-mono text-xs text-amber-400 font-semibold mb-1">
              Window: {shown.time_window_start} – {shown.time_window_end}
            </p>

            <h2 className="text-lg font-bold text-white leading-tight">{shown.customer_name}</h2>
            <p className="text-xs text-slate-300 mt-1 flex items-start gap-1.5">
              <span>📍</span> {shown.destination_address}
            </p>

            <div className="mt-3 grid grid-cols-2 gap-2 text-[11px] text-slate-400 bg-slate-900/60 p-2.5 rounded-xl border border-slate-800">
              <div>
                <span className="block text-[10px] text-slate-500">Weight & Vol</span>
                <span className="font-semibold text-slate-200">{shown.weight_kg} kg · {shown.volume_m3} m³</span>
              </div>
              <div>
                <span className="block text-[10px] text-slate-500">Tracking #</span>
                <span className="font-mono text-slate-200">{shown.tracking_number}</span>
              </div>
            </div>

            {/* Navigate along the planned route + call the consignee */}
            <div className="mt-3 grid grid-cols-2 gap-2">
              <a
                href={`https://www.google.com/maps/dir/?api=1&destination=${shown.latitude},${shown.longitude}&travelmode=driving`}
                target="_blank"
                rel="noopener noreferrer"
                className="flex items-center justify-center gap-1.5 py-2 rounded-xl bg-blue-600/20 hover:bg-blue-600/30 text-xs font-semibold text-blue-200 border border-blue-500/40 transition-colors"
              >
                <span>🧭</span> Navigate
              </a>
              <a
                href="tel:+919820011223"
                className="flex items-center justify-center gap-1.5 py-2 rounded-xl bg-slate-700/60 hover:bg-slate-700 text-xs font-semibold text-blue-300 border border-slate-600 transition-colors"
              >
                <span>📞</span> Call consignee
              </a>
            </div>

            {isShownCurrent ? (
              <>
            {/* Big Action Buttons */}
            <div className="mt-4 grid grid-cols-2 gap-2.5">
              {shown.status !== 'ARRIVED' ? (
                <button
                  onClick={() => handleArrive(shown)}
                  disabled={actionLoading}
                  className="col-span-2 py-3 rounded-xl bg-blue-600 hover:bg-blue-500 text-white font-bold text-sm shadow-lg shadow-blue-900/30 active:scale-[0.98] transition-transform flex items-center justify-center gap-1.5"
                >
                  <span>📍</span> Gate Check-In (ARRIVED)
                </button>
              ) : (
                <button
                  onClick={() => { setProof(emptyProof()); setActionMessage(null); setDeliverModalStop(shown) }}
                  disabled={actionLoading}
                  className="col-span-2 py-3.5 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white font-bold text-sm shadow-lg shadow-emerald-900/30 active:scale-[0.98] transition-transform flex items-center justify-center gap-1.5"
                >
                  <span>✓</span> Confirm Handover (DELIVER)
                </button>
              )}

              <button
                onClick={() => handleReportDelay(shown, 15, 'Traffic congestion on road')}
                disabled={actionLoading}
                className="py-2.5 rounded-xl bg-amber-500/10 hover:bg-amber-500/20 text-amber-300 border border-amber-500/30 text-xs font-semibold active:scale-[0.98] transition-transform"
              >
                ⏱ +15m Delay
              </button>

              <button
                onClick={() => setFailModalStop(shown)}
                disabled={actionLoading}
                className="py-2.5 rounded-xl bg-rose-500/10 hover:bg-rose-500/20 text-rose-300 border border-rose-500/30 text-xs font-semibold active:scale-[0.98] transition-transform"
              >
                ⚠ Report Issue
              </button>
            </div>
              </>
            ) : (
              <div className="mt-4 rounded-xl bg-slate-900/60 border border-slate-800 p-3 text-xs text-slate-400 flex items-center justify-between gap-2">
                <span>{shown.status === 'DELIVERED' ? 'Delivered.' : shown.status === 'FAILED' ? 'Marked as failed.' : 'Actions unlock when this becomes your current stop.'}</span>
                {nextStop && <button onClick={() => setViewStopId(null)} className="font-semibold text-blue-300 hover:text-blue-200 whitespace-nowrap">Back to current stop →</button>}
              </div>
            )}
          </div>
        ) : assignedStops.length === 0 ? (
          <div className="rounded-2xl bg-slate-800/40 border border-slate-700 p-6 text-center" role="status">
            <h3 className="text-sm font-bold text-white">
              {manifestState === 'loading' ? 'Loading your stops…' : manifestState === 'unlinked' ? 'No driver profile linked' : manifestState === 'unavailable' ? 'Can’t load your stops' : 'No stops assigned'}
            </h3>
            <p className="text-xs text-slate-400 mt-1">
              {manifestState === 'unlinked' ? 'This account isn’t linked to a driver profile yet. Ask your administrator to link it.'
                : manifestState === 'unavailable' ? 'The server can’t be reached and no stops are saved on this device. Try again when you have a connection.'
                : manifestState === 'loading' ? 'Fetching today’s route from dispatch.' : 'When a dispatcher assigns you a route, your stops will appear here.'}
            </p>
          </div>
        ) : (
          <div className="rounded-2xl bg-slate-800/40 border border-slate-700 p-6 text-center">
            <span className="text-3xl">🎉</span>
            <h3 className="text-sm font-bold text-white mt-2">All Assigned Stops Completed</h3>
            <p className="text-xs text-slate-400 mt-1">
              You have completed all scheduled deliveries. You may return to {hubCode || 'the depot'}.
            </p>
          </div>
        )}

        {/* ── Today's Stop Manifest List ── */}
        <div className="space-y-2">
          <h3 className="text-xs font-bold text-slate-400 uppercase tracking-wider px-1">
            Today's Stops ({assignedStops.length})
          </h3>

          <div className="space-y-2">
            {assignedStops.map((stop, i) => {
              const isCurrent = stop.id === nextStop?.id
              return (
                <div
                  key={stop.id}
                  role="button"
                  tabIndex={0}
                  aria-pressed={stop.id === shown?.id}
                  onClick={() => setViewStopId(isCurrent ? null : stop.id)}
                  onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); setViewStopId(isCurrent ? null : stop.id) } }}
                  className={`rounded-xl border p-3 flex items-center justify-between text-xs transition-colors cursor-pointer hover:border-slate-600 ${stop.id === shown?.id && !isCurrent ? 'ring-2 ring-blue-400/60' : ''} ${
                    isCurrent
                      ? 'bg-slate-800 border-blue-500/50 shadow-md'
                      : stop.status === 'DELIVERED'
                      ? 'bg-slate-900/40 border-slate-800 text-slate-500'
                      : 'bg-slate-800/30 border-slate-800 text-slate-300'
                  }`}
                >
                  <div className="flex items-center gap-3">
                    <span className="w-6 h-6 rounded-lg bg-slate-700/80 flex items-center justify-center font-bold text-[11px] text-slate-300">
                      {i + 1}
                    </span>
                    <div>
                      <p className={`font-semibold ${stop.status === 'DELIVERED' ? 'line-through text-slate-500' : 'text-white'}`}>
                        {stop.customer_name}
                      </p>
                      <p className="text-[11px] text-slate-400">{stop.destination_address.slice(0, 24)}...</p>
                    </div>
                  </div>

                  <div className="text-right">
                    <span
                      className={`inline-block px-2 py-0.5 rounded text-[10px] font-bold ${
                        stop.status === 'DELIVERED'
                          ? 'bg-emerald-500/20 text-emerald-400'
                          : stop.status === 'ARRIVED'
                          ? 'bg-purple-500/20 text-purple-400'
                          : stop.status === 'FAILED'
                          ? 'bg-rose-500/20 text-rose-400'
                          : 'bg-slate-700 text-slate-300'
                      }`}
                    >
                      {stop.status}
                    </span>
                    <span className="block text-[10px] text-slate-500 mt-0.5">{stop.time_window_start}</span>
                  </div>
                </div>
              )
            })}
          </div>
        </div>
      </div>

      {/* ── Handover Delivery Modal ── */}
      {deliverModalStop && (
        <div className="fixed inset-0 z-[1000] bg-black/70 backdrop-blur-sm flex items-end sm:items-center justify-center p-4">
          <div className="w-full max-w-sm rounded-2xl bg-slate-800 border border-slate-700 p-5 shadow-2xl">
            <h3 className="text-base font-bold text-white">Confirm Consignee Handover</h3>
            <p className="text-xs text-slate-400 mt-0.5">{deliverModalStop.customer_name} · {deliverModalStop.tracking_number}</p>

            <div className="mt-4">
              <ProofFields draft={proof} onChange={setProof} dark offline={!isOnline} />
              {actionMessage?.type === 'error' && <p role="alert" className="mt-3 rounded-lg bg-rose-500/15 px-3 py-2 text-xs text-rose-300">{actionMessage.text}</p>}
            </div>

            <div className="mt-5 grid grid-cols-2 gap-2">
              <button
                onClick={() => setDeliverModalStop(null)}
                className="py-2.5 rounded-xl bg-slate-700 text-slate-300 text-xs font-semibold hover:bg-slate-600"
              >
                Cancel
              </button>
              <button
                onClick={handleConfirmDelivery}
                disabled={actionLoading || !proofOf(proof)}
                className="py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-bold disabled:opacity-40"
              >
                Confirm Delivered
              </button>
            </div>
          </div>
        </div>
      )}

      {/* ── Failure Reporting Modal ── */}
      {failModalStop && (
        <div className="fixed inset-0 z-[1000] bg-black/70 backdrop-blur-sm flex items-end sm:items-center justify-center p-4">
          <div className="w-full max-w-sm rounded-2xl bg-slate-800 border border-slate-700 p-5 shadow-2xl">
            <h3 className="text-base font-bold text-white">Report Delivery Issue</h3>
            <p className="text-xs text-slate-400 mt-0.5">{failModalStop.customer_name}</p>

            <div className="mt-4 space-y-3">
              <div>
                <label className="block text-xs font-semibold text-slate-300 mb-1">Failure Reason</label>
                <select
                  value={failReason}
                  onChange={e => setFailReason(e.target.value)}
                  className="w-full px-3 py-2 rounded-xl bg-slate-900 border border-slate-700 text-white text-xs focus:outline-none focus:border-rose-500"
                >
                  <option value="CONSIGNEE_UNAVAILABLE">Consignee Unavailable / Door Locked</option>
                  <option value="INCORRECT_ADDRESS">Address Not Found / Incorrect</option>
                  <option value="CUSTOMER_REFUSED">Customer Refused Consignment</option>
                  <option value="ACCESS_RESTRICTED">Gated Access Denied / Security Hold</option>
                  <option value="DAMAGED_PACKAGE">Damaged in Transit</option>
                  <option value="OTHER">Other Issue</option>
                </select>
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-300 mb-1">Forensic Notes</label>
                <textarea
                  value={failNotes}
                  onChange={e => setFailNotes(e.target.value)}
                  rows={2}
                  placeholder="Details of call attempt or gate denial..."
                  className="w-full px-3 py-2 rounded-xl bg-slate-900 border border-slate-700 text-white text-xs focus:outline-none focus:border-rose-500"
                />
              </div>
            </div>

            <div className="mt-5 grid grid-cols-2 gap-2">
              <button
                onClick={() => setFailModalStop(null)}
                className="py-2.5 rounded-xl bg-slate-700 text-slate-300 text-xs font-semibold hover:bg-slate-600"
              >
                Cancel
              </button>
              <button
                onClick={handleConfirmFailure}
                disabled={actionLoading}
                className="py-2.5 rounded-xl bg-rose-600 hover:bg-rose-500 text-white text-xs font-bold"
              >
                Submit Incident
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

