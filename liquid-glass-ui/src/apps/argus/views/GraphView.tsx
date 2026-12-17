/**
 * Graph: the relationship graph. Nodes are tables sized by row count; solid edges are declared,
 * dashed edges inferred, thickness is confidence; self-references are loops on their node.
 * Drag a node to rearrange, drag the background to pan, scroll to zoom, press a node for its table.
 *
 * The layout is the original page's own force simulation (argus/web/static/index.html,
 * drawGraph), carried over step for step so the picture is the same; only its colours now
 * follow the theme.
 */
import { HugeiconsIcon } from '@hugeicons/react'
import { ChartRelationshipIcon } from '@hugeicons/core-free-icons'
import { useEffect, useRef, useState } from 'react'

import { num } from '@/lib/format'
import { useTheme } from '@/lib/theme'
import type { Graph, GraphNode, Snapshot } from '@/lib/types'
import { EmptyState, Mono, Panel, Pill } from '@/ui/primitives'

import type { ArgusSession } from '../useArgus'

const H = 520
const SVG_NS = 'http://www.w3.org/2000/svg'

type SimNode = GraphNode & { r: number; x: number; y: number; cx: number; vx: number; vy: number; fixed: boolean; group?: SVGGElement; circle?: SVGCircleElement; text?: SVGTextElement }

function el<K extends keyof SVGElementTagNameMap>(tag: K, attrs: Record<string, string | number> = {}, style: Partial<CSSStyleDeclaration> = {}) {
  const node = document.createElementNS(SVG_NS, tag)
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, String(v))
  Object.assign(node.style, style)
  return node
}

export function GraphView({ session, active }: { session: ArgusSession; active: boolean }) {
  const { graph, schema } = session
  const svgRef = useRef<SVGSVGElement>(null)
  const [selected, setSelected] = useState<string | null>(null)
  const theme = useTheme()

  // Redraw whenever the view is shown (the original did the same: it needs the real width),
  // and when the graph or the theme changes.
  useEffect(() => {
    if (!active || !graph || !svgRef.current) return
    return drawGraph(svgRef.current, graph, setSelected)
  }, [active, graph, theme])

  // A new graph forgets the table that was picked on the old one.
  useEffect(() => setSelected(null), [graph])

  if (!graph) {
    return (
      <Panel className="view-in">
        <EmptyState icon={<HugeiconsIcon icon={ChartRelationshipIcon} />} title="No graph yet">
          Connect to a database to see how its tables connect.
        </EmptyState>
      </Panel>
    )
  }

  return (
    <div className="view-in space-y-5">
      <Panel
        title="Schema graph"
        subtitle="Nodes are tables, sized by row count. Solid edges are declared foreign keys; dashed edges were inferred, with thickness showing confidence. Drag a node to rearrange, drag the background to pan, scroll to zoom."
      >
        <div className="overflow-hidden rounded-2xl border border-line bg-surface-strong/70">
          <svg
            ref={svgRef}
            className="graph-svg block w-full cursor-grab touch-none active:cursor-grabbing"
            style={{ height: H }}
            role="img"
            aria-label={`Schema graph: ${graph.nodes.length} tables, ${graph.edges.length} relationships`}
          />
        </div>
        {graph.nodes.length === 0 && <EmptyState title="This database has no tables to draw" />}
        <div className="mt-4">
          {selected ? (
            <TableInfo id={selected} schema={schema} graph={graph} />
          ) : (
            <GraphNotes graph={graph} />
          )}
        </div>
      </Panel>
    </div>
  )
}

function GraphNotes({ graph }: { graph: Graph }) {
  if (graph.components.length <= 1 && graph.orphans.length === 0) return null
  return (
    <div className="flex flex-wrap gap-2">
      {graph.components.length > 1 && <Pill tone="warn">{graph.components.length} disconnected groups</Pill>}
      {graph.orphans.length > 0 && <Pill className="whitespace-normal">unlinked: {graph.orphans.join(', ')}</Pill>}
    </div>
  )
}

function TableInfo({ id, schema, graph }: { id: string; schema: Snapshot | null; graph: Graph }) {
  const t = schema?.tables.find((x) => x.name === id)
  if (!t) return <GraphNotes graph={graph} />
  const rels = (schema?.relationships || []).filter((r) => r.child_table === id || r.parent_table === id)
  return (
    <div className="view-in rounded-2xl border border-line bg-surface-strong/60 p-4">
      <h4 className="m-0 mb-2 text-[13px] font-semibold tracking-[0.06em] text-ink-muted uppercase">
        {t.name} · {num(t.row_count)} rows
      </h4>
      <div className="mb-2 font-mono text-[12px] leading-relaxed">
        {t.columns.map((c, i) => (
          <span key={c.name}>
            {i > 0 && ' · '}
            {c.name} <span className="text-ink-faint">{c.data_type}</span>
          </span>
        ))}
      </div>
      {rels.length > 0 && (
        <div className="font-mono text-[12px]">
          {rels.map((r) => (
            <div key={r.key}>
              {r.key}{' '}
              <span className="text-ink-faint">{r.declared ? 'declared' : `inferred ${r.confidence.toFixed(2)}`}</span>
            </div>
          ))}
        </div>
      )}
      <div className="mt-2">
        <GraphNotes graph={graph} />
      </div>
      <Mono className="mt-2 block text-ink-faint">Drag the node to move it; press another to inspect it.</Mono>
    </div>
  )
}

/** Draws the graph into `svg`; returns a cleanup that detaches every handler. */
function drawGraph(svg: SVGSVGElement, g: Graph, onPick: (id: string) => void): () => void {
  const W = svg.clientWidth || 1000
  svg.setAttribute('viewBox', `0 0 ${W} ${H}`)
  svg.replaceChildren()
  if (!g.nodes.length) return () => {}

  const declaredColor = 'var(--accent)'
  const inferredColor = 'var(--ink-faint)'

  /* Each disconnected group gets its own column of the canvas, so two unrelated clusters do not
     pile on top of each other. */
  const groupOf: Record<string, number> = {}
  g.components.forEach((c, i) => c.forEach((name) => (groupOf[name] = i)))
  const groups = Math.max(1, g.components.length)

  const maxRows = Math.max(1, ...g.nodes.map((n) => n.row_count))
  // A fixed pseudo-random seed keeps the layout stable across redraws.
  let seed = 7
  const rand = () => (seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648

  const nodes: SimNode[] = g.nodes.map((n) => {
    const gi = groupOf[n.id] ?? 0
    const cx = (W * (gi + 0.5)) / groups
    return {
      ...n,
      r: 14 + 18 * Math.sqrt(n.row_count / maxRows),
      x: cx + ((rand() - 0.5) * W) / (groups * 2),
      y: H / 2 + (rand() - 0.5) * H * 0.6,
      cx,
      vx: 0,
      vy: 0,
      fixed: false,
    }
  })
  const index = Object.fromEntries(nodes.map((n) => [n.id, n]))
  const links = g.edges
    .map((e) => ({ ...e, s: index[e.source], t: index[e.target], line: undefined as SVGLineElement | undefined, text: undefined as SVGTextElement | undefined }))
    .filter((l) => l.s && l.t)
  // Self-references are kept on the node, not as edges, so they are drawn as a loop on the node.
  const loops = (g.self_references || [])
    .map((sr) => ({ ...sr, n: index[sr.table], i: 0, path: undefined as SVGPathElement | undefined, text: undefined as SVGTextElement | undefined }))
    .filter((l) => l.n)
  const loopRank: Record<string, number> = {}
  for (const l of loops) l.i = loopRank[l.table] = (loopRank[l.table] ?? -1) + 1

  const SPRING = Math.min(200, Math.max(110, 620 / Math.sqrt(nodes.length)))

  function relax(steps: number) {
    for (let step = 0; step < steps; step++) {
      for (const a of nodes) {
        if (a.fixed) {
          a.vx = a.vy = 0
          continue
        }
        for (const b of nodes) {
          if (a === b) continue
          const dx = a.x - b.x,
            dy = a.y - b.y
          const d2 = Math.max(400, dx * dx + dy * dy)
          const d = Math.sqrt(d2)
          const f = 42000 / d2
          a.vx += (f * dx) / d
          a.vy += (f * dy) / d
        }
        // Pull toward this node's own group column, not the canvas centre.
        a.vx += (a.cx - a.x) * 0.004
        a.vy += (H / 2 - a.y) * 0.004
      }
      for (const l of links) {
        const dx = l.t.x - l.s.x,
          dy = l.t.y - l.s.y
        const d = Math.hypot(dx, dy) || 0.01
        const f = (d - SPRING) * 0.02
        if (!l.s.fixed) {
          l.s.vx += (f * dx) / d
          l.s.vy += (f * dy) / d
        }
        if (!l.t.fixed) {
          l.t.vx -= (f * dx) / d
          l.t.vy -= (f * dy) / d
        }
      }
      for (const n of nodes) {
        if (n.fixed) continue
        n.x = Math.max(n.r + 60, Math.min(W - n.r - 60, n.x + (n.vx *= 0.8)))
        n.y = Math.max(n.r + 26, Math.min(H - n.r - 26, n.y + (n.vy *= 0.8)))
      }
    }
  }
  relax(500)

  /* --- build the scene inside a pannable/zoomable group --- */
  const root = el('g')
  svg.appendChild(root)
  const edgeLayer = el('g'),
    nodeLayer = el('g')
  root.appendChild(edgeLayer)
  root.appendChild(nodeLayer)

  const labelStyle = { fill: 'var(--ink-faint)', fontSize: '9px', pointerEvents: 'none' } as Partial<CSSStyleDeclaration>

  for (const l of links) {
    l.line = el('line', { 'stroke-width': 1 + 2.2 * l.confidence, opacity: 0.85 }, { stroke: l.declared ? declaredColor : inferredColor })
    if (!l.declared) l.line.setAttribute('stroke-dasharray', '5 4')
    const tip = el('title')
    tip.textContent = `${l.relationship?.key ?? l.label} (${l.declared ? 'declared' : 'inferred ' + l.confidence.toFixed(2)})`
    l.line.appendChild(tip)
    l.text = el('text', { 'text-anchor': 'middle' }, labelStyle)
    l.text.textContent = l.label
    edgeLayer.appendChild(l.line)
    edgeLayer.appendChild(l.text)
  }

  for (const l of loops) {
    l.path = el('path', { fill: 'none', 'stroke-width': 1 + 2.2 * l.confidence, opacity: 0.85 }, { stroke: l.declared ? declaredColor : inferredColor })
    if (!l.declared) l.path.setAttribute('stroke-dasharray', '5 4')
    const tip = el('title')
    tip.textContent = `${l.table}.${l.label} (self-reference, ${l.declared ? 'declared' : 'inferred ' + l.confidence.toFixed(2)})`
    l.path.appendChild(tip)
    l.text = el('text', { 'text-anchor': 'start' }, labelStyle)
    l.text.textContent = l.label
    edgeLayer.appendChild(l.path)
    edgeLayer.appendChild(l.text)
  }

  for (const n of nodes) {
    n.group = el('g', {}, { cursor: 'grab' })
    n.circle = el('circle', { r: n.r, 'fill-opacity': 0.22, 'stroke-width': 1.5 }, { fill: 'var(--accent)', stroke: 'var(--accent)' })
    n.text = el('text', { 'text-anchor': 'middle' }, { fill: 'var(--ink)', fontSize: '11px', pointerEvents: 'none' })
    n.text.textContent = n.id
    const tip = el('title')
    tip.textContent = `${n.id}: ${n.row_count.toLocaleString()} rows, ${n.column_count} columns`
    n.circle.appendChild(tip)
    n.group.appendChild(n.circle)
    n.group.appendChild(n.text)
    nodeLayer.appendChild(n.group)
  }

  function paint() {
    for (const l of links) {
      l.line!.setAttribute('x1', String(l.s.x))
      l.line!.setAttribute('y1', String(l.s.y))
      l.line!.setAttribute('x2', String(l.t.x))
      l.line!.setAttribute('y2', String(l.t.y))
      // Offset the label perpendicular to the edge so it clears the line.
      const dx = l.t.x - l.s.x,
        dy = l.t.y - l.s.y
      const d = Math.hypot(dx, dy) || 1
      l.text!.setAttribute('x', String((l.s.x + l.t.x) / 2 + (-dy / d) * 9))
      l.text!.setAttribute('y', String((l.s.y + l.t.y) / 2 + (dx / d) * 9 + 3))
      // Hide the label when the edge is too short to fit it.
      l.text!.style.display = d < 90 ? 'none' : ''
    }
    for (const l of loops) {
      const { x, y, r } = l.n,
        k = 34 + r * 0.5 + l.i * 14
      const ax = x + r * 0.45,
        ay = y - r * 0.89,
        bx = x + r * 0.89,
        by = y - r * 0.45
      l.path!.setAttribute('d', `M${ax},${ay} C${ax + k * 0.3},${ay - k} ${bx + k},${by - k * 0.3} ${bx},${by}`)
      l.text!.setAttribute('x', String(x + r * 0.7 + k * 0.55))
      l.text!.setAttribute('y', String(y - r * 0.7 - k * 0.55))
    }
    for (const n of nodes) {
      n.circle!.setAttribute('cx', String(n.x))
      n.circle!.setAttribute('cy', String(n.y))
      n.text!.setAttribute('x', String(n.x))
      n.text!.setAttribute('y', String(n.y + n.r + 14))
    }
  }
  paint()

  /* --- pan and zoom --- */
  const view = { x: 0, y: 0, k: 1 }
  const applyView = () => root.setAttribute('transform', `translate(${view.x} ${view.y}) scale(${view.k})`)

  function toLocal(e: { clientX: number; clientY: number }) {
    const box = svg.getBoundingClientRect()
    return { x: ((e.clientX - box.left) * W) / box.width, y: ((e.clientY - box.top) * H) / box.height }
  }

  const onWheel = (e: WheelEvent) => {
    e.preventDefault()
    const pt = toLocal(e)
    const k = Math.max(0.35, Math.min(3, view.k * (e.deltaY < 0 ? 1.12 : 1 / 1.12)))
    view.x = pt.x - (pt.x - view.x) * (k / view.k)
    view.y = pt.y - (pt.y - view.y) * (k / view.k)
    view.k = k
    applyView()
  }

  let dragging: SimNode | null = null
  let panning: { x: number; y: number } | null = null

  const onDown = (e: PointerEvent) => {
    const pt = toLocal(e)
    const hit = nodes.find((n) => {
      const gx = (pt.x - view.x) / view.k,
        gy = (pt.y - view.y) / view.k
      return Math.hypot(gx - n.x, gy - n.y) <= n.r + 4
    })
    if (hit) {
      dragging = hit
      hit.fixed = true
      hit.group!.style.cursor = 'grabbing'
      onPick(hit.id)
    } else {
      panning = { x: pt.x - view.x, y: pt.y - view.y }
    }
    svg.setPointerCapture(e.pointerId)
  }

  const onMove = (e: PointerEvent) => {
    if (!dragging && !panning) return
    const pt = toLocal(e)
    if (dragging) {
      const r = dragging.r
      dragging.x = Math.max(r + 60, Math.min(W - r - 60, (pt.x - view.x) / view.k))
      dragging.y = Math.max(r + 26, Math.min(H - r - 26, (pt.y - view.y) / view.k))
      relax(12)
      paint()
    } else if (panning) {
      view.x = pt.x - panning.x
      view.y = pt.y - panning.y
      applyView()
    }
  }

  const onUp = (e: PointerEvent) => {
    if (dragging) {
      dragging.fixed = false
      dragging.group!.style.cursor = 'grab'
      dragging = null
    }
    panning = null
    try {
      svg.releasePointerCapture(e.pointerId)
    } catch {
      /* already released */
    }
  }

  svg.addEventListener('wheel', onWheel, { passive: false })
  svg.addEventListener('pointerdown', onDown)
  svg.addEventListener('pointermove', onMove)
  svg.addEventListener('pointerup', onUp)
  svg.addEventListener('pointercancel', onUp)

  return () => {
    svg.removeEventListener('wheel', onWheel)
    svg.removeEventListener('pointerdown', onDown)
    svg.removeEventListener('pointermove', onMove)
    svg.removeEventListener('pointerup', onUp)
    svg.removeEventListener('pointercancel', onUp)
  }
}
