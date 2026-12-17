/**
 * Schema Graph: a d3 force layout of the tables (sized by row count, solid = declared, dashed =
 * inferred, self-references as loops), with zoom controls, a legend, hover tooltips and a press
 * that opens the table in the Explorer — plus the side panel's Analytics, Memory and Join Path tabs.
 * The simulation is the original page's own (demo/static/index.html, drawGraph).
 */
import { HugeiconsIcon } from '@hugeicons/react'
import { Home01Icon, MinusSignIcon, PlusSignIcon, Route01Icon } from '@hugeicons/core-free-icons'
import { Field, FieldLabel } from '@ui-sdk/react/field'
import * as d3 from 'd3'
import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'

import { GlassTabs } from '@/components/liquid-glass'
import { GlassInput } from '@/components/liquid-glass/glass-input'
import { fmtNum } from '@/lib/format'
import { AeroButton } from '@/ui/AeroButton'
import { useTheme } from '@/lib/theme'
import type { DemoMemory, Graph, GraphAnalytics, GraphNode, JoinPathResult } from '@/lib/types'
import { EmptyState, Pill, SectionTitle, Spinner, cx } from '@/ui/primitives'

import type { DemoSession } from '../useDemo'

type Tip = { x: number; y: number; title: string; rows: [string, string][]; hint?: string } | null

type SimNode = GraphNode & d3.SimulationNodeDatum
type SimLink = d3.SimulationLinkDatum<SimNode> & { confidence: number; declared: boolean; label: string }

export function GraphView({
  session,
  active,
  onOpenTable,
}: {
  session: DemoSession
  active: boolean
  onOpenTable: (name: string) => void
}) {
  const { graph, connected } = session
  const svgRef = useRef<SVGSVGElement>(null)
  const zoomRef = useRef<{ zoom: d3.ZoomBehavior<SVGSVGElement, unknown>; svg: d3.Selection<SVGSVGElement, unknown, null, undefined> } | null>(null)
  const [tip, setTip] = useState<Tip>(null)
  const [tab, setTab] = useState<'analytics' | 'memory' | 'path'>('analytics')
  const [size, setSize] = useState(0)
  const theme = useTheme()
  const openRef = useRef(onOpenTable)
  openRef.current = onOpenTable

  // Redraw on resize, as the original did on window resize.
  useEffect(() => {
    const on = () => setSize((n) => n + 1)
    window.addEventListener('resize', on)
    return () => window.removeEventListener('resize', on)
  }, [])

  useEffect(() => {
    if (!active || !graph || !svgRef.current) return
    const stop = drawGraph(svgRef.current, graph, setTip, (id) => openRef.current(id), zoomRef)
    return stop
  }, [active, graph, theme, size])

  const zoomBy = (factor: number) => {
    const z = zoomRef.current
    if (z) z.svg.transition().duration(250).call(z.zoom.scaleBy, factor)
  }
  const zoomReset = () => {
    const z = zoomRef.current
    if (z) z.svg.transition().duration(400).call(z.zoom.transform, d3.zoomIdentity)
  }

  return (
    <div className="view-in grid h-full gap-4 lg:grid-cols-[minmax(0,1fr)_340px]">
      <section className="panel relative min-h-[460px] overflow-hidden" aria-label="Schema graph">
        <svg
          ref={svgRef}
          className="graph-svg absolute inset-0 block size-full cursor-grab touch-none active:cursor-grabbing"
          role="img"
          aria-label={graph ? `Schema graph: ${graph.nodes.length} tables` : 'Schema graph'}
        />
        {!graph && (
          <div className="absolute inset-0 grid place-items-center">
            <EmptyState title={connected ? 'Loading graph…' : 'Connect to see the schema graph'} />
          </div>
        )}

        <div className="absolute top-4 right-4">
          <div role="toolbar" aria-label="Zoom" className="aero-group">
            <AeroButton variant="secondary" aria-label="Zoom in" title="Zoom in" icon={<HugeiconsIcon icon={PlusSignIcon} />} onClick={() => zoomBy(1.25)} />
            <AeroButton variant="secondary" aria-label="Zoom out" title="Zoom out" icon={<HugeiconsIcon icon={MinusSignIcon} />} onClick={() => zoomBy(0.8)} />
            <AeroButton variant="secondary" aria-label="Reset view" title="Reset" icon={<HugeiconsIcon icon={Home01Icon} />} onClick={zoomReset} />
          </div>
        </div>

        <div className="absolute bottom-4 left-4 space-y-1.5 rounded-2xl border border-line bg-surface-strong/85 px-3.5 py-2.5 text-[11.5px] text-ink-muted">
          <div className="flex items-center gap-2">
            <span className="inline-block h-0.5 w-6 bg-accent" /> Declared FK
          </div>
          <div className="flex items-center gap-2">
            <span className="inline-block w-6 border-t-2 border-dashed border-accent" /> Inferred FK
          </div>
          <div className="flex items-center gap-2">
            <span className="inline-block size-3 rounded-full border-[1.5px] border-accent bg-accent-soft" /> Node size = row count
          </div>
        </div>
      </section>

      <aside className="panel flex min-h-0 flex-col overflow-hidden" aria-label="Graph details">
        <div className="px-4 pt-4 pb-3">
          <GlassTabs
            highlightClassName="aero-pill"
            aria-label="Graph panel"
            size="sm"
            value={tab}
            onValueChange={(v) => setTab(v)}
            options={[
              { value: 'analytics', label: 'Analytics' },
              { value: 'memory', label: 'Memory' },
              { value: 'path', label: 'Join Path' },
            ]}
          />
        </div>
        <div className="scroll-fade min-h-0 flex-1 overflow-y-auto px-4 pb-4">
          {tab === 'analytics' && <AnalyticsTab session={session} active={active} />}
          {tab === 'memory' && <MemoryTab session={session} />}
          {tab === 'path' && <PathTab session={session} />}
        </div>
      </aside>

      {tip && (
        <div
          role="tooltip"
          className="pointer-events-none fixed z-50 max-w-[250px] rounded-2xl border border-line bg-surface-strong px-3.5 py-2.5 text-[12px] shadow-xl"
          style={{ left: tip.x, top: tip.y }}
        >
          <div className="mb-1 font-mono text-[12.5px] font-semibold">{tip.title}</div>
          {tip.rows.map(([k, v]) => (
            <div key={k} className="flex gap-2">
              <span className="w-[72px] shrink-0 text-ink-faint">{k}</span>
              <span>{v}</span>
            </div>
          ))}
          {tip.hint && <div className="mt-1.5 text-[10.5px] text-ink-faint">{tip.hint}</div>}
        </div>
      )}
    </div>
  )
}

/* ------------------------------------------------------------- side tabs */

function AnalyticsTab({ session, active }: { session: DemoSession; active: boolean }) {
  const [state, setState] = useState<{ data: GraphAnalytics } | { error: string } | null>(null)
  const { connected, graph, schema, analytics } = session
  // Re-read when the tab or the view is shown and whenever the graph changes, as the original did.
  useEffect(() => {
    if (!connected || !active) return
    let live = true
    analytics()
      .then((data) => live && setState({ data }))
      .catch((e) => live && setState({ error: (e as Error).message }))
    return () => {
      live = false
    }
  }, [connected, active, graph, analytics])

  if (!connected) return <p className="py-4 text-[12px] text-ink-faint">Connect to see graph analytics</p>
  if (!state) return <Loading />
  if ('error' in state) return <p className="text-[12px] text-bad">{state.error}</p>
  const d = state.data
  const relCount = (graph?.edges || []).length + (graph?.self_references || []).length
  return (
    <div className="space-y-5">
      <Section label="Overview">
        <Stat k="Tables" v={schema?.tables.length ?? 0} />
        <Stat k="Relationships" v={relCount} />
        <Stat k="Connected components" v={d.component_count} />
        <Stat k="Isolated tables" v={d.orphan_count} />
      </Section>
      <Section label="Components">
        {d.components.map((c, i) => (
          <div key={i} className="mb-2 flex flex-wrap gap-1 rounded-xl border border-line bg-surface p-2">
            {c.map((t) => (
              <Pill key={t} tone="accent" className="font-mono">
                {t}
              </Pill>
            ))}
          </div>
        ))}
      </Section>
      {d.orphans.length > 0 && (
        <Section label="Orphaned tables">
          <div className="flex flex-wrap gap-1">
            {d.orphans.map((o) => (
              <Pill key={o} tone="warn" className="font-mono">
                {o}
              </Pill>
            ))}
          </div>
        </Section>
      )}
      <Section label="Most connected">
        {d.top_connected.map((t) => (
          <div key={t.table} className="flex items-center justify-between border-b border-line py-1.5 text-[12.5px] last:border-0">
            <span className="font-mono">{t.table}</span>
            <span className="text-ink-faint">{t.degree} links</span>
          </div>
        ))}
      </Section>
    </div>
  )
}

const KIND_LABELS: Record<string, string> = {
  foreign_key: 'FK',
  primary_key: 'PK',
  column_role: 'ROLE',
  value_domain: 'VAL',
  join_path: 'PATH',
}
const STATUS_TEXT: Record<string, string> = {
  proposed: 'text-ink-muted',
  confirmed: 'text-good',
  stale: 'text-warn',
  refuted: 'text-bad',
}

function MemoryTab({ session }: { session: DemoSession }) {
  const [state, setState] = useState<{ data: DemoMemory } | { error: string } | null>(null)
  const { connected, memory, graph } = session
  useEffect(() => {
    if (!connected) return
    let live = true
    setState(null)
    memory()
      .then((data) => live && setState({ data }))
      .catch((e) => live && setState({ error: (e as Error).message }))
    return () => {
      live = false
    }
  }, [connected, memory, graph])

  if (!connected) return <p className="py-4 text-[12px] text-ink-faint">Connect to see memory state</p>
  if (!state) return <Loading />
  if ('error' in state) return <p className="text-[12px] text-bad">{state.error}</p>
  const st = state.data.stats
  const hyps = state.data.hypotheses || []
  return (
    <div className="space-y-5">
      <div className="grid grid-cols-2 gap-2">
        <MiniStat value={st.total_hypotheses || 0} label="Hypotheses" />
        <MiniStat value={st.exploration_count || 0} label="Explorations" />
        {Object.entries(st.by_status || {}).map(([s, n]) => (
          <MiniStat key={s} value={n} label={s} className={STATUS_TEXT[s]} />
        ))}
      </div>
      <Section label="By kind">
        <div className="flex flex-wrap gap-1">
          {Object.entries(st.by_kind || {}).map(([k, n]) => (
            <Pill key={k}>
              {KIND_LABELS[k] || k} <strong>{n}</strong>
            </Pill>
          ))}
        </div>
      </Section>
      <Section label="Beliefs">
        <ul className="m-0 list-none space-y-1.5 p-0">
          {hyps.slice(0, 40).map((h, i) => (
            <li key={h.id ?? i} className="rounded-xl border border-line bg-surface px-3 py-2">
              <div className="font-mono text-[11.5px] break-all">{h.subject}</div>
              <div className="mt-1 flex items-center gap-2 text-[10.5px]">
                <Pill>{KIND_LABELS[h.kind] || h.kind}</Pill>
                <span className={cx('font-semibold', STATUS_TEXT[h.status])}>{h.status}</span>
                <span className="ms-auto font-mono text-ink-faint">{Math.round(h.confidence * 100)}%</span>
              </div>
            </li>
          ))}
        </ul>
      </Section>
    </div>
  )
}

function PathTab({ session }: { session: DemoSession }) {
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')
  const [state, setState] = useState<{ loading: true } | { data: JoinPathResult; from: string; to: string } | { error: string } | null>(null)
  const tables = session.schema?.tables ?? []

  const find = useCallback(
    async (e: FormEvent) => {
      e.preventDefault()
      const f = from.trim(),
        t = to.trim()
      if (!f || !t) return
      setState({ loading: true })
      try {
        const data = await session.joinPath(f, t)
        setState({ data, from: f, to: t })
      } catch (err) {
        setState({ error: (err as Error).message })
      }
    },
    [from, to, session],
  )

  return (
    <div>
      <form onSubmit={find} className="space-y-3">
        <datalist id="path-table-list">
          {tables.map((t) => (
            <option key={t.name} value={t.name} />
          ))}
        </datalist>
        <Field name="path-from">
          <FieldLabel className="mb-1.5 block px-1 text-[11px] font-semibold tracking-[0.08em] text-ink-faint uppercase">
            From table
          </FieldLabel>
          <GlassInput size="md" list="path-table-list" placeholder="table name…" value={from} onValueChange={(v) => setFrom(v)} className="w-full" inputClassName="font-mono" clearLabel="Clear from table" />
        </Field>
        <Field name="path-to">
          <FieldLabel className="mb-1.5 block px-1 text-[11px] font-semibold tracking-[0.08em] text-ink-faint uppercase">
            To table
          </FieldLabel>
          <GlassInput size="md" list="path-table-list" placeholder="table name…" value={to} onValueChange={(v) => setTo(v)} className="w-full" inputClassName="font-mono" clearLabel="Clear to table" />
        </Field>
        <AeroButton
          type="submit"
          size="md"
          variant="primary"
          className="w-full"
          icon={<HugeiconsIcon icon={Route01Icon} />}
          disabled={!from.trim() || !to.trim()}
          pending={!!state && 'loading' in state}
        >
          Find Path
        </AeroButton>
      </form>

      <div className="mt-4" aria-live="polite">
        {state && 'loading' in state && <p className="text-[12px] text-ink-faint">Searching…</p>}
        {state && 'error' in state && <p className="text-[12px] text-bad">{state.error}</p>}
        {state && 'data' in state && !state.data.found && (
          <p className="py-4 text-center text-[12px] text-ink-faint">
            No path found between
            <br />
            <strong>{state.from}</strong> and <strong>{state.to}</strong>
          </p>
        )}
        {state && 'data' in state && state.data.found && (
          <div className="view-in">
            <div className="flex flex-col items-center gap-1.5">
              {state.data.tables.map((t, i) => (
                <div key={i} className="contents">
                  <div className="w-full rounded-xl border border-accent/30 bg-accent-soft px-3 py-2 text-center font-mono text-[12.5px] font-semibold">
                    {t}
                  </div>
                  {state.data.found && i < state.data.edges.length && (
                    <div className="flex w-full items-center gap-2 font-mono text-[11px] text-ink-faint">
                      <span className="h-px flex-1 bg-line-strong" />
                      {state.data.edges[i].child_column} = {state.data.edges[i].parent_column}
                      <span className="h-px flex-1 bg-line-strong" />
                    </div>
                  )}
                </div>
              ))}
            </div>
            <div className="mt-3 text-center font-mono text-[11px] text-ink-faint">
              Joint confidence: {Math.round(state.data.confidence * 100)}%
            </div>
          </div>
        )}
      </div>
    </div>
  )
}

function Section({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <SectionTitle className="mb-2">{label}</SectionTitle>
      {children}
    </div>
  )
}

function Stat({ k, v }: { k: string; v: number }) {
  return (
    <div className="flex items-center justify-between border-b border-line py-1.5 text-[12.5px] last:border-0">
      <span className="text-ink-muted">{k}</span>
      <span className="font-mono font-semibold">{v}</span>
    </div>
  )
}

function MiniStat({ value, label, className }: { value: number; label: string; className?: string }) {
  return (
    <div className="rounded-xl border border-line bg-surface px-3 py-2">
      <div className={cx('text-[18px] font-semibold tabular-nums', className)}>{value}</div>
      <div className="text-[10px] font-semibold tracking-[0.08em] text-ink-faint uppercase">{label}</div>
    </div>
  )
}

function Loading() {
  return (
    <div className="flex items-center gap-2 py-4 text-[12px] text-ink-faint">
      <Spinner size={14} /> Loading…
    </div>
  )
}

/* ---------------------------------------------------------------- drawing */

function drawGraph(
  svgEl: SVGSVGElement,
  data: Graph,
  setTip: (t: Tip) => void,
  openTable: (id: string) => void,
  zoomRef: React.MutableRefObject<{ zoom: d3.ZoomBehavior<SVGSVGElement, unknown>; svg: d3.Selection<SVGSVGElement, unknown, null, undefined> } | null>,
): () => void {
  const W = svgEl.clientWidth || svgEl.parentElement?.clientWidth || 800
  const H = svgEl.clientHeight || svgEl.parentElement?.clientHeight || 500
  const svg = d3.select(svgEl)
  svg.selectAll('*').remove()

  const place = (e: MouseEvent) => {
    const x = e.clientX + 14,
      y = e.clientY - 10
    return {
      x: x + 250 > window.innerWidth ? x - 260 : x,
      y: y + 120 > window.innerHeight ? y - 130 : y,
    }
  }

  const defs = svg.append('defs')
  defs
    .append('marker')
    .attr('id', 'arrowhead')
    .attr('viewBox', '0 -4 8 8')
    .attr('refX', 12)
    .attr('refY', 0)
    .attr('markerWidth', 6)
    .attr('markerHeight', 6)
    .attr('orient', 'auto')
    .append('path')
    .attr('d', 'M0,-4L8,0L0,4')
    .style('fill', 'var(--accent)')
    .attr('opacity', '0.6')

  const g = svg.append('g')
  const zoom = d3
    .zoom<SVGSVGElement, unknown>()
    .scaleExtent([0.2, 4])
    .on('zoom', (e) => g.attr('transform', e.transform))
  svg.call(zoom)
  zoomRef.current = { zoom, svg }

  const nodes: SimNode[] = (data.nodes || []).map((n) => ({ ...n }))
  const links: SimLink[] = (data.edges || []).map((e) => ({
    source: e.source,
    target: e.target,
    confidence: e.confidence,
    declared: e.declared,
    label: e.label,
  }))

  const maxRows = Math.max(...nodes.map((n) => n.row_count || 0), 1)
  const rScale = d3.scaleSqrt().domain([0, maxRows]).range([8, 26])

  const sim = d3
    .forceSimulation(nodes)
    .force(
      'link',
      d3
        .forceLink<SimNode, SimLink>(links)
        .id((d) => d.id)
        .distance((d) => 80 + (1 - d.confidence) * 60)
        .strength(0.4),
    )
    .force('charge', d3.forceManyBody().strength(-320))
    .force('center', d3.forceCenter(W / 2, H / 2))
    .force('collision', d3.forceCollide<SimNode>().radius((d) => rScale(d.row_count) + 14))

  const link = g
    .append('g')
    .selectAll('line')
    .data(links)
    .join('line')
    .style('stroke', 'var(--accent)')
    .attr('stroke-width', (d) => Math.max(1, d.confidence * 2.5))
    .attr('stroke-opacity', (d) => 0.35 + d.confidence * 0.5)
    .attr('stroke-dasharray', (d) => (d.declared ? null : '5,4'))
    .attr('marker-end', 'url(#arrowhead)')

  const node = g
    .append('g')
    .selectAll<SVGGElement, SimNode>('g')
    .data(nodes)
    .join('g')
    .style('cursor', 'pointer')
    .call(
      d3
        .drag<SVGGElement, SimNode>()
        .on('start', (e, d) => {
          if (!e.active) sim.alphaTarget(0.3).restart()
          d.fx = d.x
          d.fy = d.y
        })
        .on('drag', (e, d) => {
          d.fx = e.x
          d.fy = e.y
        })
        .on('end', (e, d) => {
          if (!e.active) sim.alphaTarget(0)
          d.fx = null
          d.fy = null
        }),
    )
    .on('mouseover mousemove', (e: MouseEvent, d) => {
      const rows: [string, string][] = [
        ['Rows', fmtNum(d.row_count || 0)],
        ['Columns', String(d.column_count || 0)],
        ['Degree', `${d.degree || 0} relationships`],
      ]
      if (d.self_reference_count) rows.push(['Self-ref', `${d.self_reference_count} (row → row in same table)`])
      setTip({ ...place(e), title: d.id, rows, hint: 'Click to explore table →' })
    })
    .on('mouseout', () => setTip(null))
    .on('click', (e: MouseEvent, d) => {
      e.stopPropagation()
      setTip(null)
      openTable(d.id)
    })

  node
    .append('circle')
    .attr('r', (d) => rScale(d.row_count || 0))
    .style('fill', 'var(--accent)')
    .attr('fill-opacity', 0.18)
    .style('stroke', 'var(--accent)')
    .attr('stroke-width', 1.5)
    .attr('stroke-opacity', 0.7)

  // Self-references: a small loop on the node's upper right.
  const selfRefs: Record<string, typeof data.self_references> = {}
  for (const sr of data.self_references || []) (selfRefs[sr.table] ||= []).push(sr)
  node
    .filter((d) => !!selfRefs[d.id])
    .each(function (d) {
      const r = rScale(d.row_count || 0)
      const a = [r * 0.45, -r * 0.89],
        b = [r * 0.89, -r * 0.45]
      selfRefs[d.id].forEach((sr, i) => {
        const k = 22 + i * 10
        d3.select(this)
          .append('path')
          .attr('d', `M${a[0]},${a[1]} C${a[0] + k * 0.3},${a[1] - k} ${b[0] + k},${b[1] - k * 0.3} ${b[0]},${b[1]}`)
          .attr('fill', 'none')
          .style('stroke', 'var(--accent)')
          .attr('stroke-width', Math.max(1, sr.confidence * 2.5))
          .attr('stroke-opacity', 0.35 + sr.confidence * 0.5)
          .attr('stroke-dasharray', sr.declared ? null : '5,4')
          .attr('marker-end', 'url(#arrowhead)')
          .on('mouseover mousemove', (e: MouseEvent) => {
            e.stopPropagation()
            setTip({
              ...place(e),
              title: `${sr.table}.${sr.label}`,
              rows: [
                ['Confidence', `${Math.round(sr.confidence * 100)}%`],
                ['Type', `${sr.declared ? 'Declared FK' : 'Inferred FK'} · self-reference`],
              ],
            })
          })
          .on('mouseout', () => setTip(null))
      })
    })

  node
    .append('text')
    .text((d) => d.id)
    .attr('text-anchor', 'middle')
    .attr('dy', (d) => rScale(d.row_count || 0) + 13)
    .style('fill', 'var(--ink)')
    .attr('font-size', '11px')
    .attr('font-weight', '600')

  link
    .on('mouseover mousemove', (e: MouseEvent, d) => {
      setTip({
        ...place(e),
        title: d.label,
        rows: [
          ['Confidence', `${Math.round(d.confidence * 100)}%`],
          ['Type', d.declared ? 'Declared FK' : 'Inferred FK'],
        ],
      })
    })
    .on('mouseout', () => setTip(null))

  sim.on('tick', () => {
    link
      .attr('x1', (d) => (d.source as SimNode).x ?? 0)
      .attr('y1', (d) => (d.source as SimNode).y ?? 0)
      .attr('x2', (d) => (d.target as SimNode).x ?? 0)
      .attr('y2', (d) => (d.target as SimNode).y ?? 0)
    node.attr('transform', (d) => `translate(${d.x ?? 0},${d.y ?? 0})`)
  })

  return () => {
    sim.stop()
    setTip(null)
  }
}
