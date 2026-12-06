// ─── KEEP UNCHANGED DATA ─────────────────────────────────────────────────────
// The workspace reloads hubs, vehicles, drivers, users and shipments every 10 seconds. Most reloads bring back exactly
// what is already on screen; handing React the old array then lets it skip re-rendering the whole app (maps included).

/** `next`, or `prev` itself when the two hold the same data. Items that did not change keep their old object too. */
export function keep<T>(prev: T[], next: T[]): T[] {
  if (prev === next) return prev
  const seen = new Map(prev.map(x => [JSON.stringify(x), x]))
  let changed = prev.length !== next.length
  const out = next.map((x, i) => {
    const old = seen.get(JSON.stringify(x))
    if (old === undefined || old !== prev[i]) changed = true
    return old ?? x
  })
  return changed ? out : prev
}
