import {
  getGraph,
  getTrace,
  listTraces,
  MissingGraphError,
  streamEvents,
  submitRun,
} from "./api";
import { diffTraces } from "./compare";
import { mountGraph, type GraphSelection } from "./graphView";
import { summarize } from "./metrics";
import type { GraphNode, GraphView, TraceEvent, TraceSummary } from "./types";

const boards = document.querySelector<HTMLElement>("#boards");
const compare = document.querySelector<HTMLInputElement>("#compare");
const runForm = document.querySelector<HTMLFormElement>("#run-form");
const runStatus = document.querySelector<HTMLElement>("#run-status");

if (!boards || !compare || !runForm || !runStatus) {
  throw new Error("Inspector page is missing its root elements.");
}

const compareToggle = compare;

const diffHost = document.createElement("section");
diffHost.id = "compare-diff";
diffHost.hidden = true;
boards.after(diffHost);

const panels = [createBoard(boards, "A"), createBoard(boards, "B")];

compare.addEventListener("change", () => {
  boards.classList.toggle("comparing", compare.checked);
  panels[1].root.hidden = !compare.checked;
  renderDiff();
});

runForm.addEventListener("submit", (event) => {
  event.preventDefault();
  const query = new FormData(runForm).get("query");
  if (typeof query !== "string" || !query.trim()) {
    return;
  }
  runStatus.textContent = "Submitting…";
  void submitRun(query.trim())
    .then(async (body) => {
      runStatus.textContent = `Submitted ${body.trace_id}`;
      await refreshLists(body.trace_id);
      await panels[0].load(body.trace_id);
    })
    .catch((error: unknown) => {
      runStatus.textContent = error instanceof Error ? error.message : "Run failed.";
    });
});

void refreshLists(null);

function createBoard(parent: HTMLElement, name: string) {
  const root = document.createElement("section");
  root.className = "board";
  root.innerHTML = `
    <label>Trace ${name}<select></select></label>
    <div class="metrics"></div>
    <div class="timeline">
      <input type="range" min="0" value="0" />
      <ol></ol>
    </div>
    <div class="graph"></div>
    <section class="evidence"><h2>Evidence</h2><pre>Select an event or node.</pre></section>
    <section class="run" hidden>
      <h2>Inspector run</h2>
      <p class="query"></p>
      <p class="answer"></p>
      <ul></ul>
    </section>
  `;
  parent.append(root);
  if (name === "B") {
    root.hidden = true;
  }
  const select = requiredElement(root.querySelector<HTMLSelectElement>("select"));
  const metrics = requiredElement(root.querySelector<HTMLElement>(".metrics"));
  const range = requiredElement(root.querySelector<HTMLInputElement>("input[type='range']"));
  const list = requiredElement(root.querySelector<HTMLOListElement>("ol"));
  const graphHost = requiredElement(root.querySelector<HTMLElement>(".graph"));
  const evidence = requiredElement(root.querySelector<HTMLElement>("pre"));
  const run = requiredElement(root.querySelector<HTMLElement>(".run"));
  let events: TraceEvent[] = [];
  let stream: AbortController | null = null;
  let graph: { destroy: () => void } | null = null;

  select.addEventListener("change", () => {
    if (select.value) {
      void load(select.value);
    }
  });
  range.addEventListener("input", () => {
    const index = Number(range.value);
    showEvent(index);
    void draw(select.value, events[index]?.sequence);
  });

  async function load(traceId: string): Promise<void> {
    stream?.abort();
    stream = new AbortController();
    select.value = traceId;
    const detail = await getTrace(traceId);
    events = [...detail.events].sort((left, right) => left.sequence - right.sequence);
    renderRun(run, detail.run);
    renderTimeline();
    if (events.length === 0) {
      await draw(traceId);
    } else {
      showEvent(events.length - 1);
      await draw(traceId, events[events.length - 1]?.sequence);
    }
    void watchRun(traceId, stream.signal);
    renderDiff();
    void streamEvents(traceId, null, (event) => {
      if (events.some((item) => item.event_id === event.event_id)) {
        return;
      }
      events.push(event);
      events.sort((left, right) => left.sequence - right.sequence);
      renderTimeline();
      showEvent(events.length - 1);
      void draw(traceId, events.at(-1)?.sequence);
      renderDiff();
    }, stream.signal).catch((error: unknown) => {
      if (error instanceof DOMException && error.name === "AbortError") {
        return;
      }
    });
  }

  async function watchRun(traceId: string, signal: AbortSignal): Promise<void> {
    while (!signal.aborted) {
      const detail = await getTrace(traceId);
      if (signal.aborted) {
        return;
      }
      renderRun(run, detail.run);
      if (!detail.run || detail.run.status !== "submitted") {
        return;
      }
      await new Promise((resolve) => {
        setTimeout(resolve, 400);
      });
    }
  }

  function renderTimeline(): void {
    range.max = String(Math.max(events.length - 1, 0));
    list.replaceChildren();
    events.forEach((event, index) => {
      const item = document.createElement("li");
      item.textContent = `${event.sequence} ${event.event_type} ${event.stage} ${event.status}`;
      item.addEventListener("click", () => {
        range.value = String(index);
        showEvent(index);
        void draw(select.value, event.sequence);
      });
      list.append(item);
    });
  }

  function showEvent(index: number): void {
    const event = events[index];
    if (!event) {
      return;
    }
    range.value = String(index);
    for (const item of Array.from(list.querySelectorAll("li"))) {
      item.removeAttribute("aria-current");
    }
    list.children[index]?.setAttribute("aria-current", "true");
    const slice = events.slice(0, index + 1);
    const answer = run.querySelector(".answer")?.textContent ?? null;
    const strip = summarize(slice, answer);
    metrics.replaceChildren();
    for (const [label, value] of [
      ["stage ms", String(strip.stageMs)],
      ["candidates", String(strip.candidates)],
      ["channels", strip.channels],
      ["kept", String(strip.kept)],
      ["rejected", String(strip.rejected)],
      ["abstained", strip.abstained ? "yes" : "no"],
      ["action", strip.action ?? "none"],
      ["internal_action", strip.internalAction ?? "none"],
      ["variant", strip.variant ?? "none"],
    ]) {
      const chip = document.createElement("span");
      chip.dataset.label = label;
      chip.textContent = value;
      metrics.append(chip);
    }
    evidence.textContent = JSON.stringify(eventPayload(event), null, 2);
  }

  async function draw(traceId: string, throughSequence?: number): Promise<void> {
    let view: GraphView;
    try {
      view = await getGraph(traceId, throughSequence);
    } catch (error) {
      if (!(error instanceof MissingGraphError)) {
        evidence.textContent = error instanceof Error ? error.message : "Graph failed.";
        return;
      }
      view = emptyQueryGraph();
    }
    graph?.destroy();
    graph = mountGraph(graphHost, view, (selection) => {
      evidence.textContent = JSON.stringify(selectionFields(selection), null, 2);
    });
  }

  return {
    root,
    load,
    select,
    events: () => events,
  };
}

function renderDiff(): void {
  if (!compareToggle.checked) {
    diffHost.hidden = true;
    diffHost.replaceChildren();
    return;
  }
  const left = panels[0].events();
  const right = panels[1].events();
  diffHost.hidden = false;
  if (left.length === 0 || right.length === 0) {
    diffHost.textContent = "Select two stored traces to compare IDs, ranks, and latency.";
    return;
  }
  const diff = diffTraces(left, right);
  const rankTable = document.createElement("table");
  rankTable.innerHTML =
    "<caption>ID and rank diff</caption><thead><tr><th>ID</th><th>kind</th><th>rank A</th><th>rank B</th><th>rank change</th><th>presence</th></tr></thead>";
  const rankBody = document.createElement("tbody");
  for (const row of diff.rows) {
    const tr = document.createElement("tr");
    tr.innerHTML = `<td>${escapeHtml(row.id)}</td><td>${row.kind}</td><td>${showRank(row.rankA)}</td><td>${showRank(row.rankB)}</td><td>${showRank(row.rankChange)}</td><td>${row.presence}</td>`;
    rankBody.append(tr);
  }
  rankTable.append(rankBody);
  const latencyTable = document.createElement("table");
  latencyTable.innerHTML =
    "<caption>Per-stage latency</caption><thead><tr><th>stage</th><th>A ms</th><th>B ms</th></tr></thead>";
  const latencyBody = document.createElement("tbody");
  for (const row of diff.latency) {
    const tr = document.createElement("tr");
    tr.innerHTML = `<td>${escapeHtml(row.stage)}</td><td>${showRank(row.msA)}</td><td>${showRank(row.msB)}</td>`;
    latencyBody.append(tr);
  }
  latencyTable.append(latencyBody);
  diffHost.replaceChildren(rankTable, latencyTable);
}

function showRank(value: number | null): string {
  return value === null ? "—" : String(Math.round(value * 100) / 100);
}

function escapeHtml(value: string): string {
  return value
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

async function refreshLists(prefer: string | null): Promise<void> {
  const traces = await listTraces();
  for (const panel of panels) {
    const current = prefer ?? panel.select.value;
    panel.select.replaceChildren(new Option("Select a trace", ""));
    for (const trace of traces) {
      panel.select.append(optionFor(trace));
    }
    if (current) {
      panel.select.value = current;
    }
  }
}

function requiredElement<T>(value: T | null): T {
  if (value === null) {
    throw new Error("Trace board is incomplete.");
  }
  return value;
}

function optionFor(trace: TraceSummary): HTMLOptionElement {
  const suffix = trace.inspector_run ? " inspector run" : "";
  const failed = trace.failed ? " failed" : "";
  return new Option(`${trace.trace_id}${suffix}${failed}`, trace.trace_id);
}

function renderRun(section: HTMLElement, run: TraceDetailRun | null): void {
  const query = section.querySelector(".query");
  const answer = section.querySelector(".answer");
  const list = section.querySelector("ul");
  if (!query || !answer || !list) {
    return;
  }
  if (!run) {
    section.hidden = true;
    query.textContent = "";
    answer.textContent = "";
    list.replaceChildren();
    return;
  }
  section.hidden = false;
  query.textContent = `Query: ${run.query}`;
  answer.textContent = run.answer ?? "";
  list.replaceChildren();
  for (const citation of run.citations) {
    const item = document.createElement("li");
    const title = typeof citation.title === "string" ? citation.title : "";
    const documentId = typeof citation.document_id === "string" ? citation.document_id : "";
    item.textContent = [documentId, title].filter(Boolean).join(" — ");
    list.append(item);
  }
}

type TraceDetailRun = NonNullable<Awaited<ReturnType<typeof getTrace>>["run"]>;

function eventPayload(event: TraceEvent): Record<string, unknown> {
  return {
    event_type: event.event_type,
    stage: event.stage,
    status: event.status,
    sequence: event.sequence,
    duration_ms: event.duration_ms,
    payload: event.payload,
  };
}

function emptyQueryGraph(): GraphView {
  return {
    nodes: [{ id: "query", kind: "query", label: "query" }],
    edges: [],
  };
}

function selectionFields(selection: GraphSelection): Record<string, unknown> {
  if (selection.type === "edge") {
    const edge = selection.edge;
    return {
      kind: edge.kind,
      source: edge.source,
      target: edge.target,
      relation: edge.relation ?? null,
      rank: edge.rank ?? null,
      kept: edge.kept ?? null,
      verified: edge.verified ?? null,
      label: edge.label ?? null,
    };
  }
  return nodeFields(selection.node);
}

function nodeFields(node: GraphNode): Record<string, unknown> {
  return {
    id: node.id,
    kind: node.kind,
    label: node.label,
    excluded: node.excluded ?? false,
    exclusion: node.exclusion ?? null,
    in_context: node.in_context ?? false,
    cited: node.cited ?? false,
    chunk_id: node.chunk_id,
    document_id: node.document_id,
    heading: node.heading,
    rank: node.rank,
    score: node.score,
    intent: node.intent,
    action: node.action,
    internal_action: node.internal_action ?? null,
    restricted_probe: node.restricted_probe ?? null,
    channels: node.channel_badge ?? node.channels ?? null,
    programme: node.programme ?? null,
    section_id: node.section_id ?? null,
    parent: node.parent ?? null,
  };
}
