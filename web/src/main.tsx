import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import App from './App.tsx'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)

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
