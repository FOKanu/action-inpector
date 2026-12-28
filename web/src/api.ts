import type { GraphView, TraceDetail, TraceEvent, TraceSummary } from "./types";

export async function listTraces(): Promise<TraceSummary[]> {
  const response = await fetch("/traces");
  if (!response.ok) {
    throw new Error(`Trace list failed (${response.status}).`);
  }
  const body = (await response.json()) as { traces: TraceSummary[] };
  return body.traces;
}

export async function getTrace(traceId: string): Promise<TraceDetail> {
  const response = await fetch(`/traces/${encodeURIComponent(traceId)}`);
  if (!response.ok) {
    throw new Error(`Trace ${traceId} failed (${response.status}).`);
  }
  return (await response.json()) as TraceDetail;
}

export class MissingGraphError extends Error {
  constructor() {
    super("Graph is not ready.");
    this.name = "MissingGraphError";
  }
}

export async function getGraph(
  traceId: string,
  throughSequence?: number,
): Promise<GraphView> {
  const params = new URLSearchParams();
  if (throughSequence !== undefined) {
    params.set("through_sequence", String(throughSequence));
  }
  const query = params.size > 0 ? `?${params.toString()}` : "";
  const response = await fetch(`/traces/${encodeURIComponent(traceId)}/graph${query}`);
  if (response.status === 404) {
    throw new MissingGraphError();
  }
  if (!response.ok) {
    throw new Error(`Graph ${traceId} failed (${response.status}).`);
  }
  return (await response.json()) as GraphView;
}

export async function submitRun(
  query: string,
): Promise<{ trace_id: string; status: string }> {
  const response = await fetch("/runs", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ query }),
  });
  if (!response.ok) {
    throw new Error(`Run failed (${response.status}).`);
  }
  return (await response.json()) as { trace_id: string; status: string };
}

export async function streamEvents(
  traceId: string,
  after: number | null,
  onEvent: (event: TraceEvent) => void,
  signal: AbortSignal,
): Promise<void> {
  const headers: HeadersInit = {};
  if (after !== null) {
    headers["Last-Event-ID"] = String(after);
  }
  const response = await fetch(`/traces/${encodeURIComponent(traceId)}/events`, {
    headers,
    signal,
  });
  if (!response.ok || response.body === null) {
    throw new Error(`Event stream failed (${response.status}).`);
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  while (true) {
    const chunk = await reader.read();
    if (chunk.done) {
      return;
    }
    buffer += decoder.decode(chunk.value, { stream: true });
    const frames = buffer.split("\n\n");
    buffer = frames.pop() ?? "";
    for (const frame of frames) {
      const parsed = parseFrame(frame);
      if (parsed.eventName === "end") {
        return;
      }
      if (parsed.data) {
        onEvent(JSON.parse(parsed.data) as TraceEvent);
      }
    }
  }
}

function parseFrame(frame: string): { eventName: string; data: string } {
  let eventName = "message";
  const data: string[] = [];
  for (const line of frame.split("\n")) {
    if (line.startsWith("event:")) {
      eventName = line.slice(6).trim();
    } else if (line.startsWith("data:")) {
      data.push(line.slice(5).trim());
    }
  }
  return { eventName, data: data.join("\n") };
}
