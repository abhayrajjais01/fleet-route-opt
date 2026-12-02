// ─── DANGEROUS GOODS (mirrors backend/app/services/optimizer/hazmat.py, SOP-HZ-001) ───────────────────────
// §5 segregation: Class 1 with anything; 5.1 with 3 or 4.1; 8 with 6.1. §2: any hazmat needs an endorsed driver.
import type { Driver, Shipment } from './types'

const NAMED_DIVISIONS = new Set(['4.1', '5.1', '6.1'])
const INCOMPATIBLE: [string[], string[]][] = [[['5.1'], ['3', '4.1']], [['8'], ['6.1']]]

export function normalise(c?: string | null): string | null {
  const v = (c ?? '').trim()
  if (!v) return null
  return NAMED_DIVISIONS.has(v) ? v : v.split('.')[0]
}

export function segregationConflict(classes: (string | null | undefined)[]): string | null {
  const present = new Set(classes.map(normalise).filter((c): c is string => !!c))
  if (present.has('1') && present.size > 1) return `Class 1 explosives cannot share a vehicle with other hazard classes (SOP-HZ-001 §5)`
  for (const [a, b] of INCOMPATIBLE) {
    const x = a.filter(c => present.has(c)), y = b.filter(c => present.has(c))
    if (x.length && y.length) return `Class ${x.join('/')} cannot share a vehicle with Class ${y.join('/')} (SOP-HZ-001 §5)`
  }
  return null
}

export const hazardClasses = (stops: Shipment[]) => [...new Set(stops.map(s => normalise(s.hazard_class)).filter((c): c is string => !!c))]

/** Why this driver may not carry these stops, or null (SOP-HZ-001 §2). */
export function endorsementProblem(d: Driver, stops: Shipment[]): string | null {
  return hazardClasses(stops).length && !d.hazmat_endorsed ? 'no hazmat endorsement' : null
}

/** What each UN dangerous-goods class is, in words a dispatcher and driver use. */
const CLASS_NAMES: Record<string, string> = {
  '1': 'Explosive', '2': 'Gas', '2.1': 'Flammable gas', '2.2': 'Non-flammable gas', '2.3': 'Toxic gas',
  '3': 'Flammable liquid', '4': 'Flammable solid', '4.1': 'Flammable solid', '4.2': 'Spontaneously combustible', '4.3': 'Dangerous when wet',
  '5': 'Oxidiser', '5.1': 'Oxidiser', '5.2': 'Organic peroxide', '6': 'Toxic', '6.1': 'Toxic', '6.2': 'Infectious',
  '7': 'Radioactive', '8': 'Corrosive', '9': 'Miscellaneous dangerous goods',
}

/** "Class 3 · Flammable liquid", or null for ordinary cargo. */
export function hazardLabel(c?: string | null): string | null {
  const v = (c ?? '').trim()
  if (!v) return null
  const name = CLASS_NAMES[v] ?? CLASS_NAMES[v.split('.')[0]]
  return `Class ${v}${name ? ` · ${name}` : ''}`
}
