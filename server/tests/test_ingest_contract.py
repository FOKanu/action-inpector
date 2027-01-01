"""Contract tests for inspector ingest, retention, and forbidden keys."""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from live_graph_server.app import create_app
from live_graph_server.schema import validate_batch
from live_graph_server.store import connect, ensure_schema, purge_expired


def _event(**overrides: object) -> dict[str, object]:
    event = {
        "schema_version": "1.0",
        "event_id": str(uuid4()),
        "trace_id": "trace-contract",
        "sequence": 0,
        "timestamp": "2026-12-28T15:00:00Z",
        "stage": "route",
        "event_type": "query_received",
        "status": "completed",
        "duration_ms": None,
        "payload": {"length_chars": 12, "has_history": False},
    }
    event.update(overrides)
    return event


def test_validate_batch_accepts_backend_event() -> None:
    events = validate_batch([_event()])
    assert events[0]["event_type"] == "query_received"


def test_validate_batch_accepts_schema_1_1_kb_label() -> None:
    events = validate_batch([_event(schema_version="1.1", kb_label="v2")])
    assert events[0]["schema_version"] == "1.1"
    assert events[0]["kb_label"] == "v2"


def test_validate_batch_accepts_schema_1_0() -> None:
    events = validate_batch([_event(schema_version="1.0")])
    assert events[0]["schema_version"] == "1.0"


def test_validate_batch_accepts_schema_1_2_action_fields() -> None:
    events = validate_batch(
        [
            _event(
                schema_version="1.2",
                kb_label="v2",
                event_type="generation_completed",
                stage="generate",
                payload={
                    "cited_ids": [],
                    "action": "abstain",
                    "internal_action": "role_restricted",
                    "restricted_probe": True,
                },
            )
        ]
    )
    assert events[0]["schema_version"] == "1.2"
    assert events[0]["payload"]["internal_action"] == "role_restricted"


def test_validate_batch_rejects_forbidden_payload_keys() -> None:
    with pytest.raises(ValueError, match="forbidden key question"):
        validate_batch([_event(payload={"question": "secret"})])
    with pytest.raises(ValueError, match="forbidden key history"):
        validate_batch([_event(payload={"history": []})])
    with pytest.raises(ValueError, match="forbidden key user_id"):
        validate_batch([_event(payload={"user_id": "abc"})])


def test_validate_batch_rejects_unknown_event_type() -> None:
    with pytest.raises(ValueError, match="unknown event_type"):
        validate_batch([_event(event_type="invented")])


@pytest.fixture
def client() -> TestClient:
    if not os.environ.get("DATABASE_URL"):
        pytest.skip("DATABASE_URL is required for inspector storage tests.")
    ensure_schema()
    with TestClient(create_app()) as test_client:
        yield test_client


def test_ingest_stores_valid_batch(client: TestClient) -> None:
    trace_id = f"trace-{uuid4()}"
    response = client.post("/ingest", json=[_event(trace_id=trace_id, event_id=str(uuid4()))])
    assert response.status_code == 200
    assert response.json()["stored"] == 1
    listed = client.get("/traces")
    assert listed.status_code == 200
    ids = {item["trace_id"] for item in listed.json()["traces"]}
    assert trace_id in ids


def test_ingest_rejects_forbidden_keys(client: TestClient) -> None:
    response = client.post("/ingest", json=[_event(payload={"answer": "nope"})])
    assert response.status_code == 400
    assert "forbidden key answer" in response.json()["detail"]


def test_retention_deletes_events_older_than_24_hours(client: TestClient) -> None:
    trace_id = f"old-{uuid4()}"
    event = _event(trace_id=trace_id, event_id=str(uuid4()))
    stored = client.post("/ingest", json=[event])
    assert stored.status_code == 200
    cutoff = datetime.now(UTC) - timedelta(hours=25)
    with connect() as conn:
        conn.execute(
            "UPDATE trace_events SET received_at = %s WHERE trace_id = %s",
            (cutoff, trace_id),
        )
        conn.commit()
    deleted = purge_expired()
    assert deleted >= 1
    detail = client.get(f"/traces/{trace_id}")
    assert detail.status_code == 404
