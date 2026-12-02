// ─── ROUTE CHECKS ────────────────────────────────────────────────────────────
// A route's checks (capacity, driver hours, delivery windows, vehicle readiness, dangerous goods) as rows that
// expand into the SOP passage that governs each one. Opens by itself when something needs review.
import { useState } from 'react'
import type { PolicyCitation } from '../../lib/ragApi'
import { TONE, worst, type PlanCheck, type PolicyKey } from '../../lib/policyChecks'

export default function RouteChecks({ checks, policies }: { checks: PlanCheck[]; policies: Partial<Record<PolicyKey, PolicyCitation | null>> }) {
  const overall = worst(checks.map(c => c.verdict))
  const [open, setOpen] = useState(overall !== 'pass')
  const [openKey, setOpenKey] = useState<PolicyKey | null>(null)
  const passed = checks.filter(c => c.verdict === 'pass').length
  return (
    <div className="border-t border-slate-100">
      <button type="button" onClick={() => setOpen(o => !o)} className="w-full flex items-center gap-2 px-3 py-2 text-left hover:bg-slate-50">
        <span className={`w-2 h-2 rounded-full ${TONE[overall].dot}`} />
        <span className="text-xs font-medium text-slate-600 flex-1">Checks · {passed} of {checks.length} OK</span>
        <svg viewBox="0 0 24 24" className={`w-3.5 h-3.5 text-slate-400 transition-transform ${open ? 'rotate-180' : ''}`} fill="none" stroke="currentColor" strokeWidth="2"><path d="M6 9l6 6 6-6" /></svg>
      </button>
      {open && (
        <div className="px-2 pb-2 space-y-0.5">
          {checks.map(c => {
            const cite = policies[c.key]
            const expanded = openKey === c.key
            return (
              <div key={c.key} className={`rounded-lg ${expanded ? 'bg-slate-50' : ''}`}>
                <button type="button" onClick={() => setOpenKey(expanded ? null : c.key)} className="w-full flex items-center gap-2.5 px-2 py-1.5 text-left rounded-lg hover:bg-slate-50">
                  <span className={`w-4 h-4 rounded-full flex items-center justify-center flex-shrink-0 ${TONE[c.verdict].soft}`}><span className={`w-1.5 h-1.5 rounded-full ${TONE[c.verdict].dot}`} /></span>
                  <span className="text-xs text-slate-800 flex-1">{c.title}</span>
                  <span className={`text-[11px] font-medium ${TONE[c.verdict].text}`}>{TONE[c.verdict].label}</span>
                </button>
                {expanded && (
                  <div className="px-8 pb-2 text-[11px]">
                    <p className={TONE[c.verdict].text}>{c.detail}</p>
                    {cite ? <p className="text-slate-500 mt-1.5 leading-relaxed"><span className="font-mono text-violet-700">{cite.doc_id} {cite.section}</span> · {cite.excerpt}</p>
                      : <p className="text-slate-400 mt-1.5">{cite === null ? 'Policy text unavailable (knowledge base offline).' : 'Looking up the policy…'}</p>}
                  </div>
                )}
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}
