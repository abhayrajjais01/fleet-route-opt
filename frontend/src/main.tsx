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

// Site map:
//   /        public product page        /demo   "Explore demo" form, then opens the demo at /app
//   /login   sign in                    /app    the workspace (App keeps the address on /login or /app)
//   /privacy privacy notice
// The public pages never mount App, restore a session or request fleet data, and skip its remote font stylesheet.
// Any other address (including the old /pitch) shows the product page at /.
const path = window.location.pathname.replace(/\/+$/, '') || '/'
const isApp = path === '/login' || path === '/app'
const PUBLIC_PAGES = ['/', '/demo', '/privacy']
if (!isApp && !PUBLIC_PAGES.includes(path)) window.history.replaceState(null, '', `/${window.location.hash}`)
const { default: Page } = isApp
  ? await import('./App')
  : path === '/demo'
    ? await import('./components/pitch/DemoRequestPage')
    : path === '/privacy'
      ? await import('./components/pitch/PrivacyPage')
      : await import('./components/pitch/PitchPage')
if (isApp) await import('./app-fonts.css')

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <Page />
  </React.StrictMode>,
)
