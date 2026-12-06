import React from 'react'
import ReactDOM from 'react-dom/client'
import './index.css'

// After a deploy, a tab opened earlier still asks for the previous build's page files, which no longer exist.
// Vite reports that as a preload error; reload to pick up the new build. At most one automatic reload per
// 5 minutes, so a file that is really missing shows the error instead of reloading in a loop.
const RELOAD_KEY = 'fleetops:reloaded-for-new-build-at'
const RELOAD_GAP_MS = 5 * 60_000
window.addEventListener('vite:preloadError', event => {
  let last = 0
  try { last = Number(sessionStorage.getItem(RELOAD_KEY)) || 0 } catch { return }   // no storage: can't guard, don't reload
  if (Date.now() - last < RELOAD_GAP_MS) return
  event.preventDefault()
  try { sessionStorage.setItem(RELOAD_KEY, String(Date.now())) } catch { return }
  window.location.reload()
})

// The public pitch never mounts App, restores a session or requests fleet data.
// Keep the existing app and its remote font stylesheet off this public path.
const isPitchPage = window.location.pathname === '/pitch'
const { default: Page } = isPitchPage
  ? await import('./components/pitch/PitchPage')
  : await import('./App')
if (!isPitchPage) await import('./app-fonts.css')

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <Page />
  </React.StrictMode>,
)
