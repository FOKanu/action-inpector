import cytoscape, { type Core, type StylesheetJson } from "cytoscape";

import type { GraphEdge, GraphNode, GraphView } from "./types";

export type GraphSelection =
  | { type: "node"; node: GraphNode }
  | { type: "edge"; edge: GraphEdge };

export function mountGraph(
  container: HTMLElement,
  graph: GraphView,
  onSelect: (selection: GraphSelection) => void,
): Core {
  const nodes = graph.nodes.map((node) => {
    const cue = visualCue(node);
    return {
      data: {
        id: node.id,
        kind: node.kind ?? "node",
        label: node.label ?? node.id,
        excluded: node.excluded ? 1 : 0,
        exclusion: node.exclusion ?? "",
        in_context: node.in_context ? 1 : 0,
        cited: node.cited ? 1 : 0,
        chunk_id: node.chunk_id ?? "",
        document_id: node.document_id ?? "",
        heading: node.heading ?? "",
        rank: node.rank ?? "",
        score: node.score ?? "",
        intent: node.intent ?? "",
        action: node.action ?? "",
        shape: cue.shape,
        borderStyle: cue.border,
        badge: cue.badge,
        badgeLabel: `${cue.badge}\n${node.label ?? node.id}`,
      },
    };
  });
  const edges = graph.edges.map((edge, index) => ({
    data: {
      id: `e${index}`,
      source: edge.source,
      target: edge.target,
      kind: edge.kind,
      relation: edge.relation ?? "",
      rank: edge.rank ?? "",
      kept: edge.kept === undefined ? "" : edge.kept ? 1 : 0,
    },
  }));
  const cy = cytoscape({
    container,
    elements: [...nodes, ...edges],
    layout: { name: "cose", animate: false, padding: 16 },
    userPanningEnabled: true,
    userZoomingEnabled: true,
    autoungrabify: false,
    style: [
      {
        selector: "node",
        style: {
          label: "data(badgeLabel)",
          shape: "data(shape)",
          "border-style": "data(borderStyle)",
          "border-width": 3,
          "border-color": "#1f2937",
          "background-color": "#f8fafc",
          "text-wrap": "wrap",
          "text-max-width": "110px",
          "font-size": "10px",
          width: 42,
          height: 42,
        },
      },
      {
        selector: "node[kind = 'chunk'][in_context = 1]",
        style: { "background-color": "#dcfce7" },
      },
      {
        selector: "node[excluded = 1]",
        style: { "background-color": "#fee2e2" },
      },
      {
        selector: "node[cited = 1]",
        style: { "background-color": "#dbeafe" },
      },
      {
        selector: "node:selected",
        style: {
          shape: "star",
          "border-style": "double",
          "border-width": 5,
          label: "data(selectedLabel)",
        },
      },
      {
        selector: "edge",
        style: {
          width: 2,
          "line-color": "#334155",
          "line-style": "solid",
          "target-arrow-shape": "triangle",
          "target-arrow-color": "#334155",
          "curve-style": "bezier",
          label: "data(kind)",
          "font-size": "9px",
        },
      },
      {
        selector: "edge[kind = 'graph_expanded']",
        style: { "line-style": "dashed", label: "graph" },
      },
      {
        selector: "edge:selected",
        style: {
          width: 4,
          "line-style": "dotted",
          label: "selected",
        },
      },
    ] as StylesheetJson,
  });
  cy.nodes().forEach((node) => {
    node.data("selectedLabel", `selected\n${node.data("badge")}\n${node.data("label")}`);
  });
  cy.on("tap", "node", (event) => {
    onSelect({ type: "node", node: nodeFromData(event.target.data()) });
  });
  cy.on("tap", "edge", (event) => {
    const data = event.target.data() as Record<string, unknown>;
    onSelect({
      type: "edge",
      edge: {
        source: String(data.source ?? ""),
        target: String(data.target ?? ""),
        kind: String(data.kind ?? ""),
        relation: data.relation ? String(data.relation) : undefined,
        rank: data.rank === "" || data.rank === undefined ? undefined : Number(data.rank),
        kept: data.kept === "" || data.kept === undefined ? undefined : data.kept === 1,
      },
    });
  });
  return cy;
}

function nodeFromData(data: Record<string, unknown>): GraphNode {
  return {
    id: String(data.id ?? ""),
    kind: data.kind ? String(data.kind) : undefined,
    label: data.label ? String(data.label) : undefined,
    excluded: data.excluded === 1,
    exclusion: data.exclusion ? String(data.exclusion) : undefined,
    in_context: data.in_context === 1,
    cited: data.cited === 1,
    chunk_id: data.chunk_id ? String(data.chunk_id) : undefined,
    document_id: data.document_id ? String(data.document_id) : undefined,
    heading: data.heading ? String(data.heading) : undefined,
    rank: data.rank === "" || data.rank === undefined ? undefined : Number(data.rank),
    score: data.score === "" || data.score === undefined ? undefined : Number(data.score),
    intent: data.intent ? String(data.intent) : undefined,
    action: data.action ? String(data.action) : undefined,
  };
}

function visualCue(node: GraphNode): { shape: string; border: string; badge: string } {
  if (node.kind === "query") {
    return { shape: "ellipse", border: "solid", badge: "query" };
  }
  if (node.kind === "channel") {
    return { shape: "diamond", border: "solid", badge: "source" };
  }
  if (node.kind === "chunk" && node.in_context) {
    return { shape: "round-rectangle", border: "solid", badge: "in context" };
  }
  if (node.kind === "chunk" && node.excluded) {
    return { shape: "rectangle", border: "dashed", badge: "excluded" };
  }
  if (node.kind === "chunk") {
    return { shape: "rectangle", border: "solid", badge: "candidate" };
  }
  if (node.cited) {
    return { shape: "octagon", border: "solid", badge: "cited" };
  }
  if (node.kind === "document") {
    return { shape: "hexagon", border: "dotted", badge: "document" };
  }
  return { shape: "ellipse", border: "solid", badge: node.kind ?? "node" };
}
