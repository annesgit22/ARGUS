/**
 * Session state for the demo UI, talking to demo/backend.py exactly as demo/static/index.html did
 * (through the `/demo-api` proxy prefix, which Vite rewrites to the backend's `/api`):
 *
 *   connect     POST /api/connect {target, force:false}, then poll GET /api/progress every 400 ms
 *   loadAll     GET /api/schema, /api/graph, /api/status (in parallel)
 *   table       GET /api/table/{name}
 *   analytics   GET /api/graph/analytics
 *   memory      GET /api/memory
 *   joinPath    POST /api/graph/path {source, target}
 *   drift       GET /api/drift
 *   simulate    POST /api/simulate-drift
 *   events      GET /api/events  (Server-Sent Events; reconnects 4 s after an error)
 */
import { useCallback, useEffect, useRef, useState } from 'react'

import { createClient } from '@/lib/http'
import { shortDbLabel } from '@/lib/format'
import type {
  DemoEvent,
  DemoMemory,
  DemoStatus,
  DriftReport,
  Graph,
  GraphAnalytics,
  Job,
  JoinPathResult,
  KnownDatabase,
  Snapshot,
  TableDetail,
} from '@/lib/types'

export const DEMO_BASE = '/demo-api'
export const demoApi = createClient(DEMO_BASE)

const POLL_MS = 400

export type ConnState = { state: 'online' | 'loading' | 'offline'; label: string; detail: string }

export type LogEntry = { id: number; time: string; type: 'drift' | 'clean' | 'monitor' | 'ddl'; msg: string }

export type MonitorBadge = { state: 'trigger' | 'polling' | 'inactive'; label: string }

/** "table removed: staff" reads better in the live log than "1 table(s) dropped". */
export function driftDetail(d: DriftReport): string {
  const parts: string[] = []
  const list = (names: string[], limit = 3) =>
    names.length > limit ? names.slice(0, limit).join(', ') + ` +${names.length - limit} more` : names.join(', ')
  if (d.dropped_tables?.length) parts.push(`table removed: ${list(d.dropped_tables)}`)
  if (d.added_tables?.length) parts.push(`table added: ${list(d.added_tables)}`)
  if (d.dropped_columns?.length) parts.push(`column removed: ${list(d.dropped_columns)}`)
  if (d.added_columns?.length) parts.push(`column added: ${list(d.added_columns)}`)
  if (d.changed_columns?.length)
    parts.push(`column altered: ${list(d.changed_columns.map((c) => (c.column ? `${c.table}.${c.column}` : c.table)))}`)
  return parts.length ? parts.join(' · ') : d.summary || 'structure changed'
}

export function useDemo() {
  const [conn, setConn] = useState<ConnState>({ state: 'offline', label: 'Not connected', detail: '' })
  const [connected, setConnected] = useState(false)
  const [connecting, setConnecting] = useState(false)
  const [fraction, setFraction] = useState(0)
  const [schema, setSchema] = useState<Snapshot | null>(null)
  const [graph, setGraph] = useState<Graph | null>(null)
  const [currentUrl, setCurrentUrl] = useState<string | null>(null)
  const [known, setKnown] = useState<KnownDatabase[]>([])
  const [initialTarget, setInitialTarget] = useState<string | null>(null)
  const [hasConnectedOnce, setHasConnectedOnce] = useState(false)

  const [drift, setDrift] = useState<DriftReport | null>(null)
  const [driftNotice, setDriftNotice] = useState<string | null>(null)
  const [log, setLog] = useState<LogEntry[]>([])
  const [monitor, setMonitor] = useState<MonitorBadge>({ state: 'inactive', label: 'Not monitoring' })
  const [schemaRefreshes, setSchemaRefreshes] = useState(0)

  const alive = useRef(true)
  const pollTimer = useRef<number | undefined>(undefined)
  const logId = useRef(0)

  useEffect(() => {
    alive.current = true
    return () => {
      alive.current = false
      window.clearInterval(pollTimer.current)
    }
  }, [])

  const appendLog = useCallback((type: LogEntry['type'], msg: string) => {
    const time = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })
    setLog((prev) => [{ id: ++logId.current, time, type, msg }, ...prev].slice(0, 30))
  }, [])

  const loadAll = useCallback(async () => {
    try {
      const [snap, gr, status] = await Promise.all([
        demoApi.get<Snapshot>('/schema'),
        demoApi.get<Graph>('/graph'),
        demoApi.get<DemoStatus>('/status'),
      ])
      if (!alive.current) return
      setSchema(snap)
      setGraph(gr)
      setConnected(true)
      setHasConnectedOnce(true)
      setKnown(status.known_databases || [])
      setCurrentUrl(status.current_url)
      setConn({ state: 'online', label: 'Connected', detail: shortDbLabel(status.current_url || '') })
      setConnecting(false)
    } catch (e) {
      if (!alive.current) return
      setConn({ state: 'offline', label: 'Load failed', detail: (e as Error).message })
      setConnecting(false)
    }
  }, [])

  const pollExploration = useCallback(() => {
    window.clearInterval(pollTimer.current)
    return new Promise<Job>((resolve) => {
      pollTimer.current = window.setInterval(async () => {
        try {
          const j = await demoApi.get<Job>('/progress')
          if (!alive.current) return
          setFraction(j.fraction)
          setConn({ state: 'loading', label: j.message, detail: '' })
          setConnecting(true)
          if (!j.running) {
            window.clearInterval(pollTimer.current)
            setFraction(0)
            if (j.error) {
              setConn({ state: 'offline', label: 'Error', detail: j.error.slice(0, 60) })
              setConnecting(false)
            } else {
              await loadAll()
            }
            resolve(j)
          }
        } catch {
          /* network hiccup, keep polling */
        }
      }, POLL_MS)
    })
  }, [loadAll])

  const connect = useCallback(
    async (target: string): Promise<Job> => {
      setConnecting(true)
      setConn({ state: 'loading', label: 'Connecting…', detail: '' })
      setFraction(0)
      try {
        // The original always sent force:false, also from "Re-explore".
        await demoApi.post('/connect', { target, force: false })
      } catch (e) {
        setConnecting(false)
        setConn({ state: 'offline', label: 'Failed', detail: (e as Error).message })
        throw e
      }
      return pollExploration()
    },
    [pollExploration],
  )

  const table = useCallback((name: string) => demoApi.get<TableDetail>(`/table/${encodeURIComponent(name)}`), [])
  const analytics = useCallback(() => demoApi.get<GraphAnalytics>('/graph/analytics'), [])
  const memory = useCallback(() => demoApi.get<DemoMemory>('/memory'), [])
  const joinPath = useCallback(
    (source: string, target: string) => demoApi.post<JoinPathResult>('/graph/path', { source, target }),
    [],
  )

  const runDriftCheck = useCallback(async () => {
    const d = await demoApi.get<DriftReport>('/drift')
    setDrift(d)
    setDriftNotice(null)
    return d
  }, [])

  const simulate = useCallback(async () => {
    try {
      const r = await demoApi.post<{ applied: string[] }>('/simulate-drift')
      return r
    } catch (e) {
      setDriftNotice((e as Error).message)
      throw e
    }
  }, [])

  /* ------------------------------------------------------------- SSE */
  const handleEvent = useCallback(
    (evt: DemoEvent) => {
      const type = evt.type
      if (type === 'monitor_start' || type === 'monitor_status') {
        const e = evt as { mode?: string; message?: string }
        const mode = e.mode || 'unknown'
        const msg = e.message || mode
        if (mode === 'pg_trigger') setMonitor({ state: 'trigger', label: 'Live trigger' })
        else if (mode === 'pg_reconnecting') setMonitor({ state: 'inactive', label: 'Reconnecting' })
        else if (mode.includes('poll')) setMonitor({ state: 'polling', label: 'Polling' })
        else setMonitor({ state: 'inactive', label: mode })
        appendLog('monitor', msg)
        return
      }
      if (type === 'ddl_notify') {
        appendLog('ddl', (evt as { message?: string }).message || 'DDL notification')
        return
      }
      if (type === 'drift_event') {
        const report = ((evt as { report?: DriftReport }).report || {}) as DriftReport
        const trigger = report.trigger || 'detected'
        if (report.changed) {
          appendLog('drift', `Schema change detected (${trigger}): ${driftDetail(report)}`)
          setDrift(report)
          setDriftNotice(null)
        } else {
          appendLog('clean', `No structural change (${trigger})`)
        }
        return
      }
      if (type === 'schema_refresh') {
        // The backend re-explored after drift: reload so the explorer shows new/empty tables.
        loadAll().then(() => {
          appendLog('monitor', (evt as { message?: string }).message || 'Explorer schema refreshed')
          setSchemaRefreshes((n) => n + 1)
        })
      }
    },
    [appendLog, loadAll],
  )

  useEffect(() => {
    let source: EventSource | null = null
    let retry: number | undefined
    const start = () => {
      source?.close()
      source = new EventSource(`${DEMO_BASE}/events`)
      source.onmessage = (e) => {
        if (!e.data || e.data.startsWith(':')) return
        try {
          handleEvent(JSON.parse(e.data))
        } catch {
          /* not JSON */
        }
      }
      source.onerror = () => {
        setMonitor({ state: 'inactive', label: 'Connection lost' })
        source?.close()
        window.clearTimeout(retry)
        retry = window.setTimeout(start, 4000)
      }
    }
    start()
    return () => {
      window.clearTimeout(retry)
      source?.close()
    }
  }, [handleEvent])

  /* ------------------------------------------------------------ init */
  useEffect(() => {
    ;(async () => {
      try {
        const s = await demoApi.get<DemoStatus>('/status')
        if (!alive.current) return
        if (s.current_url) setInitialTarget(s.current_url)
        setKnown(s.known_databases || [])
        setCurrentUrl(s.current_url)
        if (s.connected) await loadAll()
        else if (s.job && s.job.running) {
          setConn({ state: 'loading', label: s.job.message, detail: '' })
          setConnecting(true)
          pollExploration()
        }
      } catch {
        if (alive.current) setConn({ state: 'offline', label: 'Server unreachable', detail: '' })
      }
    })()
  }, [loadAll, pollExploration])

  return {
    conn,
    connected,
    connecting,
    fraction,
    schema,
    graph,
    currentUrl,
    known,
    initialTarget,
    hasConnectedOnce,
    drift,
    driftNotice,
    log,
    monitor,
    schemaRefreshes,
    connect,
    loadAll,
    table,
    analytics,
    memory,
    joinPath,
    runDriftCheck,
    simulate,
  }
}

export type DemoSession = ReturnType<typeof useDemo>
