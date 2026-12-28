import cytoscape, { type Core, type StylesheetJson } from "cytoscape";

import type { GraphNode, GraphView } from "./types";

export function mountGraph(
  container: HTMLElement,
  graph: GraphView,
  onSelect: (node: GraphNode) => void,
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
    },
  }));
  const cy = cytoscape({
    container,
    elements: [...nodes, ...edges],
    layout: { name: "breadthfirst", directed: true, padding: 12 },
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
    ] as StylesheetJson,
  });
  cy.on("tap", "node", (event) => {
    onSelect(event.target.data() as GraphNode);
  });
  return cy;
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
