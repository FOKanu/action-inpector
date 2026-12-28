-- Inspector-only schema. No foreign data wrapper or dblink to Info Hub.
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
