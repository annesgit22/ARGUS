/**
 * Ask: question in, SQL out — with the result table, the reasoning, the retrieved schema, the
 * decision trace and the self-correction history, exactly the sections the original rendered.
 */
import { HugeiconsIcon } from '@hugeicons/react'
import { AiBrain01Icon, SparklesIcon } from '@hugeicons/core-free-icons'
import { Field, FieldLabel } from '@ui-sdk/react/field'
import { useMemo, useRef, useState } from 'react'

import { GlassInput } from '@/components/liquid-glass/glass-input'
import { num } from '@/lib/format'
import { AeroButton } from '@/ui/AeroButton'
import type { Answer } from '@/lib/types'
import {
  CodeBlock,
  ConfidenceBar,
  Disclosure,
  EmptyState,
  Mono,
  Notice,
  Panel,
  Pill,
  TableFrame,
  cx,
} from '@/ui/primitives'

import type { ArgusSession } from '../useArgus'

type Outcome = { answer: Answer } | { error: string } | null

export function AskView({ session }: { session: ArgusSession; active: boolean }) {
  const [question, setQuestion] = useState('')
  const [maxTables, setMaxTables] = useState('8')
  const [outcome, setOutcome] = useState<Outcome>(null)
  const [runs, setRuns] = useState(0)
  const [asking, setAsking] = useState(false)
  const actionRef = useRef<HTMLDivElement>(null)
  const boxRef = useRef<HTMLTextAreaElement>(null)

  const suggestions = useMemo(() => {
    const schema = session.schema
    if (!schema) return []
    const tables = schema.tables.slice().sort((a, b) => b.row_count - a.row_count)
    const ideas: string[] = []
    if (tables[0]) ideas.push(`How many rows are in ${tables[0].name}?`)
    const rel = schema.relationships[0]
    if (rel) ideas.push(`For every row in ${rel.parent_table}, count the matching rows in ${rel.child_table}.`)
    if (tables[1]) ideas.push(`Show the first 10 rows of ${tables[1].name}.`)
    return ideas
  }, [session.schema])

  async function generate() {
    const q = question.trim()
    if (!q) return
    setOutcome(null)
    setRuns((n) => n + 1)
    try {
      const answer = await session.ask(q, parseInt(maxTables, 10) || 8)
      setOutcome({ answer })
    } catch (e) {
      setOutcome({ error: (e as Error).message })
      throw e
    }
  }

  return (
    <div className="view-in space-y-5">
      <Panel title="Ask a question" subtitle="Plain English in; read-only SQL out, run against the connected database.">
        <label htmlFor="askBox" className="sr-only">
          Question
        </label>
        <textarea
          id="askBox"
          ref={boxRef}
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          onKeyDown={(e) => {
            if ((e.metaKey || e.ctrlKey) && e.key === 'Enter') {
              e.preventDefault()
              actionRef.current?.querySelector('button')?.click()
            }
          }}
          placeholder="Which customers placed more than 3 orders in the last 30 days?"
          className="block min-h-[96px] w-full resize-y rounded-2xl border border-line bg-surface-strong px-4 py-3 text-[14px] leading-relaxed text-ink outline-none placeholder:text-ink-faint focus:border-accent"
        />

        <div className="mt-3 flex flex-wrap items-center gap-3">
          <div ref={actionRef}>
            <AeroButton
              variant="primary"
              size="md"
              icon={<HugeiconsIcon icon={SparklesIcon} />}
              disabled={!question.trim()}
              pending={asking}
              onClick={() => {
                setAsking(true)
                generate()
                  .catch(() => {})
                  .finally(() => setAsking(false))
              }}
            >
              {asking ? 'Thinking…' : 'Generate SQL'}
            </AeroButton>
          </div>
          <Field name="max_tables" className="flex items-center gap-2">
            <FieldLabel className="text-[12px] text-ink-muted">Tables in context</FieldLabel>
            <GlassInput
              size="md"
              type="number"
              inputMode="numeric"
              min={1}
              max={40}
              clearable={false}
              value={maxTables}
              onValueChange={(v) => setMaxTables(v)}
              className="w-[84px]"
              inputClassName="font-mono"
            />
          </Field>
          <span className="text-[12px] text-ink-faint">
            <kbd className="rounded border border-line bg-surface-strong px-1 font-mono text-[11px]">Ctrl</kbd> +{' '}
            <kbd className="rounded border border-line bg-surface-strong px-1 font-mono text-[11px]">Enter</kbd> to run
          </span>
        </div>

        {suggestions.length > 0 && (
          <div className="mt-4 flex flex-wrap gap-2" aria-label="Suggested questions">
            {suggestions.map((s) => (
              <AeroButton
                key={s}
                variant="secondary"
                size="sm"
                className="max-w-full !whitespace-normal text-left"
                onClick={() => {
                  setQuestion(s)
                  boxRef.current?.focus()
                }}
              >
                {s}
              </AeroButton>
            ))}
          </div>
        )}
      </Panel>

      {outcome === null && runs === 0 && (
        <Panel>
          <EmptyState icon={<HugeiconsIcon icon={AiBrain01Icon} />} title="No question asked yet">
            {session.connected
              ? 'Ask anything about the connected database. ARGUS retrieves only the tables the question needs.'
              : 'Connect to a database above, then ask a question about it.'}
          </EmptyState>
        </Panel>
      )}

      {outcome && 'error' in outcome && <Notice tone="error">{outcome.error}</Notice>}
      {outcome && 'answer' in outcome && <AnswerView a={outcome.answer} />}
    </div>
  )
}

function AnswerView({ a }: { a: Answer }) {
  const ctx = a.context
  const hasReasoning =
    !!a.reasoning || !!a.join_path || (a.assumptions || []).length > 0 || !!ctx
  return (
    <div className="view-in space-y-5">
      {a.sql && (
        <Panel title="Generated SQL">
          <CodeBlock>{a.sql}</CodeBlock>
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <ConfidenceBar value={a.confidence} label={`confidence ${a.confidence.toFixed(2)}`} />
            {a.attempt_count > 1 && (
              <Pill tone="warn">self-corrected after {a.attempt_count - 1} failed attempt(s)</Pill>
            )}
          </div>
        </Panel>
      )}

      {!a.succeeded && a.error && <Notice tone="error">{a.error}</Notice>}

      {a.succeeded && (
        <Panel
          title={
            <span className="inline-flex items-center gap-2">
              Result · {num(a.row_count)} row(s) {a.truncated && <Pill tone="warn">truncated</Pill>}
            </span>
          }
        >
          {a.columns.length === 0 ? (
            <EmptyState title="The query returned no columns" />
          ) : (
            <TableFrame>
              <table className="data-table">
                <thead>
                  <tr>
                    {a.columns.map((c, i) => (
                      <th key={i}>{c}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {a.rows.map((r, i) => (
                    <tr key={i}>
                      {r.map((v, j) => (
                        <td key={j} className="font-mono text-[12px]">
                          {v === null ? <span className="text-ink-faint">NULL</span> : String(v)}
                        </td>
                      ))}
                    </tr>
                  ))}
                  {a.rows.length === 0 && (
                    <tr>
                      <td colSpan={a.columns.length} className="text-ink-faint">
                        No rows.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </TableFrame>
          )}
        </Panel>
      )}

      {hasReasoning && (
        <Panel title="Reasoning & evidence">
          <div className="space-y-3 text-[13.5px] leading-relaxed">
            {a.reasoning && <p className="m-0">{a.reasoning}</p>}
            {a.join_path && (
              <p className="m-0">
                <b>Join path:</b> <Mono>{a.join_path}</Mono>
              </p>
            )}
            {(a.assumptions || []).length > 0 && (
              <div>
                <b>Assumptions:</b>
                <ul className="mt-1 mb-0 list-disc ps-5">
                  {a.assumptions.map((x, i) => (
                    <li key={i}>{x}</li>
                  ))}
                </ul>
              </div>
            )}
            {ctx && (
              <div>
                <b>Schema retrieved:</b>{' '}
                <span className="inline-flex flex-wrap gap-1 align-middle">
                  {ctx.tables.map((t) => (
                    <Pill key={t} tone={ctx.seed_tables.includes(t) ? 'info' : 'neutral'}>
                      {t}
                    </Pill>
                  ))}
                </span>
                <p className="mt-1 mb-0 text-[12px] text-ink-faint">
                  Highlighted = matched the question directly; the rest were pulled in through the relationship graph.
                </p>
              </div>
            )}
            {ctx && (ctx.relationships || []).length > 0 && (
              <div>
                <b>Relationships available in this context:</b>
                <ul className="mt-1 mb-0 list-disc ps-5 font-mono text-[12px]">
                  {ctx.relationships.map((r) => (
                    <li key={r.key}>
                      {r.key} — {r.declared ? 'declared' : `inferred ${r.confidence.toFixed(2)}`}
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        </Panel>
      )}

      {a.trace?.nodes && (
        <Panel title="Decision trace">
          <ol className="m-0 list-none space-y-1.5 p-0">
            {a.trace.nodes.map((n, i) => (
              <li
                key={i}
                className={cx(
                  'rounded-xl border-l-[3px] bg-surface-strong px-3 py-2',
                  n.ok ? 'border-l-good' : 'border-l-bad',
                )}
              >
                <Mono className="font-semibold">{n.node}</Mono>
                <span className="text-[12px] text-ink-faint"> · {n.duration_seconds.toFixed(3)}s</span>
                {n.note && <div className="text-[12px] text-ink-muted">{n.note}</div>}
                {n.error && <div className="text-[12px] text-bad">{n.error}</div>}
              </li>
            ))}
          </ol>
          {(a.confirmed_subjects || []).length > 0 && (
            <p className="mt-3 mb-0 text-[12px] text-ink-faint">
              Confirmed in memory: <Mono>{a.confirmed_subjects.join(', ')}</Mono>
            </p>
          )}
          {(a.refuted_subjects || []).length > 0 && (
            <p className="mt-2 mb-0 text-[12px] text-ink-faint">
              Refuted in memory: <Mono>{a.refuted_subjects.join(', ')}</Mono>
            </p>
          )}
        </Panel>
      )}

      {a.attempt_count > 1 && (
        <Panel title="Correction history">
          {a.attempts.map((t) => (
            <Disclosure key={t.attempt} summary={`Attempt ${t.attempt} — ${t.succeeded ? 'succeeded' : 'failed'}`}>
              <CodeBlock>{t.sql || '(no SQL)'}</CodeBlock>
              {t.error && (
                <Notice tone="error" className="mt-2">
                  {t.error}
                </Notice>
              )}
            </Disclosure>
          ))}
        </Panel>
      )}
    </div>
  )
}
