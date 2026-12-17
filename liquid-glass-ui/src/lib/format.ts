/** Formatting helpers shared by both apps; each one matches what the original UIs printed. */

/** `(n ?? 0).toLocaleString()` — the main UI's `num()`. */
export const num = (n: number | null | undefined) => (n ?? 0).toLocaleString()

/** The demo's `fmtNum()`: an em dash for a missing value. */
export const fmtNum = (n: number | null | undefined) =>
  n === null || n === undefined ? '—' : Number(n).toLocaleString()

/** A 0–1 fraction as a percentage. */
export const pct = (f: number | null | undefined, digits = 0) => `${(100 * (f ?? 0)).toFixed(digits)}%`

/** The demo's short type names: `INTEGER` → `int`, `VARCHAR(40)` → `text`. */
export function shortType(t: string | null | undefined): string {
  if (!t) return '?'
  const m = t.match(/^(\w+)/)
  const base = m ? m[1].toLowerCase() : t.toLowerCase()
  const map: Record<string, string> = {
    integer: 'int',
    biginteger: 'bigint',
    varchar: 'text',
    character: 'text',
    boolean: 'bool',
    timestamp: 'ts',
  }
  return map[base] || base.slice(0, 8)
}

/** `orders.db` from a path, `olist @ localhost:5432` from a PostgreSQL URL. */
export function shortDbLabel(url: string | null | undefined): string {
  if (!url) return ''
  if (url.startsWith('postgresql://') || url.startsWith('postgres://')) {
    const m = url.match(/@([^/]+)\/(.+)$/)
    return m ? `${m[2]} @ ${m[1]}` : url.slice(0, 40)
  }
  return url.split(/[\\/]/).pop() || url
}

/** Whether the demo's "Simulate Schema Change" applies (it only edits SQLite files). */
export function isSqlite(url: string | null | undefined): boolean {
  return !!url && (url.startsWith('sqlite') || (!url.includes('://') && url.endsWith('.sqlite')))
}

/** `2026-12-09T10:31:00` → `2026-12-09 10:31`. */
export const shortTimestamp = (s: string | null | undefined) => (s || '').replace('T', ' ').slice(0, 16)

/** A wall-clock time with seconds, in the visitor's locale. */
export const clock = (t?: string | number | Date | null) =>
  t ? new Date(t).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' }) : '—'
