export interface TraceSummary {
  trace_id: string;
  first_seen: string;
  last_seen: string;
  event_count: number;
  failed: boolean;
  inspector_run: boolean;
}

export interface TraceEvent {
  schema_version?: string;
  event_id: string;
  trace_id: string;
  sequence: number;
  timestamp: string;
  stage: string;
  event_type: string;
  status: string;
  duration_ms: number | null;
  kb_label?: string | null;
  payload: Record<string, unknown>;
}

export interface InspectorRun {
  trace_id: string;
  created_at: string;
  query: string;
  answer: string | null;
  citations: Array<Record<string, unknown>>;
  status: string;
  action?: string | null;
}

export interface TraceDetail {
  trace_id: string;
  events: TraceEvent[];
  run: InspectorRun | null;
  query?: string | null;
  answer?: string | null;
  citations?: Array<Record<string, unknown>>;
}

export interface GraphNode {
  id: string;
  kind?: string;
  label?: string;
  parent?: string;
  excluded?: boolean;
  exclusion?: string;
  in_context?: boolean;
  cited?: boolean;
  chunk_id?: string;
  document_id?: string;
  heading?: string;
  rank?: number;
  score?: number;
  intent?: string;
  action?: string;
  internal_action?: string;
  restricted_probe?: boolean;
  channels?: string[];
  channel_badge?: string;
  programme?: string;
  section_id?: string;
  language?: string;
}

export interface GraphEdge {
  source: string;
  target: string;
  kind: string;
  rank?: number;
  relation?: string;
  kept?: boolean;
  verified?: boolean;
  label?: string;
}

export interface GraphView {
  nodes: GraphNode[];
  edges: GraphEdge[];
}
