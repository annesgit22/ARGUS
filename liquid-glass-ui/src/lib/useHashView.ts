import { useCallback, useEffect, useState } from 'react'

/**
 * The selected view, kept in the URL hash (`#schema`) so each view is addressable, survives a
 * reload and works with the browser's back button. An unknown hash falls back to the first view.
 */
export function useHashView<T extends string>(views: readonly T[]): [T, (v: T) => void] {
  const read = useCallback((): T => {
    const h = window.location.hash.replace(/^#\/?/, '') as T
    return views.includes(h) ? h : views[0]
  }, [views])

  const [view, setView] = useState<T>(read)

  useEffect(() => {
    const on = () => setView(read())
    window.addEventListener('hashchange', on)
    return () => window.removeEventListener('hashchange', on)
  }, [read])

  const go = useCallback((v: T) => {
    if (window.location.hash !== `#${v}`) window.location.hash = v
    setView(v)
  }, [])

  return [view, go]
}
