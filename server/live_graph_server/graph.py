"""Build a retrieval graph from stored trace events only."""

from __future__ import annotations

from typing import Any


def build_graph(events: list[dict[str, Any]]) -> dict[str, Any]:
    nodes: dict[str, dict[str, Any]] = {}
    edges: list[dict[str, Any]] = []
    seen_edges: set[tuple[str, str, str]] = set()
    channel_for_chunk: dict[str, str] = {}
    dense_channel: str | None = None

    def add_node(node_id: str, **attrs: Any) -> None:
        current = nodes.get(node_id, {"id": node_id})
        current.update({key: value for key, value in attrs.items() if value is not None})
        if current.get("document_id"):
            current["label"] = current["document_id"]
        elif "label" not in current:
            current["label"] = current.get("chunk_id") or node_id
        nodes[node_id] = current

    def add_edge(source: str, target: str, kind: str, **attrs: Any) -> None:
        key = (source, target, kind)
        if key in seen_edges:
            return
        seen_edges.add(key)
        edge = {"source": source, "target": target, "kind": kind}
        edge.update({name: value for name, value in attrs.items() if value is not None})
        edges.append(edge)

    def remember_channel(name: str) -> str:
        nonlocal dense_channel
        channel_id = f"channel:{name}"
        add_node(channel_id, kind="channel", label=name)
        add_edge("query", channel_id, "retrieved")
        if name == "dense":
            dense_channel = name
        return channel_id

    query_id = "query"
    add_node(query_id, kind="query", label="query")

    for event in events:
        event_type = event.get("event_type")
        payload = event.get("payload") if isinstance(event.get("payload"), dict) else {}
        if event_type == "query_routed":
            add_node(
                query_id,
                intent=payload.get("intent"),
                action=payload.get("action"),
            )
        if event_type in {"retrieval_started", "retrieval_completed"}:
            channel = payload.get("channel")
            if isinstance(channel, str) and channel:
                remember_channel(channel)
        if event_type == "fusion_completed":
            channels = payload.get("channels")
            if isinstance(channels, dict):
                for name, count in channels.items():
                    if isinstance(count, int | float) and count > 0 and str(name):
                        remember_channel(str(name))
        if event_type == "candidate_batch":
            channel = str(payload.get("channel") or "unknown")
            channel_id = remember_channel(channel)
            for candidate in payload.get("candidates") or []:
                if not isinstance(candidate, dict):
                    continue
                chunk_id = str(candidate.get("chunk_id") or "")
                document_id = str(candidate.get("document_id") or "")
                if not chunk_id:
                    continue
                channel_for_chunk[chunk_id] = channel
                node_id = f"chunk:{chunk_id}"
                add_node(
                    node_id,
                    kind="chunk",
                    label=document_id or chunk_id,
                    document_id=document_id or None,
                    chunk_id=chunk_id,
                    heading=candidate.get("heading"),
                    rank=candidate.get("rank"),
                    excluded=False,
                )
                add_edge(channel_id, node_id, "candidate", rank=candidate.get("rank"))
                if document_id:
                    doc_node = f"document:{document_id}"
                    add_node(doc_node, kind="document", label=document_id, document_id=document_id)
                    add_edge(node_id, doc_node, "from_document")
        if event_type == "graph_expanded":
            # Only draw paths the stored event actually recorded.
            for hop in payload.get("hops") or payload.get("edges") or []:
                if not isinstance(hop, dict):
                    continue
                source = str(hop.get("from") or hop.get("source") or "")
                target = str(hop.get("to") or hop.get("target") or "")
                if not source or not target:
                    continue
                add_node(f"document:{source}", kind="document", label=source, document_id=source)
                add_node(f"document:{target}", kind="document", label=target, document_id=target)
                add_edge(
                    f"document:{source}",
                    f"document:{target}",
                    "graph_expanded",
                    relation=hop.get("relation") or hop.get("edge_type"),
                )
        if event_type == "reranking_completed":
            for item in payload.get("output") or []:
                if not isinstance(item, dict):
                    continue
                chunk_id = str(item.get("chunk_id") or "")
                if not chunk_id:
                    continue
                kept = item.get("kept")
                node_id = f"chunk:{chunk_id}"
                add_node(
                    node_id,
                    kind="chunk",
                    label=chunk_id,
                    chunk_id=chunk_id,
                    score=item.get("score"),
                    excluded=kept is False,
                    exclusion="rerank_rejected" if kept is False else None,
                )
                channel_name = channel_for_chunk.get(chunk_id) or dense_channel
                if channel_name:
                    add_edge(f"channel:{channel_name}", node_id, "reranked", kept=kept)
                else:
                    add_edge(query_id, node_id, "reranked", kept=kept)
        if event_type == "context_assembled":
            kept: set[str] = set()
            for passage in payload.get("passages") or []:
                if not isinstance(passage, dict):
                    continue
                chunk_id = str(passage.get("chunk_id") or "")
                if not chunk_id:
                    continue
                kept.add(chunk_id)
                document_id = passage.get("document_id")
                node_id = f"chunk:{chunk_id}"
                add_node(
                    node_id,
                    kind="chunk",
                    chunk_id=chunk_id,
                    document_id=document_id,
                    excluded=False,
                    in_context=True,
                )
                add_edge(query_id, node_id, "in_context")
                if document_id:
                    doc_node = f"document:{document_id}"
                    add_node(
                        doc_node,
                        kind="document",
                        label=str(document_id),
                        document_id=str(document_id),
                    )
                    add_edge(node_id, doc_node, "from_document")
            for node in nodes.values():
                if node.get("kind") == "chunk" and node.get("chunk_id") not in kept:
                    node["excluded"] = True
                    node["exclusion"] = "not_in_context"
        if event_type == "generation_completed":
            for document_id in payload.get("cited_ids") or []:
                doc_node = f"document:{document_id}"
                add_node(doc_node, kind="document", label=str(document_id), cited=True)
                add_edge(query_id, doc_node, "cited")

    return {"nodes": list(nodes.values()), "edges": edges}
