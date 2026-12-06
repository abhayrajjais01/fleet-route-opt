import { useRef, useState } from 'react'
import { ArrowRight, GitBranch, Menu, Route, X } from 'lucide-react'

const focus = 'focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-blue-600'
const navigation = [
  { label: 'Platform', href: '#platform' },
  { label: 'How it works', href: '#how-it-works' },
  { label: 'Results', href: '#proof' },
]

function Brand({ light = false }: { light?: boolean }) {
  return <a href="/pitch" aria-label="FleetOps home" className={`inline-flex shrink-0 items-center gap-2.5 rounded-md ${focus}`}>
    <span className="flex size-9 items-center justify-center rounded-lg bg-blue-600 text-white"><Route size={20} aria-hidden="true" /></span>
    <span className={`text-xl font-bold tracking-tight ${light ? 'text-white' : 'text-slate-950'}`}>FleetOps</span>
  </a>
}

export function PitchHeader() {
  const [menuOpen, setMenuOpen] = useState(false)
  const toggleRef = useRef<HTMLButtonElement>(null)
  return <header className="pitch-header sticky top-0 z-30 border-b border-slate-200/80 bg-white/95 backdrop-blur-xl">
    <nav aria-label="Main navigation" className="pitch-container relative flex min-h-18 items-center justify-between gap-3"
      onKeyDown={event => { if (event.key === 'Escape' && menuOpen) { setMenuOpen(false); toggleRef.current?.focus() } }}>
      <Brand />
      <div className="hidden items-center gap-8 lg:flex">
        {navigation.map(link => <a key={link.href} href={link.href} className={`rounded text-sm font-medium text-slate-600 hover:text-blue-700 ${focus}`}>{link.label}</a>)}
      </div>
      <div className="flex items-center gap-2 sm:gap-5">
        <a href="/" className={`hidden rounded text-sm font-semibold text-slate-700 hover:text-blue-700 sm:inline-flex ${focus}`}>Sign in</a>
        <a href="/" className={`inline-flex min-h-11 items-center justify-center gap-2 rounded-lg bg-blue-600 px-3.5 py-2 text-sm font-semibold text-white hover:bg-blue-700 sm:px-5 ${focus}`}>Explore demo <ArrowRight size={15} className="hidden sm:block" aria-hidden="true" /></a>
        <button type="button" ref={toggleRef} aria-label={menuOpen ? 'Close navigation' : 'Open navigation'} aria-expanded={menuOpen} aria-controls="pitch-mobile-navigation" onClick={() => setMenuOpen(!menuOpen)} className={`flex size-11 items-center justify-center rounded-lg text-slate-700 hover:bg-slate-100 lg:hidden ${focus}`}>
          {menuOpen ? <X size={22} aria-hidden="true" /> : <Menu size={22} aria-hidden="true" />}
        </button>
      </div>
      {menuOpen && <div id="pitch-mobile-navigation" className="absolute inset-x-0 top-full rounded-b-2xl border border-t-0 border-slate-200 bg-white p-3 shadow-xl lg:hidden">
        {navigation.map(link => <a key={link.href} href={link.href} onClick={() => setMenuOpen(false)} className={`block rounded-lg px-4 py-3 text-base font-medium text-slate-700 hover:bg-blue-50 hover:text-blue-700 ${focus}`}>{link.label}</a>)}
        <a href="/" className={`block rounded-lg px-4 py-3 text-base font-medium text-slate-700 hover:bg-blue-50 ${focus}`}>Sign in</a>
      </div>}
    </nav>
  </header>
}

export function PitchFooter() {
  return <footer className="bg-slate-950 text-white">
    <section aria-labelledby="cta-title" className="pitch-container grid items-center gap-8 border-b border-slate-800 py-14 sm:py-20 lg:grid-cols-[1fr_auto]">
      <div>
        <p className="text-sm font-semibold text-blue-300">YOUR NEXT DELIVERY, BETTER PLANNED</p>
        <h2 id="cta-title" className="pitch-heading mt-4 max-w-2xl">Put a smarter plan<br />behind every delivery.</h2>
        <p className="mt-5 max-w-xl text-base leading-relaxed text-slate-300">Explore the planner, review safety checks and follow a delivery through to completion. Try it with sample orders.</p>
      </div>
      <a href="/" className="inline-flex min-h-13 w-fit items-center justify-center gap-3 rounded-xl bg-blue-600 px-7 py-4 text-base font-semibold text-white transition-colors hover:bg-blue-500 focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-blue-300">Explore FleetOps <ArrowRight size={19} aria-hidden="true" /></a>
    </section>
    <div className="pitch-container grid gap-10 py-12 sm:grid-cols-[1.5fr_1fr_1fr]">
      <div><Brand light /><p className="mt-5 max-w-xs text-sm leading-relaxed text-slate-400">Route planning, dispatch confidence<br />and delivery visibility.</p></div>
      <nav aria-label="Footer platform navigation">
        <p className="mb-4 text-sm font-semibold text-white">Platform</p>
        <ul className="space-y-3 text-sm text-slate-300">{navigation.map(link => <li key={link.href}><a href={link.href} className={`rounded hover:text-white ${focus}`}>{link.label}</a></li>)}</ul>
      </nav>
      <nav aria-label="Footer resources">
        <p className="mb-4 text-sm font-semibold text-white">Explore</p>
        <ul className="space-y-3 text-sm text-slate-300">
          <li><a href="/" className={`rounded hover:text-white ${focus}`}>Interactive demo</a></li>
          <li><a href="https://github.com/abhayrajjais01/fleet-route-opt" className={`inline-flex items-center gap-2 rounded hover:text-white ${focus}`}><GitBranch size={15} aria-hidden="true" /> Source on GitHub</a></li>
        </ul>
      </nav>
    </div>
    <div className="pitch-container border-t border-slate-800 py-6 text-xs leading-relaxed text-slate-400">FleetOps is a working product prototype. Demonstrations use sample deliveries.</div>
  </footer>
}
