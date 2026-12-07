import { useEffect, type ReactNode } from 'react'
import { ArrowRight, BarChart3, BookOpenCheck, Clock3, MapPinned, Route, ShieldCheck, Smartphone, Waypoints, Wrench, type LucideIcon } from 'lucide-react'
import routePlanner from '../../assets/pitch/route-planner.webp'
import compliance from '../../assets/pitch/compliance.webp'
import policySearch from '../../assets/pitch/policy-search.webp'
import liveTracking from '../../assets/pitch/live-tracking.webp'
import driverApp from '../../assets/pitch/driver-app.webp'
import reports from '../../assets/pitch/reports.webp'
import optimizationAgent from '../../assets/pitch/optimization-agent.webp'
import { DemoComparison, ScreenshotViewer, WorkflowExplorer } from './PitchInteractions'
import { PitchFooter, PitchHeader } from './PitchChrome'
import RouteNetwork from './RouteNetwork'
import './pitch.css'

const focus = 'focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-blue-700'

function Eyebrow({ children, light = false }: { children: ReactNode; light?: boolean }) {
  return <p className={`text-sm font-semibold tracking-[0.12em] uppercase ${light ? 'text-blue-300' : 'text-blue-700'}`}>{children}</p>
}

function ProductImage({ src, alt, label, hero = false, portrait = false }: { src: string; alt: string; label: string; hero?: boolean; portrait?: boolean }) {
  return <figure className={`min-w-0 overflow-hidden rounded-2xl border border-slate-200 bg-white ${hero ? 'pitch-product-shadow' : ''}`}>
    <figcaption className="flex min-h-11 items-center justify-between gap-3 border-b border-slate-200 bg-slate-50 px-4 py-2 text-sm">
      <span className="font-medium text-slate-700">{label}</span>
      <span className="shrink-0 text-xs text-slate-500">Demo data</span>
    </figcaption>
    <ScreenshotViewer src={src} alt={alt} label={label}>
    <div className={portrait ? 'flex justify-center bg-slate-100 px-5 pt-5' : 'bg-slate-100'}>
      <img src={src} alt={alt} width={portrait ? 375 : 1440} height={portrait ? 812 : 900}
        loading="lazy" decoding="async"
        className={portrait ? 'block h-auto w-full max-w-[280px] rounded-t-2xl border border-b-0 border-slate-200' : 'block h-auto w-full'} />
    </div>
    </ScreenshotViewer>
  </figure>
}

function Feature({ icon: Icon, title, children, image, alt, screen, portrait = false, detail }: { icon: LucideIcon; title: string; children: ReactNode; image: string; alt: string; screen: string; portrait?: boolean; detail?: ReactNode }) {
  return <article className="flex min-w-0 flex-col">
    <div className="mb-5 flex items-center gap-3">
      <span className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-blue-50 text-blue-700"><Icon size={21} aria-hidden="true" /></span>
      <h3 className="text-xl font-semibold tracking-tight text-slate-900">{title}</h3>
    </div>
    <div className="mb-6 space-y-2 text-base leading-relaxed text-slate-600">{children}</div>
    <div className="mt-auto"><ProductImage src={image} alt={alt} label={screen} portrait={portrait} />{detail}</div>
  </article>
}

export default function PitchPage() {
  useEffect(() => {
    const originalTitle = document.title
    document.title = 'FleetOps: Safe, optimised fleet routing'
    return () => { document.title = originalTitle }
  }, [])

  return <div className="pitch-page min-h-screen bg-white text-slate-900">
    <a href="#pitch-main" className={`fixed left-4 top-4 z-50 -translate-y-24 rounded-lg bg-white px-4 py-3 font-semibold shadow-lg focus:translate-y-0 ${focus}`}>Skip to content</a>
    <PitchHeader overlay />

    <main id="pitch-main">
      <section aria-labelledby="hero-title" className="pitch-hero">
        <RouteNetwork>
          <p className="pitch-hero-eyebrow"><Waypoints size={16} aria-hidden="true" /> AI fleet route optimisation</p>
          <h1 id="hero-title">Every delivery.<br /><span>A smarter way forward.</span></h1>
          <p className="pitch-hero-description">Plan safer routes, keep deliveries moving and stay in control.</p>
          <div className="pitch-hero-actions">
            <a href="/demo" className="pitch-hero-primary">Explore FleetOps <ArrowRight size={18} aria-hidden="true" /></a>
            <a href="#how-it-works" className="pitch-hero-secondary">See how it works <ArrowRight size={17} aria-hidden="true" /></a>
          </div>
        </RouteNetwork>
      </section>

      <section aria-label="From possibilities to a practical plan" className="bg-slate-50 pb-12 pt-10 sm:pb-16 sm:pt-14">
        <div className="pitch-container">
          <div className="grid items-center gap-6 border-b border-slate-200 pb-9 md:grid-cols-[1.2fr_1fr] md:gap-12">
            <h2 className="text-2xl font-semibold leading-tight tracking-tight text-slate-900 sm:text-3xl">50 orders. <span className="text-blue-700">50<span aria-hidden="true">!</span><span className="sr-only"> factorial</span> possibilities.</span><br />One smarter plan.</h2>
            <div>
              <p className="text-base leading-relaxed text-slate-600">More orders mean more decisions. FleetOps turns that complexity into a practical plan for your fleet.</p>
              <details className="mt-3 text-sm text-slate-600">
                <summary className={`w-fit cursor-pointer rounded py-1 font-medium hover:text-blue-700 ${focus}`}>Why 50 factorial?</summary>
                <p className="mt-3 leading-relaxed">For 50 distinct orders, there are 50 × 49 × … × 1 possible visit sequences before fleet and delivery constraints. FleetOps uses routing heuristics to find efficient, feasible plans; it does not promise a mathematically optimal route.</p>
              </details>
            </div>
          </div>
          <div className="mt-8 grid gap-4 text-sm font-medium text-slate-700 sm:grid-cols-3">
            <p className="flex items-center gap-2.5"><Route size={18} className="text-blue-600" aria-hidden="true" /> Routes built around real constraints</p>
            <p className="flex items-center gap-2.5"><ShieldCheck size={18} className="text-blue-600" aria-hidden="true" /> Safety checks before departure</p>
            <p className="flex items-center gap-2.5"><BarChart3 size={18} className="text-blue-600" aria-hidden="true" /> Clear visibility into the outcome</p>
          </div>
          <div className="mx-auto mt-12 max-w-6xl sm:mt-14">
            <ProductImage src={routePlanner} alt="FleetOps Route Planner showing a solver-generated delivery route on the Mumbai road map, with assigned vehicles and stop order." label="Your dispatch workspace · from orders to routes" hero />
          </div>
          <p className="mx-auto mt-4 max-w-3xl text-center text-xs leading-relaxed text-slate-500">Actual product screens with sample deliveries. Demo names and locations do not represent customers or endorsements.</p>
        </div>
      </section>

      <section aria-labelledby="problem-title" className="pitch-section">
        <div className="pitch-container">
          <Eyebrow>The problem</Eyebrow>
          <h2 id="problem-title" className="pitch-heading mt-3 max-w-2xl">Delivery planning demands<br className="hidden sm:block" /> more than a spreadsheet.</h2>
          <div className="mt-9 grid gap-4 md:grid-cols-3">
            {[
              { icon: Route, title: 'Unnecessary distance', text: 'Manual planning can send trucks over the same roads. Empty capacity and unnecessary detours cost time and fuel.' },
              { icon: Clock3, title: 'Missed delivery commitments', text: 'A short route is no use if a customer is closed. Delivery windows, waiting time and driver shifts need to fit together.' },
              { icon: ShieldCheck, title: 'Preventable compliance risk', text: 'Dangerous goods make planning a safety decision. Oxidizers must never ride with flammable liquids under the included transport SOP.' },
            ].map(({ icon: Icon, title, text }) => <article key={title} className="rounded-2xl border border-slate-200 bg-slate-50 p-6">
              <Icon className="mb-5 text-blue-700" size={24} aria-hidden="true" />
              <h3 className="text-lg font-semibold">{title}</h3>
              <p className="mt-3 text-base leading-relaxed text-slate-600">{text}</p>
            </article>)}
          </div>
        </div>
      </section>

      <section id="how-it-works" aria-labelledby="workflow-title" className="pitch-section border-y border-slate-200 bg-slate-50">
        <div className="pitch-container">
          <div className="max-w-3xl"><Eyebrow>How it works</Eyebrow><h2 id="workflow-title" className="pitch-heading mt-3">One button plans the day.<br /><span className="text-blue-700">A person approves.</span></h2><p className="mt-5 max-w-2xl text-lg leading-relaxed text-slate-600">FleetOps proposes the route, explains the checks and shows the impact of a change. Your dispatcher makes the call.</p></div>
          <WorkflowExplorer />
        </div>
      </section>

      <section id="platform" aria-labelledby="features-title" className="pitch-section">
        <div className="pitch-container">
          <Eyebrow>Inside FleetOps</Eyebrow>
          <h2 id="features-title" className="pitch-heading mt-3">Built for the realities<br className="hidden sm:block" /> of your delivery day.</h2>
          <p className="mt-4 max-w-2xl text-lg leading-relaxed text-slate-600">Constraint-aware routing, traceable policy decisions and tools that keep dispatchers in control. Select any product screen for a closer look.</p>
          <div className="mt-12 grid items-start gap-x-9 gap-y-14 lg:grid-cols-2">
            <Feature icon={MapPinned} title="Constraint-aware route optimisation" image={routePlanner} screen="Route optimiser" alt="Optimised route and ordered delivery stops in the FleetOps Route Planner.">
              <p>Plan around payload, volume, delivery windows and driver shifts, with road distances and traffic-adjusted arrival estimates.</p>
              <p>Review the route and its constraints before it reaches the driver.</p>
              <details className="text-sm"><summary className={`w-fit cursor-pointer rounded font-medium text-blue-700 ${focus}`}>How routes are calculated</summary><p className="mt-2">Clarke–Wright savings, cheapest insertion and 2-opt respect kg and m³ limits. OSRM provides road distances, with estimates as a fallback; a rush-hour model adjusts ETAs.</p></details>
            </Feature>
            <Feature icon={ShieldCheck} title="Safety built into the plan" image={compliance} screen="Safety & compliance" alt="FleetOps compliance view with the hazardous-material segregation policy and its SOP reference.">
              <p>Incompatible hazmat stays off the same truck under SOP-HZ-001 §5, and hazardous loads require endorsed drivers.</p>
              <p>See what blocks departure and why, with the exact SOP clause attached. The FleetOps transport SOP flags loads at or above 454 kg for placards.</p>
            </Feature>
            <Feature icon={BookOpenCheck} title="Policy answers you can verify" image={policySearch} screen="Policy search" alt="Policy search results quoting the exact hazardous-materials SOP passage with document ID and section citation.">
              <p>Policy search quotes the exact SOP clause, with its document ID and section attached.</p>
              <p>The policy copilot refuses below its confidence threshold. The source stays available for the operator to check.</p>
            </Feature>
            <Feature icon={Wrench} title="Disruption recovery, with oversight" image={liveTracking} screen="Live Tracking" alt="FleetOps Live Tracking showing dispatched vehicles, route progress and delivery status on the map." detail={
              <details className="mt-4 rounded-xl border border-slate-200 px-4 py-3">
                <summary className={`cursor-pointer rounded text-sm font-semibold text-blue-700 ${focus}`}>View a real breakdown proposal</summary>
                <p className="mt-3 text-sm leading-relaxed text-slate-600">The remaining stop is reassigned in a reviewable proposal. Nothing is dispatched until the operator accepts.</p>
                <div className="mx-auto mt-4 max-w-sm overflow-hidden rounded-xl">
                  <ScreenshotViewer src={optimizationAgent} label="Breakdown proposal" alt="Optimization Agent showing a calculated reassignment proposal and its before-and-after impact.">
                    <img src={optimizationAgent} width={480} height={900} loading="lazy" decoding="async" alt="Optimization Agent proposing to move a broken-down van’s remaining stop to another vehicle, showing before-and-after calculations and Accept proposal and Reject buttons." className="block h-auto w-full" />
                  </ScreenshotViewer>
                </div>
              </details>
            }>
              <p>The Optimization Agent reassigns a broken-down truck’s remaining stops and proposes a plan for approval.</p>
              <p>Compare the calculated impact before accepting a change. The optional LLM selects a validated tool; operational data and route calculations come from the application.</p>
            </Feature>
            <Feature icon={Smartphone} title="Clarity at the point of delivery" image={driverApp} screen="Driver app" alt="FleetOps driver app showing the next delivery, route progress and delivery proof actions." portrait>
              <p>Put the next stop, navigation and proof of delivery in the driver’s hand. Capture a signature or verify the customer’s delivery code.</p>
              <p>Queued actions sync when connectivity returns. Live GPS shares position while the app is open and tracking is enabled.</p>
            </Feature>
            <Feature icon={BarChart3} title="Performance you can account for" image={reports} screen="Reports" alt="FleetOps Reports displaying seeded delivery metrics, route efficiency, a daily trend and export controls.">
              <p>Compare planned kilometres and time with a one-truck-per-customer baseline. Then assess delivery performance from recorded trips.</p>
              <p>Review on-time delivery, fuel and cost estimates with their assumptions. Export the results and trace decisions in the audit log.</p>
            </Feature>
          </div>
        </div>
      </section>

      <section id="proof" aria-labelledby="proof-title" className="pitch-section bg-slate-900 text-white">
        <div className="pitch-container">
          <div className="flex flex-wrap items-end justify-between gap-8">
            <div className="max-w-xl"><Eyebrow light>Measured in the demo</Eyebrow><h2 id="proof-title" className="pitch-heading mt-3">See the difference<br />in the distance.</h2><p className="mt-5 text-base leading-relaxed text-slate-300">An efficient plan should have a clear comparison. Here is how FleetOps performed against separate trips to each customer in the same demo scenario.</p></div>
            <div><p className="text-6xl font-semibold tracking-tight text-blue-300 tabular-nums sm:text-7xl">53.2<span className="text-4xl">%</span></p><p className="mt-3 text-sm font-medium text-slate-200">fewer kilometres · demo scenario</p></div>
          </div>
          <DemoComparison />
          <p className="mt-6 max-w-3xl text-sm leading-relaxed text-slate-300">71.188 km planned vs 152.240 km for separate round trips, with every stop assigned. Sample Mumbai deliveries, estimated road distances and rush-hour modelling. These are scenario results, not measured customer savings.</p>
          <details className="mt-8 rounded-xl border border-slate-700 px-5 py-4 sm:px-6">
            <summary className="cursor-pointer rounded text-base font-medium text-white focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-blue-300">Explore technical validation</summary>
            <p className="mt-5 text-sm leading-relaxed text-slate-300">Retrieval and backend checks provide another view of the prototype. Recall and MRR below use the untouched test set: 40 answerable and 5 unanswerable questions. Retrieval scores do not guarantee answer correctness.</p>
            <dl className="mt-6 grid gap-px overflow-hidden rounded-xl border border-slate-700 bg-slate-700 sm:grid-cols-2 lg:grid-cols-3">
              {[
                ['0.80', 'Recall@1', 'Correct SOP passage ranked first.'],
                ['0.925', 'Recall@3', 'Correct SOP passage in the top three.'],
                ['0.87', 'MRR', 'Mean reciprocal rank of the correct passage.'],
                ['0.077 ms', 'p95 search latency', 'Local retrieval only; excludes network and index build.'],
                ['426', 'Passing backend tests', 'Full backend suite; no tests skipped or failed.'],
              ].map(([value, label, description]) => <div key={label} className="bg-slate-900 p-6">
                <dt className="text-sm font-medium text-slate-300">{label}</dt>
                <dd className="mt-3 text-3xl font-semibold tracking-tight text-white tabular-nums">{value}</dd>
                <dd className="mt-3 text-sm leading-relaxed text-slate-300">{description}</dd>
              </div>)}
            </dl>
            <div className="mt-6 space-y-3 text-sm leading-relaxed text-slate-300">
              <p>From <code>backend/</code>, run <code>venv/bin/python -m app.services.rag.evaluation</code> and read the “test set” block. Latency varies by machine and run.</p>
              <p>Run <code>venv/bin/python -m pytest -q</code> for the backend test count.</p>
              <p>Reproduce the demo route comparison with <code>PYTHONPATH=. venv/bin/python ../documentation/pitch/measure_demo.py</code>.</p>
            </div>
          </details>
        </div>
      </section>
    </main>
    <PitchFooter />
  </div>
}
