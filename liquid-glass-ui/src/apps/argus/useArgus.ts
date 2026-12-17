/**
 * Session state for the main ARGUS UI, talking to argus/web/app.py exactly as the original
 * argus/web/static/index.html did:
 *
 *   connect  POST /api/connect {target, force_explore}, then poll GET /api/progress every 400 ms
 *   refresh  GET /api/status, and when connected GET /api/schema, /api/graph, /api/knowledge
 *   drift    GET /api/drift (refreshes everything when the schema changed)
 *   ask      POST /api/ask {question, max_tables}, then GET /api/knowledge
 *   explain  GET /api/relationship?key=…
 *   forget   POST /api/forget?database_id=…  (served by the backend; the original page never called it)
 */
import { useCallback, useEffect, useRef, useState } from 'react'

import { createClient } from '@/lib/http'
import type {
  Answer,
  ArgusStatus,
  DriftReport,
  Graph,
  Job,
  Knowledge,
  RelationshipExplanation,
  Snapshot,
} from '@/lib/types'

export const argusApi = createClient('/api')

const POLL_MS = 400

export type DriftState = { report: DriftReport } | { error: string } | null

export function useArgus() {
  const [status, setStatus] = useState<ArgusStatus | null>(null)
  const [statusError, setStatusError] = useState<string | null>(null)
  const [schema, setSchema] = useState<Snapshot | null>(null)
  const [graph, setGraph] = useState<Graph | null>(null)
  const [knowledge, setKnowledge] = useState<Knowledge | null>(null)
  const [job, setJob] = useState<Pick<Job, 'message' | 'error' | 'fraction'>>({ message: '', error: null, fraction: 0 })
  const [connecting, setConnecting] = useState(false)
  const [drift, setDrift] = useState<DriftState>(null)

  const timer = useRef<number | undefined>(undefined)
  const alive = useRef(true)
  useEffect(() => {
    alive.current = true
    return () => {
      alive.current = false
      window.clearTimeout(timer.current)
    }
  }, [])

  const refresh = useCallback(async () => {
    const st = await argusApi.get<ArgusStatus>('/status')
    if (!alive.current) return st
    setStatus(st)
    setStatusError(null)
    if (!st.connected) return st
    const sc = await argusApi.get<Snapshot>('/schema')
    const gr = await argusApi.get<Graph>('/graph')
    const kn = await argusApi.get<Knowledge>('/knowledge')
    if (!alive.current) return st
    setSchema(sc)
    setGraph(gr)
    setKnowledge(kn)
    return st
  }, [])

  /** Polls the running job until it ends; resolves with the final job. */
  const poll = useCallback((): Promise<Job> => {
    return new Promise((resolve, reject) => {
      const tick = async () => {
        try {
          const j = await argusApi.get<Job>('/progress')
          if (!alive.current) return
          setJob({ message: j.message, error: j.error, fraction: j.fraction || 0 })
          if (j.running) {
            timer.current = window.setTimeout(tick, POLL_MS)
            return
          }
          setConnecting(false)
          if (!j.error) await refresh()
          resolve(j)
        } catch (e) {
          if (!alive.current) return
          setJob((prev) => ({ ...prev, error: (e as Error).message }))
          setConnecting(false)
          reject(e)
        }
      }
      tick()
    })
  }, [refresh])

  const connect = useCallback(
    async (target: string, forceExplore: boolean): Promise<Job> => {
      setConnecting(true)
      try {
        await argusApi.post('/connect', { target, force_explore: forceExplore })
      } catch (e) {
        setJob((prev) => ({ ...prev, error: (e as Error).message, message: (e as Error).message }))
        setConnecting(false)
        throw e
      }
      return poll()
    },
    [poll],
  )

  const checkDrift = useCallback(async (): Promise<DriftReport> => {
    try {
      const d = await argusApi.get<DriftReport>('/drift')
      setDrift({ report: d })
      if (d.changed) await refresh()
      return d
    } catch (e) {
      setDrift({ error: (e as Error).message })
      throw e
    }
  }, [refresh])

  const ask = useCallback(async (question: string, maxTables: number): Promise<Answer> => {
    const a = await argusApi.post<Answer>('/ask', { question, max_tables: maxTables })
    // The learning loop moved confidences: re-read memory, as the original did.
    argusApi
      .get<Knowledge>('/knowledge')
      .then((k) => alive.current && setKnowledge(k))
      .catch(() => {})
    return a
  }, [])

  const explain = useCallback(
    (key: string) => argusApi.get<RelationshipExplanation>(`/relationship?key=${encodeURIComponent(key)}`),
    [],
  )

  const forget = useCallback(
    async (databaseId: string) => {
      await argusApi.post(`/forget?database_id=${encodeURIComponent(databaseId)}`)
      setSchema(null)
      setGraph(null)
      setKnowledge(null)
      setDrift(null)
      await refresh()
    },
    [refresh],
  )

  // Boot: read the status (and everything else if a database is already connected). If an
  // exploration is still running from before a reload, follow it instead of leaving it silent.
  useEffect(() => {
    refresh()
      .then((st) => {
        if (st?.job?.running) {
          setConnecting(true)
          poll().catch(() => {})
        }
      })
      .catch((e) => alive.current && setStatusError((e as Error).message))
  }, [refresh, poll])

  return {
    status,
    statusError,
    schema,
    graph,
    knowledge,
    setKnowledge,
    job,
    connecting,
    drift,
    connected: !!status?.connected,
    refresh,
    connect,
    checkDrift,
    ask,
    explain,
    forget,
  }
}

export type ArgusSession = ReturnType<typeof useArgus>
