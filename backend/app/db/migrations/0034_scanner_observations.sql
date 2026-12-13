-- Append-only decision evidence for every evaluated strategy, including non-matches.
CREATE TABLE app.scanner_observations (
    mode text NOT NULL CHECK (mode IN ('swing', 'intraday')),
    scan_at timestamptz NOT NULL,
    symbol text NOT NULL,
    strategy_id text NOT NULL,
    strategy_revision integer NOT NULL,
    evaluation_status text NOT NULL,
    lifecycle_state text NOT NULL,
    latest_bar bigint,
    evidence jsonb NOT NULL,
    PRIMARY KEY (mode, scan_at, symbol, strategy_id, strategy_revision)
);
CREATE INDEX scanner_observations_symbol_idx
    ON app.scanner_observations (symbol, mode, scan_at DESC);
CREATE INDEX scanner_observations_previous_idx
    ON app.scanner_observations (mode, symbol, strategy_id, strategy_revision, scan_at DESC);
