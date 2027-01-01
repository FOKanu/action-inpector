"""Build a retrieval graph from stored trace events only."""

from __future__ import annotations

from typing import Any

_BADGE_CHANNELS = {
    "dense": "dense",
    "keyword": "fts",
    "fts": "fts",
    "graph": "graph",
    "metadata": "metadata",
    "identifiers": "identifiers",
}


def build_graph(events: list[dict[str, Any]]) -> dict[str, Any]:
    nodes: dict[str, dict[str, Any]] = {}
    edges: list[dict[str, Any]] = []
    seen_edges: set[tuple[str, str, str]] = set()
    channels_for_chunk: dict[str, list[str]] = {}
    graph_documents: set[str] = set()
    dense_channel: str | None = None

    def add_node(node_id: str, **attrs: Any) -> None:
        current = nodes.get(node_id, {"id": node_id})
        current.update({key: value for key, value in attrs.items() if value is not None})
        kind = current.get("kind")
        if kind in {"section", "programme", "channel", "query"}:
            if "label" not in current:
                current["label"] = current.get("chunk_id") or node_id
        elif current.get("document_id") and kind in {None, "chunk", "document"}:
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

    def badge_name(channel: str) -> str | None:
        return _BADGE_CHANNELS.get(channel)

    def remember_chunk_channel(chunk_id: str, channel: str) -> None:
        badge = badge_name(channel)
        if badge is None:
            return
        current = channels_for_chunk.setdefault(chunk_id, [])
        if badge not in current:
            current.append(badge)
        add_node(f"chunk:{chunk_id}", channels=list(current), channel_badge="+".join(current))

    def section_key(document_id: str, candidate: dict[str, Any]) -> str:
        section_id = candidate.get("section_id")
        if section_id is None:
            section_id = candidate.get("section_ordinal")
        if section_id is not None and str(section_id) != "":
            return str(section_id)
        heading = candidate.get("heading")
        if isinstance(heading, str) and heading.strip():
            return heading.strip()
        return "unsectioned"

    def attach_structure(
        chunk_id: str,
        document_id: str,
        candidate: dict[str, Any] | None = None,
    ) -> None:
        payload = candidate or {}
        existing_parent = nodes.get(f"chunk:{chunk_id}", {}).get("parent")
        has_section = any(
            payload.get(key) not in (None, "")
            for key in ("section_id", "section_ordinal", "heading")
        )
        if isinstance(existing_parent, str) and existing_parent and not has_section:
            section_id = existing_parent
            section = str(nodes.get(section_id, {}).get("section_id") or "unsectioned")
            heading = nodes.get(section_id, {}).get("label")
        else:
            section = section_key(document_id, payload)
            section_id = f"section:{document_id}:{section}"
            heading = payload.get("heading")
        label = str(heading) if isinstance(heading, str) and heading.strip() else section
        add_node(
            section_id,
            kind="section",
            label=label,
            document_id=document_id,
            section_id=section,
            parent=f"document:{document_id}",
        )
        add_node(
            f"chunk:{chunk_id}",
            parent=section_id,
            section_id=section,
            heading=heading if isinstance(heading, str) else None,
        )
        add_edge(f"chunk:{chunk_id}", section_id, "belongs_to")
        add_node(f"document:{document_id}", kind="document", document_id=document_id)
        add_edge(section_id, f"document:{document_id}", "belongs_to")
        programme = payload.get("programme") or payload.get("program_key")
        if isinstance(programme, str) and programme.strip():
            programme_id = f"programme:{programme.strip()}"
            add_node(
                programme_id,
                kind="programme",
                label=programme.strip(),
                programme=programme.strip(),
            )
            add_node(f"document:{document_id}", programme=programme.strip())
            add_edge(f"document:{document_id}", programme_id, "belongs_to")
        if document_id in graph_documents:
            remember_chunk_channel(chunk_id, "graph")
            remember_channel("graph")
            add_edge("channel:graph", f"chunk:{chunk_id}", "retrieved_by")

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
                node_id = f"chunk:{chunk_id}"
                add_node(
                    node_id,
                    kind="chunk",
                    document_id=document_id or None,
                    chunk_id=chunk_id,
                    heading=candidate.get("heading"),
                    rank=candidate.get("rank"),
                    score=candidate.get("score", candidate.get("raw_score")),
                    language=candidate.get("language"),
                    programme=candidate.get("programme") or candidate.get("program_key"),
                    excluded=False,
                )
                if channel == "fusion":
                    add_edge(channel_id, node_id, "fused", rank=candidate.get("rank"))
                else:
                    remember_chunk_channel(chunk_id, channel)
                    add_edge(channel_id, node_id, "retrieved_by", rank=candidate.get("rank"))
                if document_id:
                    attach_structure(chunk_id, document_id, candidate)
        if event_type == "graph_expanded":
            remember_channel("graph")
            # Only draw paths the stored event actually recorded.
            for hop in payload.get("hops") or payload.get("edges") or []:
                if not isinstance(hop, dict):
                    continue
                source = str(hop.get("from") or hop.get("source") or "")
                target = str(hop.get("to") or hop.get("target") or "")
                if not source or not target:
                    continue
                verified = hop.get("verified")
                relation = hop.get("relation") or hop.get("edge_type") or "REFERENCES"
                verified_label = "verified" if verified is True else "unverified"
                add_node(f"document:{source}", kind="document", document_id=source)
                add_node(f"document:{target}", kind="document", document_id=target)
                add_edge(
                    f"document:{source}",
                    f"document:{target}",
                    "graph_expanded",
                    relation=relation,
                    verified=verified if isinstance(verified, bool) else None,
                    label=f"{relation} {verified_label}",
                )
                if hop.get("appended") is True:
                    graph_documents.add(target)
                    for node in nodes.values():
                        if node.get("kind") == "chunk" and node.get("document_id") == target:
                            chunk_id = str(node.get("chunk_id") or "")
                            if chunk_id:
                                remember_chunk_channel(chunk_id, "graph")
                                add_edge("channel:graph", f"chunk:{chunk_id}", "retrieved_by")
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
                    chunk_id=chunk_id,
                    score=item.get("score"),
                    excluded=kept is False,
                    exclusion="rerank_rejected" if kept is False else None,
                )
                known = channels_for_chunk.get(chunk_id) or []
                channel_name = known[0] if known else dense_channel
                if channel_name == "fts":
                    channel_name = "keyword"
                if channel_name:
                    add_edge(f"channel:{channel_name}", node_id, "reranked", kept=kept)
                else:
                    add_edge(query_id, node_id, "reranked", kept=kept)
        if event_type == "context_assembled":
            kept_ids: set[str] = set()
            for passage in payload.get("passages") or []:
                if not isinstance(passage, dict):
                    continue
                chunk_id = str(passage.get("chunk_id") or "")
                if not chunk_id:
                    continue
                kept_ids.add(chunk_id)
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
                    attach_structure(chunk_id, str(document_id), passage)
            for node in nodes.values():
                if node.get("kind") == "chunk" and node.get("chunk_id") not in kept_ids:
                    node["excluded"] = True
                    node["exclusion"] = "not_in_context"
        if event_type == "generation_completed":
            add_node(
                query_id,
                action=payload.get("action"),
                internal_action=payload.get("internal_action"),
                restricted_probe=payload.get("restricted_probe"),
            )
            for document_id in payload.get("cited_ids") or []:
                doc_node = f"document:{document_id}"
                add_node(doc_node, kind="document", document_id=str(document_id), cited=True)
                add_edge(query_id, doc_node, "cited")

    return {"nodes": list(nodes.values()), "edges": edges}
