/**
 * Explorer: the table list (searchable) and the selected table's profile — stats, columns with
 * null/distinct bars and example values, and its relationships with their evidence.
 */
import { HugeiconsIcon } from '@hugeicons/react'
import { Search01Icon, Table01Icon } from '@hugeicons/core-free-icons'
import { useMemo, useState } from 'react'

import { GlassInput } from '@/components/liquid-glass/glass-input'
import { fmtNum, shortType } from '@/lib/format'
import type { Relationship, TableDetail } from '@/lib/types'
import { EmptyState, Pill, SectionTitle, Spinner, cx } from '@/ui/primitives'

import type { DetailState } from '../DemoApp'
import type { DemoSession } from '../useDemo'

export function ExplorerView({
  session,
  detail,
  onSelect,
}: {
  session: DemoSession
  detail: DetailState
  onSelect: (name: string) => void
}) {
  const [query, setQuery] = useState('')
  const tables = session.schema?.tables ?? []
  const filtered = useMemo(() => {
    const q = query.toLowerCase()
    return q ? tables.filter((t) => t.name.toLowerCase().includes(q)) : tables
  }, [tables, query])

  return (
    <div className="view-in grid h-full gap-4 lg:grid-cols-[300px_minmax(0,1fr)]">
      {/* table list */}
      <section className="panel flex min-h-0 flex-col overflow-hidden" aria-label="Tables">
        <div className="flex items-center justify-between px-4 pt-4 pb-2">
          <SectionTitle>Tables</SectionTitle>
          <span className="font-mono text-[12px] text-ink-faint">{session.connected ? filtered.length : '—'}</span>
        </div>
        <div className="px-4 pb-3">
          <GlassInput
            size="md"
            type="search"
            aria-label="Search tables"
            placeholder="Search tables…"
            clearLabel="Clear search"
            start={<HugeiconsIcon icon={Search01Icon} />}
            value={query}
            onValueChange={(v) => setQuery(v)}
            className="w-full"
          />
        </div>
        <ul className="scroll-fade m-0 max-h-[50vh] min-h-0 flex-1 list-none overflow-y-auto px-2 pb-3 lg:max-h-none">
          {!session.connected && (
            <li>
              <EmptyState title="Connect to a database first" className="py-8" />
            </li>
          )}
          {session.connected && filtered.length === 0 && (
            <li>
              <EmptyState title="No tables found" className="py-8" />
            </li>
          )}
          {session.connected &&
            filtered.map((t) => {
              const selected = detail?.name === t.name
              return (
                <li key={t.name}>
                  <button
                    type="button"
                    aria-current={selected || undefined}
                    onClick={() => onSelect(t.name)}
                    className={cx(
                      'flex w-full items-center justify-between gap-3 rounded-xl px-3 py-2 text-left text-[13px] transition-colors',
                      selected ? 'aero-pill' : 'border border-transparent hover:bg-accent-soft',
                    )}
                  >
                    <span className="truncate font-medium">{t.name}</span>
                    <span className={cx('font-mono text-[11.5px]', selected ? 'opacity-80' : 'text-ink-faint')}>
                      {fmtNum(t.row_count)}
                    </span>
                  </button>
                </li>
              )
            })}
        </ul>
      </section>

      {/* detail */}
      <section className="panel scroll-fade min-h-0 overflow-y-auto p-5" aria-label="Table detail">
        {!detail && (
          <EmptyState icon={<HugeiconsIcon icon={Table01Icon} />} title="No table selected" className="h-full">
            Click a table to view its schema and statistics
          </EmptyState>
        )}
        {detail && 'loading' in detail && (
          <div className="grid h-full min-h-40 place-items-center">
            <Spinner size={22} />
          </div>
        )}
        {detail && 'error' in detail && (
          <EmptyState title="Error loading table">
            <span className="text-bad">{detail.error}</span>
          </EmptyState>
        )}
        {detail && 'data' in detail && <TableDetailView d={detail.data} />}
      </section>
    </div>
  )
}

function TableDetailView({ d }: { d: TableDetail }) {
  const t = d.table
  const cols = t.columns || []
  const rels = d.relationships || []
  return (
    <div className="view-in" key={t.name}>
      <div className="mb-4 flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <h2 className="m-0 text-[22px] font-semibold">{t.name}</h2>
        <span className="font-mono text-[12px] text-ink-faint">
          {t.schema ? `${t.schema}.` : ''}
          {cols.length} columns
        </span>
      </div>

      <div className="mb-6 grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Chip value={fmtNum(t.row_count)} label="rows" />
        <Chip value={String(cols.length)} label="columns" />
        <Chip value={(t.primary_key || []).join(', ') || '—'} label="primary key" />
        <Chip value={`${(t.fingerprint || '').slice(0, 8)}…`} label="fingerprint" mono />
      </div>

      <SectionTitle className="mb-2">Columns</SectionTitle>
      <div className="scroll-fade mb-6 overflow-x-auto rounded-2xl border border-line bg-surface-strong/50">
        <table className="data-table">
          <thead>
            <tr>
              <th>Name</th>
              <th>Type</th>
              <th>Distinct</th>
              <th>Null / Distinct</th>
              <th>Examples</th>
            </tr>
          </thead>
          <tbody>
            {cols.map((c) => {
              const nullPct = Math.round((c.null_fraction || 0) * 100)
              const distPct = Math.round((c.distinct_fraction || 0) * 100)
              return (
                <tr key={c.name}>
                  <td className="whitespace-nowrap">
                    <span className="font-mono text-[12.5px] font-medium">{c.name}</span>{' '}
                    {c.is_primary_key && <Pill tone="accent">PK</Pill>}
                    {c.is_unique && !c.is_primary_key && <Pill tone="info">UQ</Pill>}
                  </td>
                  <td>
                    <Pill className="font-mono">{shortType(c.data_type)}</Pill>
                  </td>
                  <td className="font-mono text-[11.5px] text-ink-muted">{fmtNum(c.distinct_count)}</td>
                  <td className="min-w-[150px]">
                    <MiniBar pct={nullPct} className="bg-warn" label="null" />
                    <MiniBar pct={distPct} className="bg-accent" label="distinct" />
                  </td>
                  <td className="font-mono text-[11px] text-ink-faint">
                    <span className="flex flex-wrap gap-1">
                      {(c.example_values || []).slice(0, 3).map((v, i) => (
                        <span key={i} className="rounded-md border border-line bg-surface px-1.5 py-px">
                          {String(v).slice(0, 20)}
                        </span>
                      ))}
                    </span>
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>

      <SectionTitle className="mb-2">Relationships</SectionTitle>
      {rels.length === 0 ? (
        <p className="m-0 py-3 text-[12.5px] text-ink-faint">No relationships found for this table</p>
      ) : (
        <div className="grid gap-3">
          {rels.map((r) => (
            <RelCard key={r.key} r={r} />
          ))}
        </div>
      )}
    </div>
  )
}

function Chip({ value, label, mono }: { value: string; label: string; mono?: boolean }) {
  return (
    <div className="min-w-0 rounded-2xl border border-line bg-surface-strong/70 px-3.5 py-2.5">
      <div className={cx('truncate text-[16px] font-semibold', mono && 'font-mono text-[14px]')} title={value}>
        {value}
      </div>
      <div className="text-[10.5px] font-semibold tracking-[0.08em] text-ink-faint uppercase">{label}</div>
    </div>
  )
}

function MiniBar({ pct, className, label }: { pct: number; className: string; label: string }) {
  return (
    <div className="flex items-center gap-2 py-0.5" title={`${pct}% ${label}`}>
      <span className="w-9 text-right font-mono text-[10.5px] text-ink-faint">{pct}%</span>
      <span className="relative h-1.5 flex-1 overflow-hidden rounded-full bg-line">
        <i className={cx('absolute inset-y-0 left-0 rounded-full', className)} style={{ width: `${pct}%` }} />
      </span>
    </div>
  )
}

const SRC_LABELS: Record<string, string> = {
  declared: 'DECLARED',
  index: 'INDEX',
  name_match: 'NAME',
  value_overlap: 'VALUES',
  uniqueness: 'UNIQUE',
  execution: 'EXEC',
}

export function RelCard({ r }: { r: Relationship }) {
  const conf = r.confidence
  const tone = conf >= 0.9 ? 'good' : conf >= 0.6 ? 'warn' : 'bad'
  const metrics: [string, number][] = []
  if (r.inclusion != null) metrics.push(['Inclusion', r.inclusion])
  if (r.parent_uniqueness != null) metrics.push(['PK quality', r.parent_uniqueness])
  if (r.name_similarity != null) metrics.push(['Name match', r.name_similarity])
  const sources = r.sources || []
  return (
    <div className="rounded-2xl border border-line bg-surface-strong/60 p-4">
      <div className="flex flex-wrap items-center gap-2">
        <span className="min-w-0 flex-1 truncate font-mono text-[12.5px] font-medium" title={r.key}>
          {r.child_table}.{r.child_column} → {r.parent_table}.{r.parent_column}
        </span>
        <Pill tone={r.declared ? 'good' : 'neutral'}>{r.declared ? 'DECLARED' : 'INFERRED'}</Pill>
        <Pill tone={tone}>{Math.round(conf * 100)}%</Pill>
      </div>
      {(metrics.length > 0 || sources.length > 0 || r.notes) && (
        <div className="mt-3 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {metrics.map(([label, val]) => {
            const p = Math.round((val || 0) * 100)
            return (
              <div key={label}>
                <div className="mb-1 text-[10.5px] font-semibold tracking-[0.08em] text-ink-faint uppercase">{label}</div>
                <div className="flex items-center gap-2">
                  <span className="relative h-1.5 flex-1 overflow-hidden rounded-full bg-line">
                    <i className="absolute inset-y-0 left-0 rounded-full bg-accent" style={{ width: `${p}%` }} />
                  </span>
                  <span className="font-mono text-[11px]">{p}%</span>
                </div>
              </div>
            )
          })}
          {sources.length > 0 && (
            <div>
              <div className="mb-1 text-[10.5px] font-semibold tracking-[0.08em] text-ink-faint uppercase">Sources</div>
              <div className="flex flex-wrap gap-1">
                {sources.map((s) => (
                  <Pill key={s} tone="info">
                    {SRC_LABELS[s] || s}
                  </Pill>
                ))}
              </div>
            </div>
          )}
          {r.notes && (
            <p className="m-0 text-[12px] leading-relaxed text-ink-muted sm:col-span-2 xl:col-span-4">{r.notes}</p>
          )}
        </div>
      )}
    </div>
  )
}

