/**
 * Drift Detection: live monitor (SSE), manual drift check, SQLite-only simulation, event log,
 * and the latest report (fingerprints, summary, diff).
 */
import { HugeiconsIcon } from '@hugeicons/react'
import { Radar01Icon } from '@hugeicons/core-free-icons'
import { useEffect, useState, type ReactNode } from 'react'

import { toast } from '@/components/liquid-glass/glass-toast'
import { clock, isSqlite } from '@/lib/format'
import { AeroButton } from '@/ui/AeroButton'
import type { DriftReport } from '@/lib/types'
import { EmptyState, SectionTitle, cx } from '@/ui/primitives'

import type { DemoSession, LogEntry } from '../useDemo'

type SimState = 'idle' | 'applying' | 'applied' | 'refreshed'

export function DriftView({ session }: { session: DemoSession }) {
  const { connected, currentUrl, drift, driftNotice, log, monitor } = session
  const [checking, setChecking] = useState(false)
  const [sim, setSim] = useState<SimState>('idle')

  useEffect(() => {
    if (session.schemaRefreshes > 0) setSim((s) => (s === 'applied' ? 'refreshed' : s))
  }, [session.schemaRefreshes])

  async function check() {
    if (!connected) return
    setChecking(true)
    try {
      await session.runDriftCheck()
    } catch (e) {
      toast.error('Drift check failed', { description: (e as Error).message })
    } finally {
      setChecking(false)
    }
  }

  async function simulate() {
    if (!connected) return
    setSim('applying')
    try {
      const r = await session.simulate()
      setSim('applied')
      if (r.applied?.length) toast.info('Schema changed', { description: r.applied.join(' · ') })
      await check()
    } catch {
      setSim('idle')
    }
  }

  const simLabel = {
    idle: 'Simulate Schema Change',
    applying: 'Applying changes…',
    applied: '✓ Applied — Explorer refreshing…',
    refreshed: '✓ Schema Refreshed',
  }[sim]

  const badge = {
    trigger: 'text-good bg-good-soft',
    polling: 'text-info bg-info-soft',
    inactive: 'text-ink-faint bg-surface-strong',
  }[monitor.state]

  return (
    <div className="view-in scroll-fade h-full space-y-5 overflow-y-auto">
      <section className="panel flex flex-wrap items-center gap-3 px-5 py-4">
        <h2 className="m-0 text-[17px] font-semibold">Schema Drift Detection</h2>
        <span className={cx('inline-flex items-center gap-2 rounded-full border border-line px-3 py-1 text-[12px] font-medium', badge)} aria-live="polite">
          <span aria-hidden className={cx('size-2 rounded-full bg-current', monitor.state !== 'inactive' ? 'pulse-dot' : 'opacity-50')} />
          {monitor.label}
        </span>
        <div className="ms-auto flex flex-wrap gap-2">
          <AeroButton
            size="md"
            variant="secondary"
            pending={sim === 'applying'}
            disabled={!connected || !isSqlite(currentUrl) || sim === 'applying'}
            title={connected && !isSqlite(currentUrl) ? 'Drift simulation only works on SQLite databases.' : undefined}
            onClick={simulate}
          >
            {simLabel}
          </AeroButton>
          <AeroButton
            size="md"
            variant="primary"
            disabled={!connected || checking}
            pending={checking}
            icon={<HugeiconsIcon icon={Radar01Icon} />}
            onClick={check}
          >
            {checking ? 'Checking…' : 'Run Drift Check'}
          </AeroButton>
        </div>
      </section>

      {log.length > 0 && <EventLog log={log} />}

      {driftNotice ? (
        <section className="panel">
          <EmptyState title={<span className="text-bad">Simulation not available</span>}>{driftNotice}</EmptyState>
        </section>
      ) : drift ? (
        <DriftReportView d={drift} />
      ) : (
        <section className="panel">
          <EmptyState icon={<HugeiconsIcon icon={Radar01Icon} />} title="Connect to enable drift detection">
            ARGUS watches for DDL changes and compares structural fingerprints without reading data
          </EmptyState>
        </section>
      )}
    </div>
  )
}

const EVENT_STYLE: Record<LogEntry['type'], { label: string; cls: string }> = {
  drift: { label: 'DRIFT', cls: 'text-bad bg-bad-soft' },
  clean: { label: 'CLEAN', cls: 'text-good bg-good-soft' },
  monitor: { label: 'SYS', cls: 'text-info bg-info-soft' },
  ddl: { label: 'DDL', cls: 'text-warn bg-warn-soft' },
}

function EventLog({ log }: { log: LogEntry[] }) {
  return (
    <section className="panel px-5 py-4" aria-label="Live event log">
      <SectionTitle className="mb-3">Live Event Log</SectionTitle>
      <ol className="scroll-fade m-0 max-h-56 list-none space-y-1 overflow-y-auto p-0" aria-live="polite">
        {log.map((e) => (
          <li key={e.id} className="flex items-start gap-3 rounded-xl px-2 py-1 text-[12.5px] hover:bg-accent-soft">
            <span className="shrink-0 font-mono text-[11px] text-ink-faint">{e.time}</span>
            <span className={cx('shrink-0 rounded-md px-1.5 font-mono text-[10px] leading-[18px] font-semibold', EVENT_STYLE[e.type].cls)}>
              {EVENT_STYLE[e.type].label}
            </span>
            <span className="min-w-0 break-words">{e.msg}</span>
          </li>
        ))}
      </ol>
    </section>
  )
}

function DriftReportView({ d }: { d: DriftReport }) {
  type Group = { key: string; title: string; sym: '+' | '−' | '~'; items: { name: string; detail?: string }[] }
  const groups: Group[] = []
  if (d.changed) {
    if (d.added_tables.length) groups.push({ key: 'at', title: 'Added tables', sym: '+', items: d.added_tables.map((name) => ({ name })) })
    if (d.dropped_tables.length) groups.push({ key: 'dt', title: 'Dropped tables', sym: '−', items: d.dropped_tables.map((name) => ({ name })) })
    if (d.added_columns.length) groups.push({ key: 'ac', title: 'Added columns', sym: '+', items: d.added_columns.map((name) => ({ name })) })
    if (d.dropped_columns.length) groups.push({ key: 'dc', title: 'Dropped columns', sym: '−', items: d.dropped_columns.map((name) => ({ name })) })
    if (d.changed_columns.length)
      groups.push({
        key: 'cc',
        title: 'Altered columns',
        sym: '~',
        items: d.changed_columns.map((c) => ({ name: `${c.table}${c.column ? '.' + c.column : ''}`, detail: c.change })),
      })
  }
  const symCls = { '+': 'text-good bg-good-soft', '−': 'text-bad bg-bad-soft', '~': 'text-warn bg-warn-soft' }

  return (
    <div className="view-in space-y-5">
      <div className="grid gap-4 md:grid-cols-2">
        <FpCard label="Previous Fingerprint" value={d.previous_fingerprint || '(none on record)'}>
          {!d.previous_fingerprint && <span className="text-warn">First exploration — no baseline to compare</span>}
        </FpCard>
        <FpCard label="Current Fingerprint" value={d.current_fingerprint || '—'}>
          Checked at {clock(d.checked_at)}
        </FpCard>
      </div>

      <section className="panel px-5 py-4">
        {d.changed ? (
          <>
            <div className="text-[15px] font-semibold text-bad">⟁ Schema drift detected</div>
            <div className="mt-1 text-[13px] text-ink-muted">{d.summary}</div>
          </>
        ) : (
          <>
            <div className="text-[15px] font-semibold text-good">✓ No drift detected</div>
            <div className="mt-1 text-[13px] text-ink-muted">The schema fingerprint matches the last known state.</div>
          </>
        )}
      </section>

      {groups.length > 0 && (
        <div className="grid gap-4 md:grid-cols-2">
          {groups.map((grp) => (
            <section key={grp.key} className="panel px-5 py-4">
              <div className="mb-2 flex items-center gap-2 text-[13px] font-semibold">
                <span className={cx('rounded-md px-1.5 font-mono text-[11px]', symCls[grp.sym])}>
                  {grp.sym}
                  {grp.items.length}
                </span>
                {grp.title}
              </div>
              <ul className="m-0 list-none space-y-1 p-0">
                {grp.items.map((it, i) => (
                  <li key={i} className="flex items-baseline gap-2 font-mono text-[12.5px]">
                    <span className="w-3 text-center font-bold">{grp.sym}</span>
                    <span className="break-all">{it.name}</span>
                    {it.detail && <span className="text-[11.5px] text-ink-faint">{it.detail}</span>}
                  </li>
                ))}
              </ul>
            </section>
          ))}
        </div>
      )}

      {d.changed && d.invalidated_hypotheses?.length > 0 && (
        <div className="rounded-2xl border border-warn/30 bg-warn-soft px-4 py-3 text-[13px] text-warn">
          ⚠ {d.invalidated_hypotheses.length} hypothesis/hypotheses marked stale and queued for re-derivation
        </div>
      )}
    </div>
  )
}

function FpCard({ label, value, children }: { label: string; value: string; children?: ReactNode }) {
  return (
    <section className="panel px-5 py-4">
      <SectionTitle className="mb-2">{label}</SectionTitle>
      <div className="font-mono text-[12.5px] break-all">{value}</div>
      {children && <div className="mt-2 text-[11.5px] text-ink-faint">{children}</div>}
    </section>
  )
}
