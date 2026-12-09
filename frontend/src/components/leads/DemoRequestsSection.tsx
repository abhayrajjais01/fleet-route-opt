// ─── DEMO REQUESTS (Admin) ──────────────────────────────────────────────────────────────────────
// Visitors who filled in the public "Explore demo" form, newest first. Only real administrator accounts can load
// this list: the server refuses the shared demo accounts, and the workspace hides the section in demo mode.
import { useCallback, useEffect, useState } from 'react'
import { API_V1 } from '../../lib/api'
import { EXPLORE_OPTIONS, type ExploreArea } from '../../lib/demoRequest'

interface DemoRequestRow { id: number; full_name: string; email: string; phone: string; company: string | null; explore_areas: ExploreArea[]; created_at: string }

const AREA_TITLE = Object.fromEntries(EXPLORE_OPTIONS.map(o => [o.area, o.title])) as Record<ExploreArea, string>
const WHEN = new Intl.DateTimeFormat('en-IN', { day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit', timeZone: 'Asia/Kolkata' })

export default function DemoRequestsSection({ authToken }: { authToken: string | null }) {
  const [rows, setRows] = useState<DemoRequestRow[] | null>(null)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(async () => {
    if (!authToken) return
    setError(null)
    try {
      const res = await fetch(`${API_V1}/demo-requests?limit=500`, { headers: { Authorization: `Bearer ${authToken}` } })
      const body = await res.json().catch(() => null)
      if (!res.ok) { setError(typeof body?.detail === 'string' ? body.detail : `Could not load demo requests (${res.status}).`); setRows([]); return }
      setRows(body as DemoRequestRow[])
    } catch {
      setError("Can't reach the server. Check your connection, then refresh.")
      setRows([])
    }
  }, [authToken])

  useEffect(() => { load() }, [load])

  // For a visitor who asks to have their details removed (see /privacy).
  const remove = async (r: DemoRequestRow) => {
    if (!authToken || !window.confirm(`Delete ${r.full_name}'s request? Their contact details are removed for good.`)) return
    setError(null)
    try {
      const res = await fetch(`${API_V1}/demo-requests/${r.id}`, { method: 'DELETE', headers: { Authorization: `Bearer ${authToken}` } })
      if (!res.ok && res.status !== 404) {
        const body = await res.json().catch(() => null)
        setError(typeof body?.detail === 'string' ? body.detail : `Could not delete the request (${res.status}).`)
        return
      }
      setRows(list => list?.filter(x => x.id !== r.id) ?? null)
    } catch {
      setError("Can't reach the server. Check your connection, then try again.")
    }
  }

  return (
    <div className="flex h-full flex-col overflow-hidden">
      <div className="flex flex-shrink-0 items-center justify-between border-b border-slate-200 px-5 py-4">
        <div>
          <p className="text-sm font-bold text-slate-800">Demo requests</p>
          <p className="text-xs text-slate-400">People who opened the demo from the public site. Contact only about their demo. Requests are deleted after 12 months.</p>
        </div>
        <button onClick={load} disabled={!authToken} className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-semibold text-slate-700 hover:bg-slate-50 disabled:opacity-50">Refresh</button>
      </div>
      {error && <p role="alert" className="mx-5 mt-3 rounded-lg bg-red-50 px-3 py-2 text-xs text-red-700">{error}</p>}
      <div className="flex-1 overflow-auto p-5">
        {rows === null ? <p role="status" className="text-sm text-slate-500">Loading…</p>
          : rows.length === 0 ? (!error && <p className="text-sm text-slate-500">No demo requests yet.</p>)
            : <table className="w-full min-w-[720px] text-left text-sm">
              <caption className="sr-only">Demo requests, newest first</caption>
              <thead className="border-b border-slate-200 text-xs uppercase tracking-wide text-slate-500">
                <tr><th scope="col" className="py-2 pr-4 font-semibold">Received</th><th scope="col" className="py-2 pr-4 font-semibold">Name</th><th scope="col" className="py-2 pr-4 font-semibold">Email</th><th scope="col" className="py-2 pr-4 font-semibold">Phone</th><th scope="col" className="py-2 pr-4 font-semibold">Company</th><th scope="col" className="py-2 pr-4 font-semibold">Interested in</th><th scope="col" className="py-2"><span className="sr-only">Actions</span></th></tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {rows.map(r => <tr key={r.id} className="align-top">
                  <td className="whitespace-nowrap py-2.5 pr-4 text-slate-500">{WHEN.format(new Date(r.created_at))}</td>
                  <td className="py-2.5 pr-4 font-medium text-slate-800">{r.full_name}</td>
                  <td className="py-2.5 pr-4"><a href={`mailto:${r.email}`} className="text-blue-700 hover:underline">{r.email}</a></td>
                  <td className="whitespace-nowrap py-2.5 pr-4"><a href={`tel:${r.phone.replace(/[^\d+]/g, '')}`} className="text-blue-700 hover:underline">{r.phone}</a></td>
                  <td className="py-2.5 pr-4 text-slate-700">{r.company ?? <span className="text-slate-400">—</span>}</td>
                  <td className="py-2.5 pr-4 text-slate-700">{r.explore_areas.length ? r.explore_areas.map(a => AREA_TITLE[a] ?? a).join(', ') : <span className="text-slate-400">No preference</span>}</td>
                  <td className="py-2.5 text-right"><button onClick={() => remove(r)} aria-label={`Delete ${r.full_name}'s request`} className="rounded text-xs font-medium text-red-600 hover:text-red-800 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-red-600">Delete</button></td>
                </tr>)}
              </tbody>
            </table>}
      </div>
    </div>
  )
}
