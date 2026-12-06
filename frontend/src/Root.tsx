// ─── ROOT: login page, then the workspace for a signed-in account or demo mode ───────────────
// Kept apart from the workspace (App.tsx) so the login page loads without the whole app behind it. The workspace
// starts downloading in the background as soon as this page is up, so signing in does not wait for it.
import { lazy, Suspense, useEffect, useState } from 'react'
import LoginPage from './components/auth/LoginPage'
import ChangePassword from './components/auth/ChangePassword'
import { activate, restore, type Session } from './lib/session'

const loadWorkspace = () => import('./App')
const Workspace = lazy(loadWorkspace)

function Loading() {
  return (
    <div className="h-screen flex items-center justify-center bg-slate-50" role="status" aria-live="polite">
      <span className="w-5 h-5 rounded-full border-2 border-slate-300 border-t-slate-600 animate-spin" aria-hidden />
      <span className="sr-only">Loading…</span>
    </div>
  )
}

export default function Root() {
  // undefined while the stored session is being checked; null at the login page.
  const [session, setSession] = useState<Session | null | undefined>(undefined)
  const [notice, setNotice] = useState<string | null>(null)

  useEffect(() => {
    restore().then(({ session: s, notice: reason }) => {
      if (reason) setNotice(reason)
      setSession(activate(s))
    })
  }, [])

  // Fetch the workspace while the person types their password (a failed fetch is retried when it is needed).
  useEffect(() => {
    if (session !== null) return
    const timer = setTimeout(() => { loadWorkspace().catch(() => {}) }, 300)
    return () => clearTimeout(timer)
  }, [session])

  if (session === undefined) return <Loading />
  if (session === null) {
    return <LoginPage notice={notice} onSession={s => { setNotice(null); setSession(activate(s)) }} />
  }
  const key = session.mode === 'user' ? `user:${session.user.id}` : 'demo'
  const signOut = () => { activate(null); setSession(null) }
  if (session.mode === 'user' && session.user.must_change_password) {
    return <ChangePassword session={session} required onDone={s => setSession(activate(s))} onCancel={signOut} />
  }
  return (
    <Suspense fallback={<Loading />}>
      <Workspace key={key} session={session} onSignOut={signOut} onSession={s => setSession(activate(s))} />
    </Suspense>
  )
}
