import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'

import { DemoApp } from './apps/demo/DemoApp'
import { initTheme } from './lib/theme'
import './styles.css'

initTheme('demo')

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <DemoApp />
  </StrictMode>,
)
