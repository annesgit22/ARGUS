/**
 * Light/dark theme on `<html data-theme>`, which both this app's Tailwind `dark:` variant and the
 * Liquid Glass kit read. Starts from the visitor's saved choice, else the system preference, and
 * follows the system while no choice has been made.
 */
import { useEffect, useState } from 'react'

export type Theme = 'light' | 'dark'

const KEY = 'argus-lg-theme'

function saved(): Theme | null {
  try {
    const v = localStorage.getItem(KEY)
    return v === 'light' || v === 'dark' ? v : null
  } catch {
    return null
  }
}

const system = (): Theme => (window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light')

export function currentTheme(): Theme {
  return document.documentElement.getAttribute('data-theme') === 'dark' ? 'dark' : 'light'
}

export function applyTheme(theme: Theme, persist = false) {
  document.documentElement.setAttribute('data-theme', theme)
  if (persist) {
    try {
      localStorage.setItem(KEY, theme)
    } catch {
      /* storage blocked: the choice lasts for this page only */
    }
  }
  window.dispatchEvent(new CustomEvent('argus-theme', { detail: theme }))
}

export function initTheme(app: 'argus' | 'demo') {
  document.documentElement.setAttribute('data-app', app)
  applyTheme(saved() ?? system())
  window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => {
    if (!saved()) applyTheme(system())
  })
}

export function toggleTheme(): Theme {
  const next: Theme = currentTheme() === 'dark' ? 'light' : 'dark'
  applyTheme(next, true)
  return next
}

/** The current theme, re-rendering when it changes (the graphs redraw their colours on it). */
export function useTheme(): Theme {
  const [theme, setTheme] = useState<Theme>(currentTheme)
  useEffect(() => {
    const on = () => setTheme(currentTheme())
    window.addEventListener('argus-theme', on)
    return () => window.removeEventListener('argus-theme', on)
  }, [])
  return theme
}
