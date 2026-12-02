// ─── HAZMAT TAG ──────────────────────────────────────────────────────────────
// Marks an order that carries dangerous goods, so planners and drivers see at a glance which load needs the most care:
// the UN class and what it is, a warning icon, and (on hover) what that means under SOP-HZ-001.
import { hazardLabel } from '../../lib/hazmat'

export default function HazmatTag({ hazardClass, compact = false }: { hazardClass?: string | null; compact?: boolean }) {
  const label = hazardLabel(hazardClass)
  if (!label) return null
  return (
    <span title={`Dangerous goods (${label}). Handle with care: hazmat-endorsed driver, placards on the vehicle, and segregation from incompatible classes (SOP-HZ-001).`}
      className={`inline-flex items-start gap-1 rounded-md bg-orange-50 px-1.5 py-0.5 text-[10px] font-semibold leading-snug text-orange-800 ring-1 ring-orange-300 ${compact ? 'whitespace-nowrap' : ''}`}>
      <svg viewBox="0 0 24 24" className="w-3 h-3 text-orange-600" fill="none" stroke="currentColor" strokeWidth="2.2" aria-hidden="true">
        <path d="M12 3 2 20h20L12 3z" /><path d="M12 10v4M12 17h.01" />
      </svg>
      {compact ? `Hazmat C${(hazardClass ?? '').trim()}` : `Hazmat · ${label} · handle with care`}
    </span>
  )
}
