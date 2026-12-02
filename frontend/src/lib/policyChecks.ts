// ─── PLAN CHECKS WITH SOP CITATIONS ──────────────────────────────────────────
// The checks a dispatcher reviews before approving a route, each tied to the company SOP that governs it. The
// passage comes from the RAG knowledge base (backend /rag/search), so "why is this blocked?" always has a source.
import { useEffect, useState } from 'react'
import { ragApi, type PolicyCitation } from './ragApi'

export type Verdict = 'pass' | 'warn' | 'fail'

export const POLICY_QUERIES = {
  capacity: 'vehicle payload and volume capacity limits overloading',
  hours: 'driver maximum daily driving hours and rest breaks',
  window: 'delivery time window SLA breach priority',
  readiness: 'pre-trip inspection vehicle defects maintenance status',
  hazmat: 'dangerous goods hazmat driver endorsement placards segregation',
} as const
export type PolicyKey = keyof typeof POLICY_QUERIES

export interface PlanCheck { key: PolicyKey; title: string; verdict: Verdict; detail: string }

export const TONE: Record<Verdict, { text: string; dot: string; soft: string; label: string }> = {
  pass: { text: 'text-emerald-700', dot: 'bg-emerald-500', soft: 'bg-emerald-50', label: 'OK' },
  warn: { text: 'text-amber-700', dot: 'bg-amber-500', soft: 'bg-amber-50', label: 'Review' },
  fail: { text: 'text-red-700', dot: 'bg-red-500', soft: 'bg-red-50', label: 'Blocked' },
}

export const worst = (vs: Verdict[]): Verdict => (vs.includes('fail') ? 'fail' : vs.includes('warn') ? 'warn' : 'pass')

/** The governing SOP passage for each check: undefined while loading, null when the knowledge base is offline. */
export function usePolicyCitations(): Partial<Record<PolicyKey, PolicyCitation | null>> {
  const [policies, setPolicies] = useState<Partial<Record<PolicyKey, PolicyCitation | null>>>({})
  useEffect(() => {
    let cancelled = false
    ;(Object.keys(POLICY_QUERIES) as PolicyKey[]).forEach(k => {
      ragApi.search(POLICY_QUERIES[k], [], 1)
        .then(r => { if (!cancelled) setPolicies(p => ({ ...p, [k]: r.results[0] ?? null })) })
        .catch(() => { if (!cancelled) setPolicies(p => ({ ...p, [k]: null })) })
    })
    return () => { cancelled = true }
  }, [])
  return policies
}
