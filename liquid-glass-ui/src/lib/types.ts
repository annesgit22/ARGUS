/**
 * The JSON both ARGUS backends return, typed from the Python that produces it
 * (argus/models.py, argus/agents/schema_graph.py, argus/orchestrator.py, argus/agents/memory.py,
 * argus/web/app.py, demo/backend.py). Nothing here is invented: every field is read from there.
 */

export type Job = {
  running: boolean
  message: string
  fraction: number
  error: string | null
  result?: Record<string, unknown> | null
}

export type KnownDatabase = {
  database_id: string
  dialect: string
  url: string | null
  fingerprint: string | null
  first_seen_at: string | null
  last_explored_at: string | null
  exploration_count: number
  hypothesis_count: number
}

export type Column = {
  table: string
  name: string
  data_type: string
  nullable: boolean
  is_primary_key: boolean
  is_unique: boolean
  row_count: number
  null_count: number
  distinct_count: number
  distinct_is_exact: boolean
  min_value: string | null
  max_value: string | null
  example_values: unknown[]
  null_fraction: number
  distinct_fraction: number
}

export type Table = {
  name: string
  schema: string | null
  qualified_name: string
  row_count: number
  primary_key: string[]
  unique_constraints: string[][]
  fingerprint: string
  columns: Column[]
}

export type Relationship = {
  key: string
  child_table: string
  child_column: string
  parent_table: string
  parent_column: string
  confidence: number
  declared: boolean
  sources: string[]
  inclusion: number | null
  parent_uniqueness: number | null
  name_similarity: number | null
  sampled: boolean
  notes: string
}

export type Snapshot = {
  database_id: string
  dialect: string
  fingerprint: string
  explored_at: string
  duration_seconds: number
  table_count: number
  column_count: number
  relationship_count: number
  tables: Table[]
  relationships: Relationship[]
}

export type GraphNode = {
  id: string
  row_count: number
  column_count: number
  primary_key: string[]
  degree: number
  self_reference_count: number
}

export type GraphEdge = {
  source: string
  target: string
  confidence: number
  declared: boolean
  label: string
  relationship: Relationship
}

export type SelfReference = {
  table: string
  confidence: number
  declared: boolean
  label: string
}

export type Graph = {
  nodes: GraphNode[]
  edges: GraphEdge[]
  self_references: SelfReference[]
  components: string[][]
  orphans: string[]
}

export type HypothesisStatus = 'proposed' | 'confirmed' | 'refuted' | 'stale'

export type Hypothesis = {
  id: number | null
  database_id: string
  kind: string
  subject: string
  statement: Record<string, unknown>
  confidence: number
  status: HypothesisStatus | string
  evidence: string[]
  confirmations: number
  refutations: number
  created_at: string
  updated_at: string
}

export type MemoryStats = {
  database_id: string
  by_status: Record<string, number>
  by_kind: Record<string, number>
  total_hypotheses: number
  queries_run: number
  queries_succeeded: number
  success_rate: number | null
  exploration_count: number
  last_explored_at: string | null
}

export type QueryLogEntry = {
  id: number
  question: string
  sql: string | null
  succeeded: boolean
  attempts: number
  error: string | null
  tables_used: string[]
  created_at: string
}

export type PipelineDescription = {
  nodes: string[]
  edges: { source: string; target: string; condition?: string | null }[]
  [k: string]: unknown
}

export type DriftMode = { mode: string; reason: string }

export type Knowledge = {
  database_id: string
  dialect: string
  stats: MemoryStats
  snapshot: {
    row_total?: number
    declared_relationships?: number
    inferred_relationships?: number
    [k: string]: unknown
  } | null
  graph: Graph | null
  hypotheses: Hypothesis[]
  by_kind: Record<string, number>
  by_status: Record<string, number>
  recent_queries: QueryLogEntry[]
  pipeline: PipelineDescription
  drift_mode: DriftMode
  llm_available: boolean
  llm_model: string
}

export type DriftReport = {
  database_id: string
  changed: boolean
  summary: string
  previous_fingerprint: string | null
  current_fingerprint: string | null
  added_tables: string[]
  dropped_tables: string[]
  added_columns: string[]
  dropped_columns: string[]
  changed_columns: { table: string; column?: string | null; change: string }[]
  invalidated_hypotheses: number[]
  checked_at: string
  /** Demo backend, on events pushed by the listener. */
  trigger?: string
}

export type TraceNode = {
  node: string
  duration_seconds: number
  ok: boolean
  note: string
  error: string | null
}

export type Attempt = {
  attempt: number
  sql: string | null
  succeeded?: boolean
  error?: string | null
  [k: string]: unknown
}

export type RetrievedContext = {
  question: string
  tables: string[]
  seed_tables: string[]
  expanded_tables: string[]
  scores: Record<string, number>
  relationships: Relationship[]
  join_paths: unknown[]
}

export type Answer = {
  question: string
  database_id: string
  sql: string | null
  reasoning: string
  join_path: string
  assumptions: string[]
  tables_used: string[]
  columns: string[]
  rows: unknown[][]
  row_count: number
  truncated: boolean
  confidence: number
  succeeded: boolean
  error: string | null
  attempt_count: number
  attempts: Attempt[]
  context: RetrievedContext | null
  drift: DriftReport | null
  trace: { nodes?: TraceNode[]; duration_seconds?: number; failed_node?: string | null }
  confirmed_subjects: string[]
  refuted_subjects: string[]
}

export type RelationshipExplanation = {
  relationship: Relationship
  hypothesis: Hypothesis | null
}

/* -------------------------------------------------------------- main backend */

export type ArgusStatus = {
  connected: boolean
  database_id: string | null
  dialect: string | null
  llm_available: boolean
  llm_model: string
  drift_mode: DriftMode | null
  job: Job
  known_databases: KnownDatabase[]
}

/* -------------------------------------------------------------- demo backend */

export type DemoStatus = {
  connected: boolean
  current_url: string | null
  table_count: number
  rel_count: number
  job: Job
  known_databases: KnownDatabase[]
}

export type TableDetail = {
  table: Table
  relationships: Relationship[]
  neighbours: string[]
}

export type DemoMemory = {
  stats: MemoryStats
  hypotheses: Hypothesis[]
}

export type GraphAnalytics = {
  components: string[][]
  orphans: string[]
  top_connected: { table: string; degree: number; row_count: number }[]
  component_count: number
  orphan_count: number
}

export type JoinPathResult =
  | { found: false; source: string; target: string }
  | { found: true; tables: string[]; confidence: number; description: string; edges: Relationship[] }

export type DemoEvent =
  | { type: 'monitor_status' | 'monitor_start'; mode?: string; message?: string }
  | { type: 'ddl_notify'; message?: string; change?: unknown }
  | { type: 'drift_event'; report?: DriftReport }
  | { type: 'schema_refresh'; message?: string }
  | { type: string; [k: string]: unknown }
