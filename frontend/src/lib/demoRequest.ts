// ─── EXPLORE-DEMO REQUESTS ──────────────────────────────────────────────────────────────────────
// The public site's "Explore demo" form (/demo) saves the visitor's details, then opens the demo workspace (/app).
// Visitors may tick any number of areas they're interested in (or none); demoStartFor() decides where the demo opens.
import { API_V1 } from './api'
import type { AdminSection, UserRole } from './types'

export type ExploreArea = 'ROUTES' | 'TRACKING' | 'COMPLIANCE' | 'AI_AGENT' | 'DRIVER_APP' | 'REPORTS'

export interface ExploreOption { area: ExploreArea; title: string; description: string; role: UserRole; section: AdminSection; profile: string }

export const EXPLORE_OPTIONS: ExploreOption[] = [
  { area: 'ROUTES', title: 'Route planning', description: 'Turn orders into routes that fit capacity, time windows and shifts.', role: 'DISPATCHER', section: 'routes', profile: 'Dispatcher' },
  { area: 'TRACKING', title: 'Live tracking', description: 'Follow trucks on the map with ETAs and delivery status.', role: 'DISPATCHER', section: 'tracking', profile: 'Dispatcher' },
  { area: 'COMPLIANCE', title: 'Safety & compliance', description: 'Hazmat rules and policy answers with the exact SOP clause.', role: 'DISPATCHER', section: 'compliance', profile: 'Dispatcher' },
  { area: 'AI_AGENT', title: 'AI dispatch agent', description: 'Breakdowns and delays become re-route proposals you approve.', role: 'DISPATCHER', section: 'dashboard', profile: 'Dispatcher' },
  { area: 'DRIVER_APP', title: 'Driver app', description: 'The driver’s phone: next stop, navigation and proof of delivery.', role: 'DRIVER', section: 'tracking', profile: 'Driver' },
  { area: 'REPORTS', title: 'Reports & KPIs', description: 'Kilometres and time saved, costs, emissions and exports.', role: 'FLEET_MANAGER', section: 'reports', profile: 'Fleet manager' },
]

/**
 * Where the demo opens. Areas that all belong to one profile open as that profile, at the first one picked.
 * No areas, or areas from different profiles, open as the administrator, who can see everything and switch profiles.
 */
export function demoStartFor(areas: ExploreArea[]): { role: UserRole; section: AdminSection; profile: string } {
  const picked = EXPLORE_OPTIONS.filter(o => areas.includes(o.area)).sort((a, b) => areas.indexOf(a.area) - areas.indexOf(b.area))
  if (picked.length && picked.every(o => o.role === picked[0].role)) return picked[0]
  return { role: 'ADMIN', section: 'dashboard', profile: 'Admin' }
}

export interface DemoRequestInput {
  full_name: string
  email: string
  phone: string
  company: string
  explore_areas: ExploreArea[]
  consent: boolean
  website: string   // honeypot: hidden from people, so only bots fill it
}

export type DemoRequestField = 'full_name' | 'email' | 'phone' | 'company' | 'explore_areas' | 'consent'

export class DemoRequestError extends Error {
  constructor(message: string, readonly fields: Partial<Record<DemoRequestField, string>> = {}) { super(message) }
}

const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/
const PHONE = /^\+?[0-9 ()-]{7,20}$/

/** The same rules the server applies, checked first so mistakes are shown without a round trip. */
export function validate(input: DemoRequestInput): Partial<Record<DemoRequestField, string>> {
  const errors: Partial<Record<DemoRequestField, string>> = {}
  const name = input.full_name.trim()
  if (name.length < 2) errors.full_name = 'Enter your name.'
  else if (name.length > 100) errors.full_name = 'Use 100 characters or fewer.'
  if (!EMAIL.test(input.email.trim())) errors.email = 'Enter a valid email address, like name@company.com.'
  const phone = input.phone.trim()
  if (!PHONE.test(phone) || phone.replace(/\D/g, '').length < 7) errors.phone = 'Enter a phone number with 7 to 15 digits, like +91 90287 06683.'
  if (input.company.trim().length > 120) errors.company = 'Use 120 characters or fewer.'
  if (!input.consent) errors.consent = 'Please agree to be contacted about the demo.'
  return errors
}

/** Saves the request. Throws DemoRequestError with a message (and per-field messages) fit to show on the form. */
export async function submitDemoRequest(input: DemoRequestInput): Promise<void> {
  let res: Response
  try {
    res = await fetch(`${API_V1}/demo-requests`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ...input, full_name: input.full_name.trim(), email: input.email.trim(), phone: input.phone.trim(), company: input.company.trim() || null }),
    })
  } catch {
    throw new DemoRequestError("Can't reach the server. Check your connection and try again.")
  }
  if (res.ok) return
  const body = await res.json().catch(() => null)
  if (res.status === 429) throw new DemoRequestError('Too many requests from this connection. Please wait a minute and try again.')
  if (res.status === 422 && Array.isArray(body?.detail)) {
    const fields: Partial<Record<DemoRequestField, string>> = {}
    for (const d of body.detail as { loc?: unknown[]; msg?: string }[]) {
      const field = d.loc?.[d.loc.length - 1] as DemoRequestField | undefined
      if (field && !fields[field]) fields[field] = (d.msg ?? 'Check this field.').replace(/^Value error, /, '')
    }
    throw new DemoRequestError('Please check the highlighted fields.', fields)
  }
  throw new DemoRequestError(`Something went wrong (${res.status}). Please try again.`)
}

// The section to open first, handed from /demo to the workspace at /app through this tab's sessionStorage.
const START_KEY = 'fleetops.demo.start'

export function rememberDemoStart(section: AdminSection) {
  try { sessionStorage.setItem(START_KEY, section) } catch { /* storage blocked: the workspace opens at the profile's home */ }
}

export function peekDemoStart(): AdminSection | null {
  try { return sessionStorage.getItem(START_KEY) as AdminSection | null } catch { return null }
}

export function clearDemoStart() {
  try { sessionStorage.removeItem(START_KEY) } catch { /* nothing to clear */ }
}
