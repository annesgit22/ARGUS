/**
 * Schema: every table and column with row counts, distinct counts, null fractions and examples,
 * the discovered relationships, and — on a click — the evidence behind one of them.
 */
import { HugeiconsIcon } from '@hugeicons/react'
import { Table01Icon } from '@hugeicons/core-free-icons'
import { useState } from 'react'

import { num, pct } from '@/lib/format'
import type { RelationshipExplanation } from '@/lib/types'
import { StatGrid, StatTile } from '@/ui/glass'
import {
  ConfidenceBar,
  Disclosure,
  EmptyState,
  Mono,
  Notice,
  Panel,
  Pill,
  Spinner,
  TableFrame,
  cx,
} from '@/ui/primitives'

import type { ArgusSession } from '../useArgus'

type Evidence = { key: string; loading: true } | { key: string; data: RelationshipExplanation } | { key: string; error: string }

export function SchemaView({ session }: { session: ArgusSession; active: boolean }) {
  const s = session.schema
  const k = session.knowledge?.snapshot ?? {}
  const [evidence, setEvidence] = useState<Evidence | null>(null)

  async function showEvidence(key: string) {
    setEvidence({ key, loading: true })
    try {
      const data = await session.explain(key)
      setEvidence({ key, data })
    } catch (e) {
      setEvidence({ key, error: (e as Error).message })
    }
  }

  if (!s) {
    return (
      <Panel className="view-in">
        <EmptyState icon={<HugeiconsIcon icon={Table01Icon} />} title="No schema yet">
          Connect to a database and ARGUS will explore it: tables, columns, value profiles and the relationships
          nobody declared.
        </EmptyState>
      </Panel>
    )
  }

  return (
    <div className="view-in space-y-5">
      <StatGrid>
        <StatTile label="Tables" value={num(s.table_count)} />
        <StatTile label="Columns" value={num(s.column_count)} />
        <StatTile label="Rows" value={num(k.row_total ?? 0)} />
        <StatTile label="Relationships" value={num(s.relationship_count)} />
        <StatTile label="Declared" value={num(k.declared_relationships ?? 0)} />
        <StatTile label="Inferred" value={num(k.inferred_relationships ?? 0)} />
        <StatTile label="Explore time" value={`${(s.duration_seconds ?? 0).toFixed(2)}s`} />
      </StatGrid>

      <div className="grid gap-5 xl:grid-cols-2">
        <Panel title="Tables" subtitle={`${s.tables.length} table(s). Open one for its column profile.`}>
          {s.tables.length === 0 && <EmptyState title="This database has no tables" />}
          {s.tables.map((t) => (
            <Disclosure
              key={t.name}
              summary={
                <span>
                  {t.name}{' '}
                  <span className="font-normal text-ink-faint">
                    · {num(t.row_count)} rows · {t.columns.length} cols
                  </span>
                </span>
              }
            >
              <TableFrame maxHeight={360}>
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Column</th>
                      <th>Type</th>
                      <th>Distinct</th>
                      <th>Null</th>
                      <th>Examples</th>
                    </tr>
                  </thead>
                  <tbody>
                    {t.columns.map((c) => (
                      <tr key={c.name}>
                        <td className="font-mono text-[12px] whitespace-nowrap">
                          {c.name}{' '}
                          {c.is_primary_key ? <Pill tone="info">PK</Pill> : c.is_unique ? <Pill>UQ</Pill> : null}
                        </td>
                        <td className="font-mono text-[12px] text-ink-faint">{c.data_type}</td>
                        <td className="font-mono text-[12px]">
                          {num(c.distinct_count)}
                          {c.distinct_is_exact ? '' : '+'}
                        </td>
                        <td className="font-mono text-[12px] text-ink-faint">{pct(c.null_fraction)}</td>
                        <td className="max-w-[280px] font-mono text-[12px] break-words text-ink-faint">
                          {(c.example_values || []).slice(0, 3).join(', ')}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </TableFrame>
            </Disclosure>
          ))}
        </Panel>

        <Panel title="Discovered relationships" subtitle="Click a row for the evidence behind it.">
          <TableFrame>
            <table className="data-table">
              <thead>
                <tr>
                  <th>Relationship</th>
                  <th>Source</th>
                  <th>Confidence</th>
                </tr>
              </thead>
              <tbody>
                {s.relationships.map((r) => (
                  <tr
                    key={r.key}
                    data-clickable=""
                    tabIndex={0}
                    aria-selected={evidence?.key === r.key}
                    onClick={() => showEvidence(r.key)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' || e.key === ' ') {
                        e.preventDefault()
                        showEvidence(r.key)
                      }
                    }}
                    className={cx(evidence?.key === r.key && 'bg-accent-soft')}
                  >
                    <td className="font-mono text-[12px]">
                      {r.child_table}.{r.child_column} → {r.parent_table}.{r.parent_column}
                    </td>
                    <td>{r.declared ? <Pill tone="good">declared</Pill> : <Pill tone="warn">inferred</Pill>}</td>
                    <td className="whitespace-nowrap">
                      <ConfidenceBar value={r.confidence} />
                    </td>
                  </tr>
                ))}
                {s.relationships.length === 0 && (
                  <tr>
                    <td colSpan={3} className="text-ink-faint">
                      None found.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </TableFrame>

          {evidence && (
            <div className="mt-4" aria-live="polite">
              {'loading' in evidence && (
                <div className="flex items-center gap-2 text-[12.5px] text-ink-faint">
                  <Spinner size={16} /> Loading evidence…
                </div>
              )}
              {'error' in evidence && <Notice tone="error">{evidence.error}</Notice>}
              {'data' in evidence && <EvidenceCard data={evidence.data} />}
            </div>
          )}
        </Panel>
      </div>
    </div>
  )
}

function EvidenceCard({ data }: { data: RelationshipExplanation }) {
  const r = data.relationship
  return (
    <div className="view-in rounded-2xl border border-line bg-surface-strong/60 p-4">
      <Mono className="mb-3 block text-[12.5px] font-semibold break-all">{r.key}</Mono>
      <StatGrid className="mb-3 grid-cols-[repeat(auto-fit,minmax(120px,1fr))]">
        <StatTile label="Confidence" value={r.confidence.toFixed(2)} />
        <StatTile label="Value inclusion" value={r.inclusion == null ? '—' : pct(r.inclusion)} />
        <StatTile label="Name match" value={r.name_similarity == null ? '—' : r.name_similarity.toFixed(2)} />
        <StatTile
          label="Parent uniqueness"
          value={r.parent_uniqueness == null ? '—' : r.parent_uniqueness.toFixed(2)}
        />
      </StatGrid>
      <div className="flex flex-wrap gap-1">
        {(r.sources || []).map((s) => (
          <Pill key={s} tone="info">
            {s}
          </Pill>
        ))}
        {r.sampled && <Pill tone="warn">from sample</Pill>}
      </div>
      {r.notes && <p className="mt-3 mb-0 text-[13px] leading-relaxed">{r.notes}</p>}
    </div>
  )
}
