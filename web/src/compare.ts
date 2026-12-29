import type { TraceEvent } from "./types";

export interface DiffRow {
  id: string;
  kind: "chunk" | "document";
  rankA: number | null;
  rankB: number | null;
  rankChange: number | null;
  presence: "both" | "only A" | "only B";
}

export interface StageLatency {
  stage: string;
  msA: number | null;
  msB: number | null;
}

export interface TraceDiff {
  rows: DiffRow[];
  latency: StageLatency[];
}

export function diffTraces(eventsA: TraceEvent[], eventsB: TraceEvent[]): TraceDiff {
  const ranksA = collectRanks(eventsA);
  const ranksB = collectRanks(eventsB);
  const ids = new Set([...ranksA.keys(), ...ranksB.keys()]);
  const rows = [...ids]
    .sort()
    .map((id) => {
      const left = ranksA.get(id);
      const right = ranksB.get(id);
      const rankA = left?.rank ?? null;
      const rankB = right?.rank ?? null;
      return {
        id,
        kind: left?.kind ?? right?.kind ?? "chunk",
        rankA,
        rankB,
        rankChange: rankA !== null && rankB !== null ? rankB - rankA : null,
        presence: left && right ? "both" : left ? "only A" : "only B",
      } satisfies DiffRow;
    });
  const stages = new Set([...stageLatency(eventsA).keys(), ...stageLatency(eventsB).keys()]);
  const latencyA = stageLatency(eventsA);
  const latencyB = stageLatency(eventsB);
  return {
    rows,
    latency: [...stages].sort().map((stage) => ({
      stage,
      msA: latencyA.get(stage) ?? null,
      msB: latencyB.get(stage) ?? null,
    })),
  };
}

function collectRanks(
  events: TraceEvent[],
): Map<string, { rank: number; kind: "chunk" | "document" }> {
  const found = new Map<string, { rank: number; kind: "chunk" | "document" }>();
  const batches = events.filter((event) => event.event_type === "candidate_batch");
  const fusion = batches.filter((event) => event.payload.channel === "fusion");
  for (const event of batches) {
    rememberCandidates(found, event);
  }
  if (fusion.length === 0) {
    return found;
  }
  const fused = new Map<string, { rank: number; kind: "chunk" | "document" }>();
  for (const event of fusion) {
    rememberCandidates(fused, event);
  }
  for (const [id, value] of fused) {
    found.set(id, value);
  }
  return found;
}

function rememberCandidates(
  found: Map<string, { rank: number; kind: "chunk" | "document" }>,
  event: TraceEvent,
): void {
  const candidates = event.payload.candidates;
  if (!Array.isArray(candidates)) {
    return;
  }
  for (const candidate of candidates) {
    if (!isRecord(candidate) || typeof candidate.rank !== "number") {
      continue;
    }
    if (typeof candidate.chunk_id === "string" && candidate.chunk_id) {
      remember(found, candidate.chunk_id, candidate.rank, "chunk");
    }
    if (typeof candidate.document_id === "string" && candidate.document_id) {
      remember(found, candidate.document_id, candidate.rank, "document");
    }
  }
}

function remember(
  found: Map<string, { rank: number; kind: "chunk" | "document" }>,
  id: string,
  rank: number,
  kind: "chunk" | "document",
): void {
  const current = found.get(id);
  if (!current || rank < current.rank) {
    found.set(id, { rank, kind });
  }
}

function stageLatency(events: TraceEvent[]): Map<string, number> {
  const totals = new Map<string, number>();
  for (const event of events) {
    const duration =
      typeof event.duration_ms === "number"
        ? event.duration_ms
        : typeof event.payload.duration_ms === "number"
          ? event.payload.duration_ms
          : null;
    if (duration === null) {
      continue;
    }
    totals.set(event.stage, (totals.get(event.stage) ?? 0) + duration);
  }
  return totals;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}
