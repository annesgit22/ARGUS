/**
 * Memory: every hypothesis with its status, confidence and confirmation count (filterable by kind
 * and status), and the query history.
 */
import { HugeiconsIcon } from '@hugeicons/react'
import { Delete02Icon, Layers01Icon } from '@hugeicons/core-free-icons'
import { useMemo, useState } from 'react'

import {
  GlassDialog,
  GlassDialogClose,
  GlassDialogContent,
  GlassDialogDescription,
  GlassDialogFooter,
  GlassDialogTitle,
  GlassDialogTrigger,
} from '@/components/liquid-glass/glass-dialog'
import { GlassSelect } from '@/components/liquid-glass/glass-select'
import { toast } from '@/components/liquid-glass/glass-toast'
import { num, shortTimestamp } from '@/lib/format'
import { AeroButton } from '@/ui/AeroButton'
import { StatGrid, StatTile } from '@/ui/glass'
import { ConfidenceBar, EmptyState, Panel, Pill, TableFrame, type Tone } from '@/ui/primitives'

import type { ArgusSession } from '../useArgus'

const ALL = '__all__'
const STATUS_TONE: Record<string, Tone> = { confirmed: 'good', proposed: 'info', refuted: 'bad', stale: 'warn' }

export function MemoryView({ session }: { session: ArgusSession; active: boolean }) {
  const k = session.knowledge
  const [kind, setKind] = useState<string>(ALL)
  const [status, setStatus] = useState<string>(ALL)

  const kinds = useMemo(() => [...new Set((k?.hypotheses ?? []).map((h) => h.kind))].sort(), [k])
  const statuses = useMemo(() => [...new Set((k?.hypotheses ?? []).map((h) => h.status))].sort(), [k])
  // A filter whose value disappeared from the new data falls back to "all", as the original did.
  const kindF = kinds.includes(kind) ? kind : ALL
  const statusF = statuses.includes(status) ? status : ALL

  const rows = useMemo(
    () =>
      (k?.hypotheses ?? []).filter(
        (h) => (kindF === ALL || h.kind === kindF) && (statusF === ALL || h.status === statusF),
      ),
    [k, kindF, statusF],
  )

  if (!k) {
    return (
      <Panel className="view-in">
        <EmptyState icon={<HugeiconsIcon icon={Layers01Icon} />} title="No memory yet">
          Everything ARGUS learns about a database is kept as testable hypotheses. Connect to one to see them.
        </EmptyState>
      </Panel>
    )
  }

  const st = k.stats || ({} as typeof k.stats)
  const by = st.by_status || {}

  return (
    <div className="view-in space-y-5">
      <StatGrid>
        <StatTile label="Hypotheses" value={num(st.total_hypotheses ?? 0)} />
        <StatTile label="Confirmed" value={num(by.confirmed ?? 0)} tone="good" />
        <StatTile label="Proposed" value={num(by.proposed ?? 0)} tone="info" />
        <StatTile label="Stale" value={num(by.stale ?? 0)} tone="warn" />
        <StatTile label="Refuted" value={num(by.refuted ?? 0)} tone="bad" />
        <StatTile label="Explorations" value={num(st.exploration_count ?? 0)} />
        <StatTile label="Queries run" value={num(st.queries_run ?? 0)} />
        <StatTile
          label="Success rate"
          value={st.success_rate == null ? '—' : `${(100 * st.success_rate).toFixed(0)}%`}
        />
      </StatGrid>

      <Panel
        title="Hypotheses"
        actions={<span className="text-[12px] text-ink-faint">{rows.length} shown</span>}
      >
        <div className="mb-4 flex flex-wrap items-end gap-3">
          <GlassSelect
            label={<span className="px-1 text-[11.5px] font-semibold tracking-[0.08em] text-ink-faint uppercase">Kind</span>}
            value={kindF}
            onValueChange={(v) => setKind(v ?? ALL)}
            options={[{ value: ALL, label: 'All kinds' }, ...kinds.map((v) => ({ value: v, label: v }))]}
            className="w-full sm:w-60"
          />
          <GlassSelect
            label={<span className="px-1 text-[11.5px] font-semibold tracking-[0.08em] text-ink-faint uppercase">Status</span>}
            value={statusF}
            onValueChange={(v) => setStatus(v ?? ALL)}
            options={[{ value: ALL, label: 'All statuses' }, ...statuses.map((v) => ({ value: v, label: v }))]}
            className="w-full sm:w-60"
          />
        </div>
        <TableFrame>
          <table className="data-table">
            <thead>
              <tr>
                <th>Subject</th>
                <th>Kind</th>
                <th>Status</th>
                <th>Confidence</th>
                <th>+/-</th>
                <th>Evidence</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((h, i) => (
                <tr key={h.id ?? i}>
                  <td className="font-mono text-[12px] break-all">{h.subject}</td>
                  <td className="text-ink-faint">{h.kind}</td>
                  <td>
                    <Pill tone={STATUS_TONE[h.status] ?? 'neutral'}>{h.status}</Pill>
                  </td>
                  <td className="whitespace-nowrap">
                    <ConfidenceBar value={h.confidence} />
                  </td>
                  <td className="font-mono text-[12px] text-ink-faint">
                    {h.confirmations}/{h.refutations}
                  </td>
                  <td className="max-w-[400px] text-[12px] text-ink-faint">{(h.evidence || []).join(' ')}</td>
                </tr>
              ))}
              {rows.length === 0 && (
                <tr>
                  <td colSpan={6} className="text-ink-faint">
                    Nothing matches.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </TableFrame>
      </Panel>

      <Panel title="Query history">
        <TableFrame maxHeight={300}>
          <table className="data-table">
            <thead>
              <tr>
                <th>Question</th>
                <th>Result</th>
                <th>SQL</th>
                <th>When</th>
              </tr>
            </thead>
            <tbody>
              {(k.recent_queries || []).map((q) => (
                <tr key={q.id}>
                  <td>{q.question}</td>
                  <td className="whitespace-nowrap">
                    {q.succeeded ? <Pill tone="good">ok</Pill> : <Pill tone="bad">failed</Pill>}{' '}
                    {q.attempts > 1 && <Pill tone="warn">{q.attempts} tries</Pill>}
                  </td>
                  <td className="max-w-[340px] font-mono text-[12px] break-words text-ink-faint">
                    {(q.sql || '—').slice(0, 130)}
                  </td>
                  <td className="font-mono text-[12px] whitespace-nowrap text-ink-faint">
                    {shortTimestamp(q.created_at)}
                  </td>
                </tr>
              ))}
              {(k.recent_queries || []).length === 0 && (
                <tr>
                  <td colSpan={4} className="text-ink-faint">
                    No queries yet.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </TableFrame>
      </Panel>

      <Panel
        title="Stored knowledge"
        subtitle={
          <>
            Memory for <span className="font-mono">{k.database_id}</span> is kept between sessions, so the next
            connection skips exploration. Forgetting it removes its hypotheses, fingerprints and query history.
          </>
        }
        actions={
          <GlassDialog>
            <GlassDialogTrigger asChild>
              <AeroButton variant="secondary" size="md" icon={<HugeiconsIcon icon={Delete02Icon} />}>
                Forget database
              </AeroButton>
            </GlassDialogTrigger>
            <GlassDialogContent>
              <GlassDialogTitle>Forget everything ARGUS learned about “{k.database_id}”?</GlassDialogTitle>
              <GlassDialogDescription>
                Its hypotheses, fingerprints and query history are deleted and the connection is closed. The database
                itself is not touched; the next connection explores it from scratch.
              </GlassDialogDescription>
              <GlassDialogFooter>
                <GlassDialogClose>Cancel</GlassDialogClose>
                <GlassDialogClose
                  variant="solid"
                  action={async () => {
                    try {
                      await session.forget(k.database_id)
                      toast.success('Memory forgotten', { description: k.database_id })
                    } catch (e) {
                      toast.error('Could not forget the database', { description: (e as Error).message })
                    }
                  }}
                >
                  Forget
                </GlassDialogClose>
              </GlassDialogFooter>
            </GlassDialogContent>
          </GlassDialog>
        }
      />
    </div>
  )
}
