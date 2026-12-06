import { useEffect, useRef, useState, type ReactNode } from 'react'
import { ArrowRight, BarChart3, Check, Maximize2, Navigation, Route, ShieldCheck, X } from 'lucide-react'

const focus = 'focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-blue-700'

const stages = [
  {
    title: 'Plan', icon: Route,
    summary: 'Build routes around your fleet, delivery windows and driver shifts.',
    heading: 'A feasible plan starts with the whole picture.',
    description: 'Combine orders into practical routes while checking capacity and timing. Review the proposed stop sequence before assigning drivers.',
    checks: ['Weight and volume capacity', 'Delivery windows and waiting time', 'Driver shift limits'],
    input: 'Orders, vehicles and delivery windows',
    output: 'Ordered routes with estimated arrival times',
    decision: 'Review the route and assign an available driver.',
  },
  {
    title: 'Check', icon: ShieldCheck,
    summary: 'Validate the load, driver and policy requirements before dispatch.',
    heading: 'Make safety part of the dispatch decision.',
    description: 'Surface incompatible cargo, driver endorsement requirements and placard reminders. Inspect the cited SOP before approving a departure.',
    checks: ['Hazmat segregation', 'Driver endorsements', 'Cited operating procedures'],
    input: 'Proposed routes, cargo and driver assignments',
    output: 'Dispatch checks with actionable blockers',
    decision: 'Resolve blockers before approving the route.',
  },
  {
    title: 'Run', icon: Navigation,
    summary: 'Monitor deliveries and respond to disruptions with a reviewed plan.',
    heading: 'Keep control when the day changes.',
    description: 'Follow vehicle progress and review a replacement plan when a truck breaks down. The agent proposes the reassignment; the operator decides.',
    checks: ['Live GPS when enabled', 'Solver-backed breakdown proposals', 'Delivery code verification'],
    input: 'Route progress and a reported disruption',
    output: 'A proposed reassignment with its calculated impact',
    decision: 'Accept or reject the proposed change.',
  },
  {
    title: 'Report', icon: BarChart3,
    summary: 'Measure efficiency against a defined baseline and trace decisions.',
    heading: 'Make the outcome as clear as the plan.',
    description: 'Compare the plan with separate trips to each customer, then review recorded delivery performance. Keep the context through audit records and exports.',
    checks: ['Distance and time comparisons', 'Operational reports', 'Audit trail and exports'],
    input: 'Planned routes and recorded trip activity',
    output: 'Efficiency comparisons and delivery reports',
    decision: 'Review the results and export the evidence.',
  },
]

export function WorkflowExplorer() {
  const [active, setActive] = useState(0)
  const stage = stages[active]
  const Icon = stage.icon

  return <div className="mt-9">
    <p className="text-sm text-slate-600">Select a stage to explore the decisions behind it.</p>
    <ol className="mt-5 grid grid-cols-2 gap-3 lg:grid-cols-4">
      {stages.map(({ title, summary, icon: StageIcon }, index) => <li key={title}>
        <button type="button" aria-pressed={active === index} aria-controls="workflow-detail" onClick={() => setActive(index)}
          className={`pitch-stage h-full w-full rounded-2xl border p-4 text-left sm:p-5 ${focus} ${active === index ? 'border-blue-700 bg-blue-800 text-white shadow-lg shadow-blue-900/10' : 'border-slate-200 bg-white text-slate-900 hover:border-blue-500'}`}>
          <span className="flex items-center justify-between"><StageIcon size={25} aria-hidden="true" /><ArrowRight size={18} aria-hidden="true" className={active === index ? 'opacity-100' : 'opacity-40'} /></span>
          <span className="mt-5 block text-xl font-semibold">{title}</span>
          <span className={`mt-2 block text-sm leading-relaxed ${active === index ? 'text-blue-50' : 'text-slate-600'}`}>{summary}</span>
        </button>
      </li>)}
    </ol>
    <div id="workflow-detail" className="mt-5 grid gap-8 rounded-2xl border border-slate-200 bg-white p-6 sm:p-8 lg:min-h-80 lg:grid-cols-[1.1fr_1fr]">
      <div aria-live="polite" aria-atomic="true">
        <p className="flex items-center gap-2 text-sm font-semibold text-blue-800"><Icon size={18} aria-hidden="true" /> {stage.title} with FleetOps</p>
        <h3 className="mt-4 text-2xl font-semibold tracking-tight text-slate-900">{stage.heading}</h3>
        <p className="mt-4 max-w-xl text-base leading-relaxed text-slate-600">{stage.description}</p>
        <ul className="mt-5 flex flex-wrap gap-x-5 gap-y-3 text-sm font-medium text-slate-700">
          {stage.checks.map(check => <li key={check} className="flex items-center gap-2"><Check size={16} className="shrink-0 text-blue-700" aria-hidden="true" />{check}</li>)}
        </ul>
      </div>
      <dl className="rounded-xl border border-blue-100 bg-blue-50/70 p-5 sm:p-6">
        <dt className="text-xs font-semibold uppercase tracking-widest text-blue-800">Starting point</dt>
        <dd className="mt-2 text-base font-medium text-slate-800">{stage.input}</dd>
        <dt className="mt-5 border-t border-blue-200 pt-5 text-xs font-semibold uppercase tracking-widest text-blue-800">FleetOps delivers</dt>
        <dd className="mt-2 text-base font-medium text-slate-800">{stage.output}</dd>
        <dt className="mt-5 text-xs font-semibold uppercase tracking-widest text-blue-800">Your decision</dt>
        <dd className="mt-2 text-sm leading-relaxed text-slate-600">{stage.decision}</dd>
      </dl>
    </div>
  </div>
}

export function DemoComparison() {
  const [optimised, setOptimised] = useState(true)
  const distance = optimised ? '71.188' : '152.240'
  return <div className="mt-8 grid gap-8 rounded-2xl border border-slate-700 bg-slate-800/60 p-6 sm:p-8 lg:grid-cols-2">
    <div>
      <h3 className="text-xl font-semibold text-white">The same deliveries. A different route plan.</h3>
      <p className="mt-3 text-sm leading-relaxed text-slate-300">Explore the Mumbai demo scenario. Select a plan to compare its total distance.</p>
      <div className="mt-5 flex flex-wrap gap-2" role="group" aria-label="Compare route plans">
        {[{ label: 'Separate trips', value: false }, { label: 'FleetOps plan', value: true }].map(option => <button key={option.label} type="button"
          aria-pressed={optimised === option.value} onClick={() => setOptimised(option.value)}
          className={`min-h-11 rounded-lg border px-4 py-2 text-sm font-semibold transition-colors focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-blue-300 ${optimised === option.value ? 'border-blue-300 bg-blue-300 text-slate-950' : 'border-slate-600 text-slate-200 hover:border-blue-300 hover:text-white'}`}>{option.label}</button>)}
      </div>
      <p className="mt-5 min-h-14 text-sm leading-relaxed text-slate-300" aria-live="polite" aria-atomic="true">
        <strong className="text-lg font-semibold text-white tabular-nums">{distance} km.</strong>{' '}
        {optimised ? 'Combined routes serve every stop while respecting the scenario’s constraints.' : 'A separate depot-to-customer round trip for each served customer defines the comparison baseline.'}
      </p>
    </div>
    <div className="flex flex-col justify-center gap-6" role="img" aria-label="Separate trips: 152.240 kilometres. FleetOps plan: 71.188 kilometres. 53.2 percent fewer kilometres in this demo scenario.">
      <div className={`pitch-distance ${optimised ? 'opacity-80' : 'opacity-100'}`}>
        <div className="mb-2 flex items-center justify-between gap-3 text-sm text-slate-200"><span>Separate trips</span><span className="tabular-nums">152.240 km</span></div>
        <div className="h-8 rounded-md bg-slate-500" />
      </div>
      <div className={`pitch-distance ${optimised ? 'opacity-100' : 'opacity-80'}`}>
        <div className="mb-2 flex items-center justify-between gap-3 text-sm text-blue-100"><span>FleetOps plan</span><span className="tabular-nums">71.188 km</span></div>
        <div className="h-8 rounded-md bg-blue-300" style={{ width: `${71.188 / 152.240 * 100}%` }} />
      </div>
      <p className="text-xs leading-relaxed text-slate-300">Demo scenario · estimated road distances · no customer savings claim</p>
    </div>
  </div>
}

export function ScreenshotViewer({ src, alt, label, children }: { src: string; alt: string; label: string; children: ReactNode }) {
  const [open, setOpen] = useState(false)
  const dialogRef = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    if (!open) return
    const dialog = dialogRef.current
    const previousOverflow = document.body.style.overflow
    dialog?.showModal()
    document.body.style.overflow = 'hidden'
    return () => {
      document.body.style.overflow = previousOverflow
      if (dialog?.open) dialog.close()
    }
  }, [open])

  return <>
    <button type="button" onClick={() => setOpen(true)} aria-label={`Enlarge ${label} screenshot`} className={`pitch-image-button group relative block w-full cursor-zoom-in ${focus}`}>
      {children}
      <span className="pointer-events-none absolute bottom-3 right-3 flex items-center gap-2 rounded-lg border border-slate-200 bg-white/95 px-3 py-2 text-xs font-semibold text-slate-800 shadow-sm transition-colors group-hover:bg-blue-50"><Maximize2 size={14} aria-hidden="true" /><span className="hidden sm:inline">Inspect screen</span></span>
    </button>
    <dialog ref={dialogRef} className="pitch-lightbox" aria-label={`${label} screenshot`} onClose={() => setOpen(false)} onClick={event => { if (event.target === event.currentTarget) dialogRef.current?.close() }}>
      {open && <div className="overflow-hidden rounded-2xl border border-slate-600 bg-slate-900 text-white shadow-2xl">
        <div className="flex items-center justify-between gap-4 border-b border-slate-700 px-5 py-3">
          <div><p className="font-semibold">{label}</p><p className="mt-0.5 text-xs text-slate-300">Actual product capture · sample deliveries</p></div>
          <button type="button" autoFocus aria-label="Close screenshot" onClick={() => dialogRef.current?.close()} className="flex size-11 shrink-0 items-center justify-center rounded-lg text-white hover:bg-slate-700 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-300"><X size={22} aria-hidden="true" /></button>
        </div>
        <img src={src} alt={alt} className="mx-auto block max-h-[78dvh] w-auto max-w-full object-contain" />
      </div>}
    </dialog>
  </>
}
