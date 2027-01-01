"""Replay, SSE, and graph tests built only from stored events."""

from __future__ import annotations

import asyncio
import os
import threading
import time
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from live_graph_server.app import create_app
from live_graph_server.graph import build_graph
from live_graph_server.store import ensure_schema, save_run


def _event(
    trace_id: str, sequence: int, event_type: str, payload: dict[str, object]
) -> dict[str, object]:
    return {
        "schema_version": "1.0",
        "event_id": str(uuid4()),
        "trace_id": trace_id,
        "sequence": sequence,
        "timestamp": "2026-12-28T15:00:00Z",
        "stage": "retrieval",
        "event_type": event_type,
        "status": "completed",
        "duration_ms": 1.0,
        "payload": payload,
    }


def test_replay_accepts_schema_1_1_and_1_2_events() -> None:
    events_11 = [
        {
            **_event("t-11", 0, "query_received", {"length_chars": 4, "has_history": False}),
            "schema_version": "1.1",
            "kb_label": "v2",
        }
    ]
    events_12 = [
        {
            **_event(
                "t-12",
                0,
                "generation_completed",
                {"cited_ids": [], "action": "answer", "internal_action": None},
            ),
            "schema_version": "1.2",
            "kb_label": "v1",
        }
    ]
    graph_11 = build_graph(events_11)
    graph_12 = build_graph(events_12)
    assert any(node.get("kind") == "query" for node in graph_11["nodes"])
    query = next(node for node in graph_12["nodes"] if node.get("kind") == "query")
    assert query["action"] == "answer"


def test_graph_carries_generation_action_fields() -> None:
    graph = build_graph(
        [
            _event(
                "t1",
                0,
                "generation_completed",
                {
                    "cited_ids": [],
                    "action": "abstain",
                    "internal_action": "role_restricted",
                    "restricted_probe": True,
                },
            )
        ]
    )
    query = next(node for node in graph["nodes"] if node.get("kind") == "query")
    assert query["action"] == "abstain"
    assert query["internal_action"] == "role_restricted"
    assert query["restricted_probe"] is True


def test_graph_uses_only_stored_candidates_and_marks_excluded() -> None:
    events = [
        _event(
            "t1",
            0,
            "candidate_batch",
            {
                "channel": "dense",
                "candidates": [
                    {"chunk_id": "c1", "document_id": "KB-1", "heading": "A", "rank": 1},
                    {"chunk_id": "c2", "document_id": "KB-2", "heading": "B", "rank": 2},
                ],
            },
        ),
        _event(
            "t1",
            1,
            "context_assembled",
            {"passages": [{"chunk_id": "c1", "document_id": "KB-1"}]},
        ),
    ]
    graph = build_graph(events)
    chunks = {node["chunk_id"]: node for node in graph["nodes"] if node.get("kind") == "chunk"}
    assert chunks["c1"]["excluded"] is False
    assert chunks["c2"]["excluded"] is True
    kinds = {edge["kind"] for edge in graph["edges"]}
    assert "graph_expanded" not in kinds


def test_graph_marks_rerank_rejects_as_excluded() -> None:
    graph = build_graph(
        [
            _event(
                "t1",
                0,
                "reranking_completed",
                {
                    "output": [
                        {"chunk_id": "kept-1", "kept": True, "score": 0.8},
                        {"chunk_id": "dropped-1", "kept": False, "score": 0.1},
                    ]
                },
            )
        ]
    )
    chunks = {node["chunk_id"]: node for node in graph["nodes"] if node.get("kind") == "chunk"}
    assert chunks["kept-1"]["excluded"] is False
    assert chunks["dropped-1"]["excluded"] is True
    assert chunks["dropped-1"]["exclusion"] == "rerank_rejected"


def test_graph_draws_dense_channel_without_candidate_batch() -> None:
    graph = build_graph(
        [
            _event("t1", 0, "retrieval_started", {"channel": "dense", "limit": 30}),
            _event("t1", 1, "retrieval_completed", {"channel": "dense", "returned": 2}),
            _event(
                "t1",
                2,
                "reranking_completed",
                {
                    "output": [
                        {"chunk_id": "c1", "kept": True, "score": 0.9},
                        {"chunk_id": "c2", "kept": False, "score": 0.1},
                    ]
                },
            ),
            _event(
                "t1",
                3,
                "context_assembled",
                {"passages": [{"chunk_id": "c1", "document_id": "KB-ADM-012"}]},
            ),
            _event("t1", 4, "generation_completed", {"cited_ids": ["KB-ADM-012"]}),
        ]
    )
    nodes = {node["id"]: node for node in graph["nodes"]}
    assert nodes["channel:dense"]["kind"] == "channel"
    assert nodes["chunk:c1"]["label"] == "KB-ADM-012"
    assert nodes["chunk:c2"]["label"] == "c2"
    assert any(
        edge["source"] == "channel:dense"
        and edge["target"] == "chunk:c1"
        and edge["kind"] == "reranked"
        for edge in graph["edges"]
    )
    assert any(
        edge["source"] == "chunk:c1"
        and edge["kind"] == "belongs_to"
        and str(edge["target"]).startswith("section:KB-ADM-012:")
        for edge in graph["edges"]
    )
    assert any(
        edge["kind"] == "belongs_to" and edge["target"] == "document:KB-ADM-012"
        for edge in graph["edges"]
    )
    assert any(
        edge["kind"] == "cited" and edge["target"] == "document:KB-ADM-012"
        for edge in graph["edges"]
    )
    assert all(edge["kind"] != "graph_expanded" for edge in graph["edges"])


def test_graph_fusion_names_only_positive_channels() -> None:
    graph = build_graph(
        [
            _event(
                "t1",
                0,
                "fusion_completed",
                {"channels": {"dense": 2, "keyword": 0, "metadata": 1}},
            )
        ]
    )
    labels = {node["label"] for node in graph["nodes"] if node.get("kind") == "channel"}
    assert labels == {"dense", "metadata"}


def test_rerank_uses_the_candidate_channel_when_events_name_it() -> None:
    graph = build_graph(
        [
            _event("t1", 0, "retrieval_started", {"channel": "dense", "limit": 30}),
            _event(
                "t1",
                1,
                "candidate_batch",
                {
                    "channel": "keyword",
                    "candidates": [{"chunk_id": "c1", "document_id": "KB-1", "rank": 1}],
                },
            ),
            _event(
                "t1",
                2,
                "reranking_completed",
                {"output": [{"chunk_id": "c1", "kept": True, "score": 0.7}]},
            ),
        ]
    )
    assert any(
        edge["source"] == "channel:keyword"
        and edge["target"] == "chunk:c1"
        and edge["kind"] == "reranked"
        for edge in graph["edges"]
    )
    assert not any(
        edge["source"] == "channel:dense"
        and edge["target"] == "chunk:c1"
        and edge["kind"] == "reranked"
        for edge in graph["edges"]
    )


def test_graph_adds_section_programme_and_named_edges() -> None:
    graph = build_graph(
        [
            _event(
                "t1",
                0,
                "candidate_batch",
                {
                    "channel": "dense",
                    "candidates": [
                        {
                            "chunk_id": "c1",
                            "document_id": "KB-ADS-010",
                            "heading": "Admission",
                            "rank": 1,
                            "score": 0.12,
                            "section_id": 2,
                            "programme": "gd",
                            "language": "de",
                        }
                    ],
                },
            ),
            _event(
                "t1",
                1,
                "candidate_batch",
                {
                    "channel": "keyword",
                    "candidates": [
                        {
                            "chunk_id": "c1",
                            "document_id": "KB-ADS-010",
                            "rank": 3,
                            "section_id": 2,
                            "programme": "gd",
                        }
                    ],
                },
            ),
            _event(
                "t1",
                2,
                "candidate_batch",
                {
                    "channel": "fusion",
                    "candidates": [
                        {"chunk_id": "c1", "document_id": "KB-ADS-010", "rank": 1, "score": 0.03}
                    ],
                },
            ),
            _event(
                "t1",
                3,
                "graph_expanded",
                {
                    "hops": [
                        {
                            "from": "KB-ADS-010",
                            "to": "KB-ADS-003",
                            "relation": "REFERENCES",
                            "verified": True,
                            "depth": 1,
                            "appended": True,
                            "dropped_as_already_present": False,
                        }
                    ]
                },
            ),
        ]
    )
    nodes = {node["id"]: node for node in graph["nodes"]}
    assert nodes["section:KB-ADS-010:2"]["kind"] == "section"
    assert nodes["chunk:c1"]["parent"] == "section:KB-ADS-010:2"
    assert nodes["programme:gd"]["kind"] == "programme"
    assert nodes["chunk:c1"]["channels"] == ["dense", "fts"]
    assert nodes["chunk:c1"]["channel_badge"] == "dense+fts"
    kinds = {(edge["source"], edge["target"], edge["kind"]) for edge in graph["edges"]}
    assert ("channel:dense", "chunk:c1", "retrieved_by") in kinds
    assert ("channel:keyword", "chunk:c1", "retrieved_by") in kinds
    assert ("channel:fusion", "chunk:c1", "fused") in kinds
    assert ("chunk:c1", "section:KB-ADS-010:2", "belongs_to") in kinds
    assert ("section:KB-ADS-010:2", "document:KB-ADS-010", "belongs_to") in kinds
    assert ("document:KB-ADS-010", "programme:gd", "belongs_to") in kinds
    hop = next(edge for edge in graph["edges"] if edge["kind"] == "graph_expanded")
    assert hop["relation"] == "REFERENCES"
    assert hop["verified"] is True
    assert hop["label"] == "REFERENCES verified"


def test_graph_does_not_invent_hops_without_graph_expanded() -> None:
    graph = build_graph(
        [
            _event(
                "t1",
                0,
                "candidate_batch",
                {
                    "channel": "dense",
                    "candidates": [{"chunk_id": "c1", "document_id": "KB-1", "rank": 1}],
                },
            )
        ]
    )
    assert all(edge["kind"] != "graph_expanded" for edge in graph["edges"])


@pytest.fixture
def client() -> TestClient:
    if not os.environ.get("DATABASE_URL"):
        pytest.skip("DATABASE_URL is required for inspector storage tests.")
    ensure_schema()
    with TestClient(create_app()) as test_client:
        yield test_client


def test_sse_replays_from_last_event_id(client: TestClient) -> None:
    trace_id = f"sse-{uuid4()}"
    batch = [
        _event(trace_id, 0, "query_received", {"length_chars": 4, "has_history": False}),
        _event(trace_id, 1, "generation_completed", {"cited_ids": ["KB-1"]}),
    ]
    stored = client.post("/ingest", json=batch)
    assert stored.status_code == 200
    with client.stream(
        "GET", f"/traces/{trace_id}/events", headers={"Last-Event-ID": "0"}
    ) as response:
        assert response.status_code == 200
        body = "".join(response.iter_text())
    assert "id: 1" in body
    assert "id: 0" not in body
    graph = client.get(f"/traces/{trace_id}/graph")
    assert graph.status_code == 200
    detail = client.get(f"/traces/{trace_id}")
    assert detail.status_code == 200
    assert detail.json()["query"] is None
    assert detail.json()["answer"] is None


def test_sse_stays_open_while_a_submitted_run_has_no_events(client: TestClient) -> None:
    trace_id = f"live-{uuid4()}"
    save_run(
        trace_id,
        query="When do I re-register?",
        answer=None,
        citations=[],
        status="submitted",
    )
    listed = client.get("/traces")
    assert listed.status_code == 200
    assert any(item["trace_id"] == trace_id for item in listed.json()["traces"])

    body: list[str] = []

    def read() -> None:
        with client.stream("GET", f"/traces/{trace_id}/events") as response:
            assert response.status_code == 200
            for chunk in response.iter_text():
                body.append(chunk)
                if "event: end" in "".join(body):
                    return

    worker = threading.Thread(target=read)
    worker.start()
    worker.join(6)
    assert worker.is_alive()
    assert "event: end" not in "".join(body)
    save_run(
        trace_id,
        query="When do I re-register?",
        answer=None,
        citations=[],
        status="completed",
    )
    worker.join(3)
    assert not worker.is_alive()
    assert "event: end" in "".join(body)


def test_graph_through_sequence_stops_before_rerank(client: TestClient) -> None:
    trace_id = f"replay-{uuid4()}"
    batch = [
        _event(trace_id, 0, "retrieval_started", {"channel": "dense", "limit": 30}),
        _event(
            trace_id,
            1,
            "reranking_completed",
            {"output": [{"chunk_id": "c1", "kept": True, "score": 0.8}]},
        ),
    ]
    stored = client.post("/ingest", json=batch)
    assert stored.status_code == 200
    early = client.get(f"/traces/{trace_id}/graph", params={"through_sequence": 0})
    assert early.status_code == 200
    early_kinds = {node.get("kind") for node in early.json()["nodes"]}
    assert "channel" in early_kinds
    assert "chunk" not in early_kinds
    full = client.get(f"/traces/{trace_id}/graph")
    assert full.status_code == 200
    assert any(node.get("chunk_id") == "c1" for node in full.json()["nodes"])


def test_ui_mount_does_not_hide_health(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    if not os.environ.get("DATABASE_URL"):
        pytest.skip("DATABASE_URL is required for inspector storage tests.")
    dist = tmp_path
    (dist / "index.html").write_text("<!doctype html><title>inspector</title>", encoding="utf-8")
    monkeypatch.setenv("LIVE_GRAPH_WEB_DIST", str(dist))
    ensure_schema()
    with TestClient(create_app()) as mounted:
        health = mounted.get("/health")
        page = mounted.get("/")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    assert "inspector" in page.text


def test_runs_refuse_when_chat_url_is_unset(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("INFOHUB_CHAT_BASE_URL", raising=False)
    response = client.post("/runs", json={"query": "Where is the library?"})
    assert response.status_code == 503


def test_runs_store_developer_query_only_in_inspector_db(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: dict[str, object] = {}

    class _Response:
        status_code = 200

        def json(self) -> dict[str, object]:
            return {
                "content": "The library is in building A.",
                "citations": [{"document_id": "KB-LIB-001", "title": "Library"}],
            }

    class _Client:
        def __init__(self, timeout: float) -> None:
            captured["timeout"] = timeout

        async def __aenter__(self) -> _Client:
            return self

        async def __aexit__(self, *_args: object) -> None:
            return None

        async def post(
            self, url: str, json: dict[str, object], headers: dict[str, str]
        ) -> _Response:
            captured["url"] = url
            captured["json"] = json
            captured["headers"] = headers
            return _Response()

    monkeypatch.setenv("INFOHUB_CHAT_BASE_URL", "http://127.0.0.1:8002")
    monkeypatch.setattr("live_graph_server.app.httpx.AsyncClient", _Client)
    response = client.post("/runs", json={"query": "Where is the library?"})
    assert response.status_code == 200
    body = response.json()
    trace_id = body["trace_id"]
    assert body["status"] == "submitted"
    assert "answer" not in body
    run = _wait_for_run(client, trace_id, "completed")
    assert captured["url"] == "http://127.0.0.1:8002/api/v1/chat"
    assert captured["headers"] == {"X-Request-ID": trace_id}
    assert run["query"] == "Where is the library?"
    assert run["answer"] == "The library is in building A."


def test_runs_return_before_a_slow_chat_call_finishes(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    class _Response:
        status_code = 200

        def json(self) -> dict[str, object]:
            return {"content": "Register by the published date.", "citations": []}

    class _Client:
        def __init__(self, timeout: float) -> None:
            return None

        async def __aenter__(self) -> _Client:
            return self

        async def __aexit__(self, *_args: object) -> None:
            return None

        async def post(
            self, url: str, json: dict[str, object], headers: dict[str, str]
        ) -> _Response:
            await asyncio.sleep(0.8)
            return _Response()

    monkeypatch.setenv("INFOHUB_CHAT_BASE_URL", "http://127.0.0.1:8002")
    monkeypatch.setattr("live_graph_server.app.httpx.AsyncClient", _Client)
    started = time.perf_counter()
    response = client.post("/runs", json={"query": "When do I re-register?"})
    elapsed = time.perf_counter() - started
    assert response.status_code == 200
    assert elapsed < 0.5
    body = response.json()
    assert body["status"] == "submitted"
    pending = client.get(f"/traces/{body['trace_id']}")
    assert pending.status_code == 200
    assert pending.json()["run"]["status"] == "submitted"
    assert pending.json()["run"]["answer"] is None
    stored = _wait_for_run(client, body["trace_id"], "completed")
    assert stored["answer"] == "Register by the published date."


def _wait_for_run(client: TestClient, trace_id: str, status: str) -> dict[str, object]:
    deadline = time.perf_counter() + 3
    last: dict[str, object] | None = None
    while time.perf_counter() < deadline:
        detail = client.get(f"/traces/{trace_id}")
        assert detail.status_code == 200
        run = detail.json()["run"]
        last = run
        if isinstance(run, dict) and run.get("status") == status:
            return run
        time.sleep(0.05)
    raise AssertionError(last)
