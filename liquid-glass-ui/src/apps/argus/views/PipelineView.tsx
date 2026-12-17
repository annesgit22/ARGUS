/**
 * Pipeline: the agent graph (drift_check → retrieve → generate → reflect) and the latest drift
 * check, run from "Check drift" in the connection bar.
 */
import { HugeiconsIcon } from '@hugeicons/react'
import { ArrowRight01Icon, Radar01Icon, WorkflowSquare03Icon } from '@hugeicons/core-free-icons'
import { Fragment } from 'react'

import type { DriftReport } from '@/lib/types'
import { EmptyState, Mono, Notice, Panel, Pill, TableFrame } from '@/ui/primitives'

import type { ArgusSession } from '../useArgus'

export function PipelineView({ session }: { session: ArgusSession; active: boolean }) {
  const p = session.knowledge?.pipeline
  const mode = session.knowledge?.drift_mode ?? session.status?.drift_mode

  return (
    <div className="view-in space-y-5">
      <Panel
        title="Agent pipeline"
        subtitle={
          mode ? (
            <>
              Drift detection: <Pill tone={mode.mode === 'live' ? 'good' : 'info'}>{mode.mode}</Pill>{' '}
              {mode.reason && <span className="text-ink-faint">{mode.reason}</span>}
            </>
          ) : undefined
        }
      >
        {!p ? (
          <EmptyState icon={<HugeiconsIcon icon={WorkflowSquare03Icon} />} title="No pipeline yet">
            The agent graph appears once a database is connected.
          </EmptyState>
        ) : (
          <>
            <ol className="m-0 mb-4 flex list-none flex-wrap items-center gap-2 p-0" aria-label="Pipeline nodes">
              {p.nodes.map((n, i) => (
                <Fragment key={n}>
                  <li className="rounded-full border border-info/25 bg-info-soft px-3.5 py-1.5 font-mono text-[13px] text-info">
                    {n}
                  </li>
                  {i < p.nodes.length - 1 && (
                    <li aria-hidden className="text-ink-faint [&_svg]:size-4">
                      <HugeiconsIcon icon={ArrowRight01Icon} />
                    </li>
                  )}
                </Fragment>
              ))}
            </ol>
            <TableFrame>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>From</th>
                    <th>To</th>
                    <th>Condition</th>
                  </tr>
                </thead>
                <tbody>
                  {p.edges.map((e, i) => (
                    <tr key={i}>
                      <td className="font-mono text-[12px]">{e.source}</td>
                      <td className="font-mono text-[12px]">{e.target}</td>
                      <td className="text-ink-faint">{e.condition ? e.condition : 'always'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </TableFrame>
          </>
        )}
      </Panel>

      <Panel title="Latest drift check">
        {session.drift === null && (
          <EmptyState icon={<HugeiconsIcon icon={Radar01Icon} />} title="No drift check yet">
            Press “Check drift” above.
          </EmptyState>
        )}
        {session.drift && 'error' in session.drift && <Notice tone="error">{session.drift.error}</Notice>}
        {session.drift && 'report' in session.drift && <DriftDetails d={session.drift.report} />}
      </Panel>
    </div>
  )
}

function DriftDetails({ d }: { d: DriftReport }) {
  const list = (label: string, items: string[]) =>
    items.length > 0 && (
      <p className="m-0">
        <b>{label}</b> <Mono>{items.join(', ')}</Mono>
      </p>
    )
  return (
    <div className="view-in space-y-3 text-[13.5px]">
      <Notice tone={d.changed ? 'error' : 'success'}>{d.summary}</Notice>
      <p className="m-0 font-mono text-[12px] break-all text-ink-faint">
        {d.previous_fingerprint || '—'} → {d.current_fingerprint || '—'}
      </p>
      {list('Added tables:', d.added_tables)}
      {list('Dropped tables:', d.dropped_tables)}
      {list('Added columns:', d.added_columns)}
      {list('Dropped columns:', d.dropped_columns)}
      {d.changed_columns.length > 0 && (
        <div>
          <b>Altered:</b>
          <ul className="mt-1 mb-0 list-disc ps-5 font-mono text-[12px]">
            {d.changed_columns.map((c, i) => (
              <li key={i}>
                {c.table}
                {c.column ? `.${c.column}` : ''} — {c.change}
              </li>
            ))}
          </ul>
        </div>
      )}
      {d.invalidated_hypotheses.length > 0 && (
        <p className="m-0 text-ink-faint">{d.invalidated_hypotheses.length} hypothesis/hypotheses marked stale.</p>
      )}
    </div>
  )
}
