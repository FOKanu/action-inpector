-- Inspector-only schema. No foreign data wrapper or dblink to Info Hub.
CREATE TABLE IF NOT EXISTS inspector_meta (
    key text PRIMARY KEY,
    value text NOT NULL
);

INSERT INTO inspector_meta (key, value)
VALUES ('schema', 'live_graph_v1')
ON CONFLICT (key) DO NOTHING;
