"""Inspector settings. Secrets stay in the environment."""

from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit


def _normalize_db_url(url: str) -> str:
    parts = urlsplit(url.strip())
    scheme = parts.scheme.replace("+psycopg", "").replace("+psycopg2", "")
    host = (parts.hostname or "").casefold()
    port = parts.port or 5432
    path = parts.path.rstrip("/")
    return urlunsplit((scheme, f"{host}:{port}", path, "", ""))


def database_url() -> str:
    value = os.environ.get("DATABASE_URL", "").strip()
    if not value:
        raise RuntimeError("DATABASE_URL is required.")
    return value


def refuse_shared_backend_database() -> None:
    inspector = _normalize_db_url(database_url())
    backend = os.environ.get("INFOHUB_DATABASE_URL", "").strip()
    if backend and inspector == _normalize_db_url(backend):
        raise RuntimeError("live_graph DATABASE_URL must not equal the Info Hub database URL.")
    parts = urlsplit(database_url())
    host = (parts.hostname or "").casefold()
    inspector_port = parts.port or 5432
    # Compose reaches the inspector database as host `db` on 5432.
    # Loopback 5432/5433 are reserved for other Postgres instances on this machine.
    if host in {"127.0.0.1", "localhost", "::1"} and inspector_port in {5432, 5433}:
        raise RuntimeError("live_graph must not use Info Hub Postgres ports 5432 or 5433.")


def bind_host() -> str:
    host = os.environ.get("LIVE_GRAPH_HOST", "127.0.0.1").strip() or "127.0.0.1"
    if host not in {"127.0.0.1", "localhost", "0.0.0.0"}:
        raise RuntimeError("live_graph must bind to a loopback host.")
    return host


def bind_port() -> int:
    return int(os.environ.get("LIVE_GRAPH_PORT", "8090"))


def chat_base_url() -> str:
    return os.environ.get("INFOHUB_CHAT_BASE_URL", "").strip()


def web_dist() -> Path:
    override = os.environ.get("LIVE_GRAPH_WEB_DIST", "").strip()
    if override:
        return Path(override)
    return Path(__file__).resolve().parents[2] / "web" / "dist"
