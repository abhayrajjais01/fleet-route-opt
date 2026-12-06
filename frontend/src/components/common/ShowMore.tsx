// ─── SHOW MORE ───────────────────────────────────────────────────────────────
// Long tables draw their first rows only, with a button for the next batch. A month of orders or audit entries can
// run to thousands of rows; drawing them all makes every keystroke in the search box and every 10-second refresh slow.
import { useEffect, useState } from 'react'

/**
 * The first `step` items (plus any `pinned` one further down, such as a row that was just added) and a footer that
 * shows the next batch. Changing `resetKey` (a filter or search) goes back to the first batch.
 */
export function useShowMore<T>(items: T[], resetKey: string, pinned?: (item: T) => boolean, step = 100) {
  const [limit, setLimit] = useState(step)
  useEffect(() => setLimit(step), [resetKey, step])
  const shown = items.length <= limit ? items : items.filter((x, i) => i < limit || (pinned?.(x) ?? false))
  const hidden = items.length - shown.length
  const footer = hidden > 0 ? (
    <div className="flex items-center justify-center gap-3 border-t border-slate-100 py-3 text-xs text-slate-500">
      <span>Showing {shown.length} of {items.length}</span>
      <button onClick={() => setLimit(l => l + step)} className="rounded-lg border border-slate-200 bg-white px-3 py-1.5 font-semibold text-slate-700 hover:bg-slate-50">
        Show {Math.min(step, hidden)} more
      </button>
      <button onClick={() => setLimit(items.length)} className="font-semibold text-blue-700 hover:underline">Show all</button>
    </div>
  ) : null
  return { shown, footer }
}
