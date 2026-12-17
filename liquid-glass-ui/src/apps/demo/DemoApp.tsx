/**
 * The ARGUS demo UI, rebuilt on Liquid Glass. Same backend (demo/backend.py), same three modules —
 * Explorer, Schema Graph, Drift Detection — with the connection, recent databases, live monitor
 * and theme switch of the original.
 */
import { HugeiconsIcon } from '@hugeicons/react'
import {
  ChartRelationshipIcon,
  DashboardSquare01Icon,
  DatabaseIcon,
  Radar01Icon,
  Refresh01Icon,
} from '@hugeicons/core-free-icons'
import { Field, FieldLabel } from '@ui-sdk/react/field'
import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'

import { GlassTabs } from '@/components/liquid-glass'
import { GlassInput, GlassInputError } from '@/components/liquid-glass/glass-input'
import { GlassToaster, toast } from '@/components/liquid-glass/glass-toast'
import { shortDbLabel } from '@/lib/format'
import type { TableDetail } from '@/lib/types'
import { useHashView } from '@/lib/useHashView'
import { AeroButton } from '@/ui/AeroButton'
import { ThemeToggle } from '@/ui/glass'
import { Dot, ProgressBar, cx } from '@/ui/primitives'

import { useDemo } from './useDemo'
import { DriftView } from './views/DriftView'
import { ExplorerView } from './views/ExplorerView'
import { GraphView } from './views/GraphView'

const VIEWS = ['explorer', 'graph', 'drift'] as const
type View = (typeof VIEWS)[number]

const TITLES: Record<View, string> = { explorer: 'Database Explorer', graph: 'Schema Graph', drift: 'Drift Detection' }

const TAB_OPTIONS = [
  { value: 'explorer', label: 'Explorer', icon: <HugeiconsIcon icon={DashboardSquare01Icon} /> },
  { value: 'graph', label: 'Schema Graph', icon: <HugeiconsIcon icon={ChartRelationshipIcon} /> },
  { value: 'drift', label: 'Drift Detection', icon: <HugeiconsIcon icon={Radar01Icon} /> },
] as const

export type DetailState = { name: string; loading: true } | { name: string; data: TableDetail } | { name: string; error: string } | null

export function DemoApp() {
  const session = useDemo()
  const { conn, connected, connecting, fraction, schema, graph, known, currentUrl } = session
  const [view, setView] = useHashView(VIEWS)
  const [target, setTarget] = useState('')
  const [detail, setDetail] = useState<DetailState>(null)
  const detailReq = useRef(0)

  // Pre-populate the field with the database the server is already on.
  useEffect(() => {
    if (session.initialTarget) setTarget((t) => t || session.initialTarget || '')
  }, [session.initialTarget])

  const loadTableDetail = useCallback(
    async (name: string) => {
      const req = ++detailReq.current
      setDetail({ name, loading: true })
      try {
        const data = await session.table(name)
        if (req === detailReq.current) setDetail({ name, data })
      } catch (e) {
        if (req === detailReq.current) setDetail({ name, error: (e as Error).message })
      }
    },
    [session],
  )

  async function onConnect(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const value = target.trim()
    if (!value || connecting) return
    try {
      const j = await session.connect(value)
      if (j.error) toast.error('Exploration failed', { description: j.error })
      else toast.success('Connected', { description: shortDbLabel(value) })
    } catch (e) {
      toast.error('Could not connect', { description: (e as Error).message })
    }
  }

  const relCount = (graph?.edges || []).length + (graph?.self_references || []).length
  const meta = connected ? `${schema?.tables.length ?? 0} tables · ${relCount} relationships` : ''

  return (
    <div className="min-h-dvh lg:grid lg:h-dvh lg:grid-cols-[288px_minmax(0,1fr)]">
      <div className="aura" aria-hidden />

      {/* --------------------------------------------------------- sidebar */}
      <aside className="flex flex-col gap-5 border-b border-line bg-surface-strong/75 p-5 lg:min-h-0 lg:overflow-y-auto lg:border-r lg:border-b-0">
        <div className="flex items-center justify-between gap-3">
          <div>
            <div className="text-[20px] font-bold tracking-[0.2em]">
              ARG<span className="text-accent">U</span>S
            </div>
            <div className="text-[11.5px] tracking-[0.08em] text-ink-faint uppercase">Schema Intelligence</div>
          </div>
          <div className="lg:hidden">
            <ThemeToggle size="sm" />
          </div>
        </div>

        <div className="flex items-start gap-3 rounded-2xl border border-line bg-surface p-3" aria-live="polite">
          <span className="mt-1.5">
            <Dot state={conn.state} />
          </span>
          <div className="min-w-0">
            <div className="truncate text-[13px] font-semibold" title={conn.label}>
              {conn.label}
            </div>
            {conn.detail && (
              <div className="truncate font-mono text-[11.5px] text-ink-faint" title={conn.detail}>
                {conn.detail}
              </div>
            )}
          </div>
        </div>

        <form onSubmit={onConnect} className="flex flex-col gap-3">
          <Field name="target" className="relative">
            <FieldLabel className="mb-1.5 block px-1 text-[11.5px] font-semibold tracking-[0.08em] text-ink-faint uppercase">
              Database
            </FieldLabel>
            <GlassInput
              size="lg"
              required
              pattern=".*\S.*"
              spellCheck={false}
              autoComplete="off"
              placeholder="path/to/db.sqlite or postgresql://user:pw@host/db"
              clearLabel="Clear database target"
              start={<HugeiconsIcon icon={DatabaseIcon} />}
              value={target}
              onValueChange={(v) => setTarget(v)}
              className="w-full"
              inputClassName="font-mono text-[13px]!"
            />
            <div className="absolute inset-x-0 top-full z-10 mt-2">
              <GlassInputError match="valueMissing">Enter a database path or URL.</GlassInputError>
              <GlassInputError match="patternMismatch">Enter a database path or URL.</GlassInputError>
            </div>
          </Field>

          {known.length > 0 && (
            <div>
              <div className="mb-1.5 px-1 text-[11.5px] font-semibold tracking-[0.08em] text-ink-faint uppercase">
                Recent
              </div>
              <ul className="m-0 list-none space-y-1 p-0">
                {known.slice(0, 6).map((db) => {
                  const label = db.url ? shortDbLabel(db.url) : (db.database_id || '').slice(0, 30)
                  const active = !!db.url && db.url === currentUrl
                  return (
                    <li key={db.database_id}>
                      <button
                        type="button"
                        title={db.url || ''}
                        onClick={() => db.url && setTarget(db.url)}
                        className={cx(
                          'flex w-full items-center gap-2 rounded-xl px-2.5 py-1.5 text-left text-[12.5px] transition-colors hover:bg-accent-soft',
                          active && 'font-semibold',
                        )}
                      >
                        <span
                          aria-hidden
                          className={cx('size-1.5 shrink-0 rounded-full', active ? 'bg-good' : 'bg-ink-faint/40')}
                        />
                        <span className="truncate font-mono">{label}</span>
                      </button>
                    </li>
                  )
                })}
              </ul>
            </div>
          )}

          <AeroButton type="submit" size="lg" variant="primary" className="w-full" disabled={connecting} pending={connecting}>
            {connecting ? 'Exploring…' : session.hasConnectedOnce ? 'Re-explore' : 'Connect & Explore'}
          </AeroButton>
          {fraction > 0 && fraction < 1 && <ProgressBar fraction={fraction} />}
        </form>
      </aside>

      {/* ------------------------------------------------------------ main */}
      <div className="flex min-w-0 flex-col lg:min-h-0">
        <header className="flex flex-wrap items-center gap-x-4 gap-y-3 border-b border-line bg-surface-strong/60 px-4 py-3 sm:px-6">
          <div className="min-w-0">
            <h1 className="m-0 text-[17px] font-semibold">{TITLES[view]}</h1>
            {meta && <div className="font-mono text-[11.5px] text-ink-faint">{meta}</div>}
          </div>
          <nav className="scroll-fade order-last w-full overflow-x-auto md:order-none md:ms-auto md:w-auto" aria-label="Views">
            <GlassTabs highlightClassName="aero-pill" aria-label="Views" size="md" value={view} onValueChange={(v) => setView(v as View)} options={TAB_OPTIONS} />
          </nav>
          <div className="ms-auto flex items-center gap-2 md:ms-0">
            {view === 'explorer' && (
              <AeroButton
                size="md"
                variant="secondary"
                icon={<HugeiconsIcon icon={Refresh01Icon} />}
                disabled={!connected || !detail}
                onClick={() => detail && loadTableDetail(detail.name)}
              >
                Refresh
              </AeroButton>
            )}
            <span className="hidden lg:inline-flex">
              <ThemeToggle size="md" />
            </span>
          </div>
        </header>

        <main className="min-h-0 flex-1 p-4 sm:p-6 lg:overflow-hidden">
          <div hidden={view !== 'explorer'} className="h-full">
            <ExplorerView session={session} detail={detail} onSelect={loadTableDetail} />
          </div>
          <div hidden={view !== 'graph'} className="h-full">
            <GraphView
              session={session}
              active={view === 'graph'}
              onOpenTable={(name) => {
                loadTableDetail(name)
                setView('explorer')
              }}
            />
          </div>
          <div hidden={view !== 'drift'} className="h-full">
            <DriftView session={session} />
          </div>
        </main>
      </div>

      <GlassToaster aria-label="Notifications" />
    </div>
  )
}
