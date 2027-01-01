"""Inspector Postgres access. This database is not the Info Hub store."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from live_graph_server.settings import database_url

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS inspector_meta (
    key text PRIMARY KEY,
    value text NOT NULL
);
INSERT INTO inspector_meta (key, value)
VALUES ('schema', 'live_graph_v1')
ON CONFLICT (key) DO NOTHING;
CREATE TABLE IF NOT EXISTS trace_events (
    event_id text PRIMARY KEY,
    trace_id text NOT NULL,
    sequence integer NOT NULL CHECK (sequence >= 0),
    received_at timestamptz NOT NULL DEFAULT now(),
    event jsonb NOT NULL,
    UNIQUE (trace_id, sequence)
);
CREATE INDEX IF NOT EXISTS trace_events_trace_id_idx ON trace_events (trace_id, sequence);
CREATE INDEX IF NOT EXISTS trace_events_received_at_idx ON trace_events (received_at);
CREATE TABLE IF NOT EXISTS inspector_runs (
    trace_id text PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT now(),
    query text NOT NULL,
    answer text,
    citations jsonb NOT NULL DEFAULT '[]'::jsonb,
    status text NOT NULL
);
CREATE INDEX IF NOT EXISTS inspector_runs_created_at_idx ON inspector_runs (created_at);
ALTER TABLE inspector_runs ADD COLUMN IF NOT EXISTS action text;
"""

RETENTION = timedelta(hours=24)


def connect() -> psycopg.Connection[Any]:
    return psycopg.connect(database_url(), row_factory=dict_row)


def ensure_schema() -> None:
    with connect() as conn:
        conn.execute(_SCHEMA_SQL)
        conn.commit()


def insert_events(events: list[dict[str, Any]]) -> int:
    stored = 0
    with connect() as conn:
        for event in events:
            result = conn.execute(
                """
                INSERT INTO trace_events (event_id, trace_id, sequence, event)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT DO NOTHING
                """,
                (event["event_id"], event["trace_id"], event["sequence"], Jsonb(event)),
            )
            stored += result.rowcount or 0
        conn.commit()
    return stored


def purge_expired(*, now: datetime | None = None) -> int:
    cutoff = (now or datetime.now(UTC)) - RETENTION
    with connect() as conn:
        events = conn.execute("DELETE FROM trace_events WHERE received_at < %s", (cutoff,))
        runs = conn.execute("DELETE FROM inspector_runs WHERE created_at < %s", (cutoff,))
        conn.commit()
        return (events.rowcount or 0) + (runs.rowcount or 0)


def list_traces() -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT
                trace_id,
                MIN(first_seen) AS first_seen,
                MAX(last_seen) AS last_seen,
                SUM(event_count) AS event_count,
                BOOL_OR(failed) AS failed,
                BOOL_OR(inspector_run) AS inspector_run
            FROM (
                SELECT
                    e.trace_id,
                    MIN(e.received_at) AS first_seen,
                    MAX(e.received_at) AS last_seen,
                    COUNT(*) AS event_count,
                    BOOL_OR(e.event->>'event_type' = 'trace_failed') AS failed,
                    FALSE AS inspector_run
                FROM trace_events e
                GROUP BY e.trace_id
                UNION ALL
                SELECT
                    r.trace_id,
                    r.created_at,
                    r.created_at,
                    0,
                    FALSE,
                    TRUE
                FROM inspector_runs r
            ) AS traces
            GROUP BY trace_id
            ORDER BY MAX(last_seen) DESC
            """
        ).fetchall()
    return [_serialize_trace_row(row) for row in rows]


def get_trace(trace_id: str) -> dict[str, Any] | None:
    events = list_events(trace_id)
    if not events:
        run = get_run(trace_id)
        if run is None:
            return None
        return {"trace_id": trace_id, "events": [], "run": run}
    return {"trace_id": trace_id, "events": events, "run": get_run(trace_id)}


def list_events(trace_id: str, *, after_sequence: int | None = None) -> list[dict[str, Any]]:
    with connect() as conn:
        if after_sequence is None:
            rows = conn.execute(
                """
                SELECT event, sequence
                FROM trace_events
                WHERE trace_id = %s
                ORDER BY sequence ASC
                """,
                (trace_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT event, sequence
                FROM trace_events
                WHERE trace_id = %s AND sequence > %s
                ORDER BY sequence ASC
                """,
                (trace_id, after_sequence),
            ).fetchall()
    return [row["event"] for row in rows]


def latest_sequence(trace_id: str) -> int | None:
    with connect() as conn:
        row = conn.execute(
            "SELECT MAX(sequence) AS sequence FROM trace_events WHERE trace_id = %s",
            (trace_id,),
        ).fetchone()
    if row is None or row["sequence"] is None:
        return None
    return int(row["sequence"])


def save_run(
    trace_id: str,
    *,
    query: str,
    answer: str | None,
    citations: list[dict[str, Any]],
    status: str,
    action: str | None = None,
) -> None:
    with connect() as conn:
        conn.execute(
            """
            INSERT INTO inspector_runs (trace_id, query, answer, citations, status, action)
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (trace_id) DO UPDATE SET
                query = EXCLUDED.query,
                answer = EXCLUDED.answer,
                citations = EXCLUDED.citations,
                status = EXCLUDED.status,
                action = EXCLUDED.action
            """,
            (trace_id, query, answer, Jsonb(citations), status, action),
        )
        conn.commit()


def get_run(trace_id: str) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute(
            """
            SELECT trace_id, created_at, query, answer, citations, status, action
            FROM inspector_runs
            WHERE trace_id = %s
            """,
            (trace_id,),
        ).fetchone()
    if row is None:
        return None
    return {
        "trace_id": row["trace_id"],
        "created_at": row["created_at"].isoformat(),
        "query": row["query"],
        "answer": row["answer"],
        "citations": row["citations"],
        "status": row["status"],
        "action": row["action"],
    }


def _serialize_trace_row(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "trace_id": row["trace_id"],
        "first_seen": row["first_seen"].isoformat(),
        "last_seen": row["last_seen"].isoformat(),
        "event_count": int(row["event_count"]),
        "failed": bool(row["failed"]),
        "inspector_run": bool(row["inspector_run"]),
    }
