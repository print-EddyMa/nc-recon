import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.tsx'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)

// A page left open while a new version is installed asks for files that are gone.
// It loads the new version, but only once the server has answered with one: with
// no signal the page in hand is better than a blank one.
window.addEventListener('vite:preloadError', () => {
  const mine = document.querySelector<HTMLScriptElement>('script[type="module"][src]')?.src.split('/').pop()
  if (!mine) return
  fetch(window.location.pathname, { cache: 'no-store' })
    .then(async (r) => {
      const page = r.ok ? await r.text() : ''
      if (page.includes('id="root"') && !page.includes(mine)) window.location.reload()
    })
    .catch(() => undefined)
})

// ratings and photos a crew made without signal go out from whichever page is opened next
const sendWaiting = () => {
  try {
    if (localStorage.getItem('ncr:visits:out')?.includes('{')) void import('./lib/count').then((m) => m.sendVisits())
    if (localStorage.getItem('ncr:reports:out')) void import('./lib/county').then((m) => m.flushOutbox())
  } catch {
    /* storage is blocked: nothing can be waiting either */
  }
}
sendWaiting()
window.addEventListener('online', sendWaiting)
