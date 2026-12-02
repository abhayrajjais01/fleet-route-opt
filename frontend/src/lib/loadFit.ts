// ─── LOAD FIT (Route Planner selection) ──────────────────────────────────────
// Keeps the ticked orders within what the ticked vehicles can carry, by weight and by volume, so planning never
// starts from an impossible selection. When something has to go, the least urgent orders go first: lowest priority,
// then the latest delivery window (express and high-priority orders are kept). An order heavier or bulkier than the
// biggest ticked vehicle can't go on any of them. This is a quick check on the totals; the optimizer still packs
// each vehicle exactly and may leave an order unassigned with its reason.
import type { Shipment, Vehicle } from './types'

export interface Capacity { kg: number; m3: number; maxKg: number; maxM3: number; vehicles: number }
export interface Load { kg: number; m3: number }

const URGENCY: Record<string, number> = { EXPRESS: 0, HIGH: 1, STANDARD: 2, LOW: 3 }
const kgText = (kg: number) => `${Math.round(kg).toLocaleString('en-IN')} kg`
const m3Text = (m3: number) => `${(Math.round(m3 * 10) / 10).toLocaleString('en-IN')} m³`

export function capacityOf(vehicles: Vehicle[]): Capacity {
  return {
    kg: vehicles.reduce((a, v) => a + v.max_payload_kg, 0),
    m3: vehicles.reduce((a, v) => a + v.max_volume_m3, 0),
    maxKg: Math.max(0, ...vehicles.map(v => v.max_payload_kg)),
    maxM3: Math.max(0, ...vehicles.map(v => v.max_volume_m3)),
    vehicles: vehicles.length,
  }
}

export const loadOf = (orders: Shipment[]): Load => ({
  kg: orders.reduce((a, s) => a + s.weight_kg, 0),
  m3: orders.reduce((a, s) => a + s.volume_m3, 0),
})

/** Most urgent first: priority, then the window that closes soonest, then the lighter order. */
export const byUrgency = (a: Shipment, b: Shipment) =>
  (URGENCY[a.priority] ?? 9) - (URGENCY[b.priority] ?? 9) || a.time_window_end.localeCompare(b.time_window_end) || a.weight_kg - b.weight_kg

/** Why this order can't join the ticked ones, or null if it fits. No ticked vehicle means nothing to check against. */
export function cannotAdd(order: Shipment, ticked: Shipment[], cap: Capacity): string | null {
  if (!cap.vehicles) return null
  const name = `${order.customer_name} (${kgText(order.weight_kg)})`
  if (order.weight_kg > cap.maxKg) return `${name} is heavier than any ticked vehicle can carry (largest ${kgText(cap.maxKg)}). Tick a bigger vehicle.`
  if (order.volume_m3 > cap.maxM3) return `${order.customer_name} (${m3Text(order.volume_m3)}) is bulkier than any ticked vehicle holds (largest ${m3Text(cap.maxM3)}). Tick a bigger vehicle.`
  const load = loadOf(ticked)
  if (load.kg + order.weight_kg > cap.kg)
    return `${name} would take the load to ${kgText(load.kg + order.weight_kg)}, over the ${kgText(cap.kg)} the ticked vehicles carry. Tick another vehicle or untick an order.`
  if (load.m3 + order.volume_m3 > cap.m3)
    return `${order.customer_name} would take the load to ${m3Text(load.m3 + order.volume_m3)}, over the ${m3Text(cap.m3)} the ticked vehicles hold. Tick another vehicle or untick an order.`
  return null
}

/** The orders to keep within capacity (most urgent first) and the ones taken off, each with why. */
export function fitOrders(orders: Shipment[], cap: Capacity): { kept: Shipment[]; dropped: { order: Shipment; why: string }[] } {
  if (!cap.vehicles) return { kept: orders, dropped: [] }
  const kept: Shipment[] = [], dropped: { order: Shipment; why: string }[] = []
  for (const s of [...orders].sort(byUrgency)) {
    const why = cannotAdd(s, kept, cap)
    if (why) dropped.push({ order: s, why })
    else kept.push(s)
  }
  return { kept, dropped }
}

/** One line saying which orders were unticked and why, for the planner's notice. */
export function droppedNote(dropped: { order: Shipment }[], cap: Capacity): string | null {
  if (!dropped.length) return null
  const names = dropped.map(d => `${d.order.customer_name} (${kgText(d.order.weight_kg)})`)
  const list = names.length > 3 ? `${names.slice(0, 3).join(', ')} and ${names.length - 3} more` : names.join(', ')
  return `Unticked ${list}: the ticked vehicles carry ${kgText(cap.kg)} and ${m3Text(cap.m3)} in total. Least urgent orders were taken off first; tick another vehicle to add them back.`
}

/** Short reason an unticked order can't be added now (for the greyed-out row), or null if it fits. */
export function noRoomFor(order: Shipment, ticked: Shipment[], cap: Capacity): string | null {
  if (!cap.vehicles) return null
  if (order.weight_kg > cap.maxKg) return `Too heavy for the ticked vehicles (largest carries ${kgText(cap.maxKg)})`
  if (order.volume_m3 > cap.maxM3) return `Too bulky for the ticked vehicles (largest holds ${m3Text(cap.maxM3)})`
  const load = loadOf(ticked)
  const kgLeft = Math.max(0, cap.kg - load.kg), m3Left = Math.max(0, cap.m3 - load.m3)
  if (order.weight_kg > kgLeft) return `Won't fit: needs ${kgText(order.weight_kg)}, ${kgText(kgLeft)} left`
  if (order.volume_m3 > m3Left) return `Won't fit: needs ${m3Text(order.volume_m3)}, ${m3Text(m3Left)} left`
  return null
}
