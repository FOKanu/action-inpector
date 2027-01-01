"""Validate batches against the backend-exported trace-event schema."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

_FORBIDDEN_KEYS = frozenset(
    {
        "question",
        "answer",
        "search_query",
        "prompt",
        "messages",
        "query",
        "history",
        "content",
        "user_id",
        "userid",
        "username",
        "email",
        "student_id",
        "account_id",
        "subject_id",
    }
)


def schema_path() -> Path:
    env_path = os.environ.get("LIVE_GRAPH_SCHEMA_PATH", "").strip()
    if env_path:
        return Path(env_path)
    return Path(__file__).resolve().parents[2] / "schema" / "trace-event.v1.json"


def load_schema() -> dict[str, Any]:
    path = schema_path()
    if not path.is_file():
        raise RuntimeError(f"Trace-event schema is missing: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def validate_batch(payload: object) -> list[dict[str, Any]]:
    if not isinstance(payload, list):
        raise ValueError("Ingest body must be a JSON array of trace events.")
    schema = load_schema()
    events: list[dict[str, Any]] = []
    for index, item in enumerate(payload):
        events.append(_validate_event(item, schema, index))
    return events


def _validate_event(item: object, schema: dict[str, Any], index: int) -> dict[str, Any]:
    if not isinstance(item, dict):
        raise ValueError(f"Event {index} must be an object.")
    required = schema.get("required", [])
    missing = [key for key in required if key not in item]
    if missing:
        raise ValueError(f"Event {index} is missing {', '.join(missing)}.")
    properties = schema.get("properties", {})
    version = item.get("schema_version", "1.0")
    if version not in {"1.0", "1.1", "1.2"}:
        raise ValueError(f"Event {index} has an unsupported schema_version.")
    if not isinstance(item["event_id"], str) or not item["event_id"]:
        raise ValueError(f"Event {index} needs a string event_id.")
    if not isinstance(item["trace_id"], str) or not item["trace_id"]:
        raise ValueError(f"Event {index} needs a string trace_id.")
    sequence = item["sequence"]
    if not isinstance(sequence, int) or isinstance(sequence, bool) or sequence < 0:
        raise ValueError(f"Event {index} needs a sequence integer >= 0.")
    if not isinstance(item["timestamp"], str) or not item["timestamp"]:
        raise ValueError(f"Event {index} needs a string timestamp.")
    if not isinstance(item["stage"], str) or not item["stage"]:
        raise ValueError(f"Event {index} needs a string stage.")
    event_types = properties.get("event_type", {}).get("enum", [])
    if item["event_type"] not in event_types:
        raise ValueError(f"Event {index} has an unknown event_type.")
    statuses = properties.get("status", {}).get("enum", [])
    if item["status"] not in statuses:
        raise ValueError(f"Event {index} has an unknown status.")
    duration = item.get("duration_ms")
    if duration is not None and not isinstance(duration, (int, float)):
        raise ValueError(f"Event {index} duration_ms must be a number or null.")
    payload = item.get("payload", {})
    if not isinstance(payload, dict):
        raise ValueError(f"Event {index} payload must be an object.")
    _reject_forbidden(payload, index)
    _reject_forbidden({key: value for key, value in item.items() if key != "payload"}, index)
    return {
        "schema_version": item.get("schema_version", version),
        "event_id": item["event_id"],
        "trace_id": item["trace_id"],
        "sequence": sequence,
        "timestamp": item["timestamp"],
        "stage": item["stage"],
        "event_type": item["event_type"],
        "status": item["status"],
        "duration_ms": duration,
        "kb_label": item.get("kb_label"),
        "payload": payload,
    }


def _reject_forbidden(value: object, index: int) -> None:
    if isinstance(value, dict):
        for key, nested in value.items():
            if str(key).casefold() in _FORBIDDEN_KEYS:
                raise ValueError(f"Event {index} contains forbidden key {key}.")
            _reject_forbidden(nested, index)
        return
    if isinstance(value, list):
        for nested in value:
            _reject_forbidden(nested, index)
