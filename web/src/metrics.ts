import type { TraceEvent } from "./types";

export interface MetricStrip {
  stageMs: number;
  candidates: number;
  channels: string;
  kept: number;
  rejected: number;
  abstained: boolean;
  variant: string | null;
  action: string | null;
  internalAction: string | null;
}

export function summarize(
  events: TraceEvent[],
  answer: string | null,
): MetricStrip {
  let stageMs = 0;
  let candidates = 0;
  let kept = 0;
  let rejected = 0;
  let abstained = false;
  let variant: string | null = null;
  let action: string | null = null;
  let internalAction: string | null = null;
  const channels: string[] = [];
  for (const event of events) {
    if (typeof event.duration_ms === "number") {
      stageMs += event.duration_ms;
    }
    const payload = event.payload;
    if (typeof payload.variant === "string" && payload.variant) {
      variant = payload.variant;
    }
    if (event.event_type === "candidate_batch") {
      const rows = payload.candidates;
      candidates += Array.isArray(rows) ? rows.length : 0;
      if (typeof payload.channel === "string") {
        channels.push(payload.channel);
      }
    }
    if (event.event_type === "retrieval_completed" && typeof payload.returned === "number") {
      candidates = Math.max(candidates, payload.returned);
    }
    if (event.event_type === "fusion_completed" && isRecord(payload.channels)) {
      channels.push(...Object.keys(payload.channels));
    }
    if (event.event_type === "reranking_completed" && Array.isArray(payload.output)) {
      for (const item of payload.output) {
        if (!isRecord(item)) {
          continue;
        }
        if (item.kept === true) {
          kept += 1;
        } else if (item.kept === false) {
          rejected += 1;
        }
      }
    }
    if (event.event_type === "context_assembled") {
      const passages = payload.passages;
      if (Array.isArray(passages) && passages.length === 0) {
        abstained = true;
      }
    }
    if (event.event_type === "generation_completed") {
      if (typeof payload.action === "string" && payload.action) {
        action = payload.action;
      }
      if (typeof payload.internal_action === "string" && payload.internal_action) {
        internalAction = payload.internal_action;
      }
      if (payload.action === "abstain" || payload.action === "login_required") {
        abstained = true;
      }
      if (payload.internal_action === "role_restricted") {
        abstained = true;
      }
    }
  }
  void answer;
  return {
    stageMs: Math.round(stageMs),
    candidates,
    channels: [...new Set(channels)].join(", ") || "none",
    kept,
    rejected,
    abstained,
    variant,
    action,
    internalAction,
  };
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}
