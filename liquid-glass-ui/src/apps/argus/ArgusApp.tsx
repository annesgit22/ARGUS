/**
 * The main ARGUS UI, rebuilt on Liquid Glass. Same backend (argus/web/app.py), same five views
 * (Ask, Schema, Graph, Memory, Pipeline), same connect / re-explore / drift controls.
 */
import { HugeiconsIcon } from '@hugeicons/react'
import {
  AiBrain01Icon,
  ChartRelationshipIcon,
  DatabaseIcon,
  Layers01Icon,
  Radar01Icon,
  Table01Icon,
  WorkflowSquare03Icon,
} from '@hugeicons/core-free-icons'
import { Field, FieldLabel } from '@ui-sdk/react/field'
import { useState, type FormEvent } from 'react'

import { GlassTabs } from '@/components/liquid-glass'
import { Checkbox } from '@/components/liquid-glass/controls/Checkbox'
import { GlassInput, GlassInputError } from '@/components/liquid-glass/glass-input'
import { GlassToaster, toast } from '@/components/liquid-glass/glass-toast'
import { useHashView } from '@/lib/useHashView'
import { AeroButton } from '@/ui/AeroButton'
import { ThemeToggle } from '@/ui/glass'
import { Pill, ProgressBar, cx } from '@/ui/primitives'

import { useArgus } from './useArgus'
import { AskView } from './views/AskView'
import { GraphView } from './views/GraphView'
import { MemoryView } from './views/MemoryView'
import { PipelineView } from './views/PipelineView'
import { SchemaView } from './views/SchemaView'

const VIEWS = ['ask', 'schema', 'graph', 'memory', 'pipeline'] as const
type View = (typeof VIEWS)[number]

const TAB_OPTIONS = [
  { value: 'ask', label: 'Ask', icon: <HugeiconsIcon icon={AiBrain01Icon} /> },
  { value: 'schema', label: 'Schema', icon: <HugeiconsIcon icon={Table01Icon} /> },
  { value: 'graph', label: 'Graph', icon: <HugeiconsIcon icon={ChartRelationshipIcon} /> },
  { value: 'memory', label: 'Memory', icon: <HugeiconsIcon icon={Layers01Icon} /> },
  { value: 'pipeline', label: 'Pipeline', icon: <HugeiconsIcon icon={WorkflowSquare03Icon} /> },
] as const

export function ArgusApp() {
  const session = useArgus()
  const { status, statusError, job, connecting } = session
  const [view, setView] = useHashView(VIEWS)
  const [target, setTarget] = useState('')
  const [force, setForce] = useState(false)
  const [drifting, setDrifting] = useState(false)

  async function onConnect(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const value = target.trim()
    if (!value || connecting) return
    try {
      const j = await session.connect(value, force)
      if (j.error) toast.error('Exploration failed', { description: j.error })
      else toast.success(j.message || 'Ready', { description: value })
    } catch (e) {
      toast.error('Could not connect', { description: (e as Error).message })
    }
  }

  async function onDrift() {
    setDrifting(true)
    try {
      const d = await session.checkDrift()
      if (d.changed) toast.warning('Schema drift detected', { description: d.summary })
      else toast.success('No schema drift detected')
    } catch (e) {
      toast.error('Drift check failed', { description: (e as Error).message })
    } finally {
      setDrifting(false)
      setView('pipeline')
    }
  }

  const known = (status?.known_databases ?? []).filter((d) => d.url)

  return (
    <div className="min-h-dvh">
      <div className="aura" aria-hidden />

      {/* ---------------------------------------------------------- header */}
      <header className="sticky top-0 z-30 border-b border-line bg-surface-strong/80">
        <div className="mx-auto flex max-w-[1400px] flex-wrap items-center gap-x-4 gap-y-2 px-4 py-3 sm:px-6">
          <div className="flex min-w-0 items-baseline gap-3">
            <span className="text-[19px] font-bold tracking-[0.22em]">
              A<span className="text-accent">R</span>GUS
            </span>
            <span className="hidden truncate text-[12px] text-ink-faint md:inline">
              Agentic Self-Exploring Database Intelligence
            </span>
          </div>
          <div className="ms-auto flex min-w-0 flex-wrap items-center justify-end gap-2">
            <Pill tone={status?.connected ? 'good' : 'neutral'} title="Connected database">
              <HugeiconsIcon icon={DatabaseIcon} className="size-3" />
              {status?.connected ? `${status.database_id} · ${status.dialect}` : 'no database'}
            </Pill>
            <Pill tone={status?.llm_available ? 'good' : 'warn'} title="SQL generation">
              {status ? (status.llm_available ? status.llm_model : 'no API key — SQL generation off') : 'llm'}
            </Pill>
            <ThemeToggle size="sm" />
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-[1400px] px-4 pt-5 pb-16 sm:px-6">
        {/* ------------------------------------------------------ connect */}
        <section className="panel mb-5 px-4 pt-4 pb-3 sm:px-5" aria-label="Database connection">
          <form noValidate={false} onSubmit={onConnect} className="flex flex-col gap-3 lg:flex-row lg:items-end">
            <Field name="target" className="relative min-w-0 flex-1">
              <FieldLabel className="mb-1.5 block px-1 text-[11.5px] font-semibold tracking-[0.08em] text-ink-faint uppercase">
                Database
              </FieldLabel>
              <GlassInput
                size="lg"
                required
                pattern=".*\S.*"
                spellCheck={false}
                autoComplete="off"
                list="argus-known-dbs"
                placeholder="/path/to/database.sqlite  or  postgresql://user:pass@host/dbname"
                clearLabel="Clear database target"
                start={<HugeiconsIcon icon={DatabaseIcon} />}
                value={target}
                onValueChange={(v) => setTarget(v)}
                className="w-full"
                inputClassName="font-mono text-[13px]!"
              />
              <datalist id="argus-known-dbs">
                {known.map((d) => (
                  <option key={d.database_id} value={d.url ?? ''}>
                    {d.database_id}
                  </option>
                ))}
              </datalist>
              <div className="absolute inset-x-0 top-full z-10 mt-2">
                <GlassInputError match="valueMissing">Enter a database path or URL.</GlassInputError>
                <GlassInputError match="patternMismatch">Enter a database path or URL.</GlassInputError>
              </div>
            </Field>

            <div className="flex flex-wrap items-center gap-x-3 gap-y-2 lg:h-12">
              <Checkbox label="Re-explore" size="md" color="#22b866" checked={force} onChange={setForce} name="force_explore" />
              <AeroButton type="submit" size="lg" variant="primary" disabled={connecting} pending={connecting}>
                {connecting ? 'Exploring…' : 'Connect & Explore'}
              </AeroButton>
              <AeroButton
                type="button"
                size="lg"
                variant="success"
                icon={<HugeiconsIcon icon={Radar01Icon} />}
                disabled={drifting}
                pending={drifting}
                onClick={onDrift}
              >
                {drifting ? 'Checking…' : 'Check drift'}
              </AeroButton>
            </div>
          </form>

          <div className="mt-3 flex min-h-5 items-center gap-3">
            <span
              aria-live="polite"
              className={cx('min-w-0 flex-1 truncate font-mono text-[12px]', job.error ? 'text-bad' : 'text-ink-faint')}
              title={job.error || job.message}
            >
              {statusError ? `Server unreachable — ${statusError}` : job.error || job.message || ''}
            </span>
          </div>
          <ProgressBar fraction={job.fraction} className="mt-2" />
        </section>

        {/* --------------------------------------------------------- tabs */}
        <nav className="scroll-fade mb-5 overflow-x-auto pb-1" aria-label="Views">
          <GlassTabs
            highlightClassName="aero-pill"
            aria-label="Views"
            size="lg"
            value={view}
            onValueChange={(v) => setView(v as View)}
            options={TAB_OPTIONS}
          />
        </nav>

        <div hidden={view !== 'ask'}>
          <AskView session={session} active={view === 'ask'} />
        </div>
        <div hidden={view !== 'schema'}>
          <SchemaView session={session} active={view === 'schema'} />
        </div>
        <div hidden={view !== 'graph'}>
          <GraphView session={session} active={view === 'graph'} />
        </div>
        <div hidden={view !== 'memory'}>
          <MemoryView session={session} active={view === 'memory'} />
        </div>
        <div hidden={view !== 'pipeline'}>
          <PipelineView session={session} active={view === 'pipeline'} />
        </div>
      </main>

      <GlassToaster aria-label="Notifications" />
    </div>
  )
}
