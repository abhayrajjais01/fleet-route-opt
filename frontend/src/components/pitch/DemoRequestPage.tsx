// ─── EXPLORE-DEMO FORM (/demo) ──────────────────────────────────────────────────────────────────
// Every "Explore demo" button on the public site leads here. The visitor leaves their name, email, phone and
// (optionally) company, ticks any areas they're interested in (optional, several allowed), and the demo opens at /app.
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { ArrowRight, BarChart3, Check, Navigation, Route, ShieldCheck, Smartphone, Wrench, type LucideIcon } from 'lucide-react'
import { activate, DEMO_MODE_ENABLED, startDemo } from '../../lib/session'
import {
  DemoRequestError, demoStartFor, EXPLORE_OPTIONS, rememberDemoStart, submitDemoRequest, validate,
  type DemoRequestField, type DemoRequestInput, type ExploreArea,
} from '../../lib/demoRequest'
import { PitchHeader } from './PitchChrome'
import './pitch.css'

const ICONS: Record<ExploreArea, LucideIcon> = {
  ROUTES: Route, TRACKING: Navigation, COMPLIANCE: ShieldCheck, AI_AGENT: Wrench,
  DRIVER_APP: Smartphone, REPORTS: BarChart3,
}
const focus = 'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-600'
const input = 'mt-1.5 block w-full rounded-lg border bg-white px-3.5 py-2.5 text-base text-slate-900 placeholder:text-slate-400 focus:border-blue-600 focus:outline-none focus:ring-2 focus:ring-blue-600/20'

// A link can pre-tick areas: /demo?area=routes or /demo?area=routes,reports
function initialAreas(): ExploreArea[] {
  const asked = (new URLSearchParams(window.location.search).get('area') ?? '').toUpperCase().split(',')
  return EXPLORE_OPTIONS.filter(o => asked.includes(o.area)).map(o => o.area)
}

function Field({ id, label, optional, error, hint, children }: { id: string; label: string; optional?: boolean; error?: string; hint?: string; children: ReactNode }) {
  return <div>
    <label htmlFor={id} className="text-sm font-medium text-slate-800">{label}{optional && <span className="font-normal text-slate-500"> (optional)</span>}</label>
    {children}
    {error ? <p id={`${id}-error`} className="mt-1.5 text-sm text-red-700">{error}</p>
      : hint ? <p id={`${id}-hint`} className="mt-1.5 text-xs text-slate-500">{hint}</p> : null}
  </div>
}

export default function DemoRequestPage() {
  const [form, setForm] = useState<DemoRequestInput>({ full_name: '', email: '', phone: '', company: '', explore_areas: initialAreas(), consent: false, website: '' })
  const [errors, setErrors] = useState<Partial<Record<DemoRequestField, string>>>({})
  const [summary, setSummary] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [sent, setSent] = useState(false)   // only when demo mode is off: the request is saved, nothing to open
  const summaryRef = useRef<HTMLDivElement>(null)
  const nameRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    const original = document.title
    document.title = 'Explore the demo · FleetOps'
    nameRef.current?.focus()
    return () => { document.title = original }
  }, [])

  const set = <K extends keyof DemoRequestInput>(key: K, value: DemoRequestInput[K]) => {
    setForm(f => ({ ...f, [key]: value }))
    if (errors[key as DemoRequestField]) setErrors(e => ({ ...e, [key]: undefined }))
  }

  function showErrors(fields: Partial<Record<DemoRequestField, string>>, message: string) {
    setErrors(fields)
    setSummary(message)
    requestAnimationFrame(() => {
      const first = (['full_name', 'email', 'phone', 'company', 'consent'] as DemoRequestField[]).find(f => fields[f])
      if (first) document.getElementById(`demo-${first}`)?.focus()
      else summaryRef.current?.focus()
    })
  }

  async function submit(e: FormEvent) {
    e.preventDefault()
    const found = validate(form)
    if (Object.keys(found).length) { showErrors(found, 'Please check the highlighted fields.'); return }
    setBusy(true); setSummary(null)
    try {
      await submitDemoRequest(form)
    } catch (err) {
      setBusy(false)
      if (err instanceof DemoRequestError) showErrors(err.fields, err.message)
      else showErrors({}, 'Something went wrong. Please try again.')
      return
    }
    if (!DEMO_MODE_ENABLED) { setBusy(false); setSent(true); return }
    const start = demoStartFor(form.explore_areas)
    activate(startDemo(start.role))
    rememberDemoStart(start.section)
    window.location.assign('/app')
  }

  const describedBy = (f: DemoRequestField, hint = false) => errors[f] ? `demo-${f}-error` : hint ? `demo-${f}-hint` : undefined
  const border = (f: DemoRequestField) => errors[f] ? 'border-red-500' : 'border-slate-300'
  const start = demoStartFor(form.explore_areas)
  const toggleArea = (area: ExploreArea) =>
    set('explore_areas', form.explore_areas.includes(area) ? form.explore_areas.filter(a => a !== area) : [...form.explore_areas, area])

  return <div className="pitch-page min-h-screen bg-slate-50 text-slate-900">
    <PitchHeader />
    <main id="pitch-main" className="pitch-container grid gap-10 py-10 sm:py-14 lg:grid-cols-[minmax(0,0.85fr)_minmax(0,1.15fr)] lg:gap-14">
      <section aria-labelledby="demo-title" className="lg:pt-6">
        <p className="text-sm font-semibold tracking-[0.12em] text-blue-700 uppercase">Interactive demo</p>
        <h1 id="demo-title" className="pitch-heading mt-3">Explore FleetOps with sample deliveries.</h1>
        <p className="mt-4 max-w-md text-lg leading-relaxed text-slate-600">Tell us who you are and what you’re interested in. The demo opens right away, with no install and no account.</p>
        <ul className="mt-8 space-y-4 text-base text-slate-700">
          {['A working day of sample orders, trucks and drivers', 'Every feature, from planning to proof of delivery', 'Switch between admin, manager, dispatcher and driver views'].map(text =>
            <li key={text} className="flex gap-3"><span className="mt-0.5 flex size-6 shrink-0 items-center justify-center rounded-full bg-blue-100 text-blue-700"><Check size={15} aria-hidden="true" /></span>{text}</li>)}
        </ul>
        <p className="mt-8 max-w-md text-sm leading-relaxed text-slate-500">We use these details only to follow up about your demo, and delete them after 12 months. Demo data is shared sample data; please don’t enter real customer information inside the demo.</p>
      </section>

      <section aria-label="Demo request form" className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm sm:p-8">
        {sent ? <div role="status" className="py-6 text-center">
          <span className="mx-auto flex size-12 items-center justify-center rounded-full bg-emerald-100 text-emerald-700"><Check size={24} aria-hidden="true" /></span>
          <h2 className="mt-4 text-xl font-semibold">Thanks, {form.full_name.trim().split(/\s+/)[0]}.</h2>
          <p className="mt-2 text-slate-600">We’ve received your request and will be in touch at {form.email.trim()}.</p>
          <a href="/" className={`mt-6 inline-flex rounded-lg px-4 py-2.5 font-semibold text-blue-700 hover:bg-blue-50 ${focus}`}>Back to FleetOps</a>
        </div> : <form noValidate onSubmit={submit} className="space-y-5" aria-describedby={summary ? 'demo-summary' : undefined}>
          {summary && <div id="demo-summary" ref={summaryRef} tabIndex={-1} role="alert" className="rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">{summary}</div>}

          <div className="grid gap-5 sm:grid-cols-2">
            <Field id="demo-full_name" label="Full name" error={errors.full_name}>
              <input ref={nameRef} id="demo-full_name" name="name" autoComplete="name" required maxLength={100} value={form.full_name}
                onChange={e => set('full_name', e.target.value)} aria-invalid={!!errors.full_name} aria-describedby={describedBy('full_name')} className={`${input} ${border('full_name')}`} />
            </Field>
            <Field id="demo-email" label="Work email" error={errors.email}>
              <input id="demo-email" name="email" type="email" autoComplete="email" inputMode="email" required maxLength={255} value={form.email}
                onChange={e => set('email', e.target.value)} aria-invalid={!!errors.email} aria-describedby={describedBy('email')} className={`${input} ${border('email')}`} placeholder="name@company.com" />
            </Field>
            <Field id="demo-phone" label="Phone number" error={errors.phone} hint="Include your country code.">
              <input id="demo-phone" name="tel" type="tel" autoComplete="tel" inputMode="tel" required maxLength={20} value={form.phone}
                onChange={e => set('phone', e.target.value)} aria-invalid={!!errors.phone} aria-describedby={describedBy('phone', true)} className={`${input} ${border('phone')}`} placeholder="+91 98765 43210" />
            </Field>
            <Field id="demo-company" label="Company" optional error={errors.company}>
              <input id="demo-company" name="organization" autoComplete="organization" maxLength={120} value={form.company}
                onChange={e => set('company', e.target.value)} aria-invalid={!!errors.company} aria-describedby={describedBy('company')} className={`${input} ${border('company')}`} />
            </Field>
          </div>

          <fieldset>
            <legend className="text-sm font-medium text-slate-800">What are you interested in?<span className="font-normal text-slate-500"> (optional, pick any)</span></legend>
            <div className="mt-2 grid gap-2.5 sm:grid-cols-2">
              {EXPLORE_OPTIONS.map(o => {
                const Icon = ICONS[o.area]
                const on = form.explore_areas.includes(o.area)
                return <label key={o.area} className={`relative flex cursor-pointer gap-3 rounded-xl border p-3.5 transition-colors has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-blue-600 ${on ? 'border-blue-600 bg-blue-50/60 ring-1 ring-blue-600' : 'border-slate-200 hover:border-slate-300'}`}>
                  <input type="checkbox" name="explore_areas" value={o.area} checked={on} onChange={() => toggleArea(o.area)} className="sr-only" />
                  <span className={`flex size-9 shrink-0 items-center justify-center rounded-lg ${on ? 'bg-blue-600 text-white' : 'bg-slate-100 text-slate-600'}`}><Icon size={18} aria-hidden="true" /></span>
                  <span className="min-w-0">
                    <span className="block text-sm font-semibold text-slate-900">{o.title}</span>
                    <span className="mt-0.5 block text-xs leading-relaxed text-slate-500">{o.description}</span>
                  </span>
                  {on && <Check size={16} className="absolute right-3 top-3 text-blue-700" aria-hidden="true" />}
                </label>
              })}
            </div>
            <p aria-live="polite" className="mt-2 text-xs text-slate-500">Opens as the <strong className="font-semibold text-slate-700">{start.profile}</strong> profile. You can switch profiles inside the demo.</p>
          </fieldset>

          {/* Honeypot: off-screen and skipped by keyboard and screen readers, so only bots fill it. */}
          <div aria-hidden="true" className="absolute -left-[10000px] h-px w-px overflow-hidden">
            <label htmlFor="demo-website">Website</label>
            <input id="demo-website" name="website" tabIndex={-1} autoComplete="off" value={form.website} onChange={e => set('website', e.target.value)} />
          </div>

          <div>
            <label className="flex cursor-pointer items-start gap-3 text-sm text-slate-700">
              <input id="demo-consent" type="checkbox" checked={form.consent} onChange={e => set('consent', e.target.checked)}
                aria-invalid={!!errors.consent} aria-describedby={describedBy('consent')} className="mt-0.5 size-4.5 shrink-0 rounded border-slate-300 accent-blue-600" />
              <span>I agree that the FleetOps team may contact me about this demo. See our <a href="/privacy" target="_blank" rel="noopener" className={`rounded font-medium text-blue-700 underline underline-offset-2 hover:text-blue-800 ${focus}`}>privacy notice<span className="sr-only"> (opens in a new tab)</span></a>.</span>
            </label>
            {errors.consent && <p id="demo-consent-error" className="mt-1.5 pl-7.5 text-sm text-red-700">{errors.consent}</p>}
          </div>

          <button type="submit" disabled={busy}
            className={`inline-flex min-h-12 w-full items-center justify-center gap-2 rounded-xl bg-blue-600 px-6 py-3 text-base font-semibold text-white transition-colors hover:bg-blue-700 disabled:cursor-wait disabled:opacity-70 ${focus}`}>
            {busy ? <><span aria-hidden="true" className="size-4 animate-spin rounded-full border-2 border-white/40 border-t-white" />Opening the demo…</>
              : <>{DEMO_MODE_ENABLED ? 'Open the demo' : 'Send request'} <ArrowRight size={18} aria-hidden="true" /></>}
          </button>
          <p className="text-center text-sm text-slate-500">Already have an account? <a href="/login" className={`rounded font-semibold text-blue-700 hover:underline ${focus}`}>Sign in</a></p>
        </form>}
      </section>
    </main>
  </div>
}
