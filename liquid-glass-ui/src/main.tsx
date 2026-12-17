import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'

import { ArgusApp } from './apps/argus/ArgusApp'
import { initTheme } from './lib/theme'
import './styles.css'

initTheme('argus')

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <ArgusApp />
  </StrictMode>,
)
