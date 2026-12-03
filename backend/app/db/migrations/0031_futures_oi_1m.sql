-- Per-minute near-month futures OI for tracked underlyings.
-- Separate from ohlcv_1m because (a) futures contracts roll monthly and have
-- different tokens from the equity/index bars already in ohlcv_1m, and
-- (b) OI is a snapshot (last value wins) not a flow metric.
CREATE TABLE app.futures_oi_1m (
    ts          timestamptz NOT NULL,
    underlying  text        NOT NULL,
    expiry      date        NOT NULL,
    close_paisa integer     NOT NULL CHECK (close_paisa > 0),
    volume      bigint      NOT NULL CHECK (volume >= 0),
    oi          integer     NOT NULL CHECK (oi >= 0),
    PRIMARY KEY (underlying, ts)
);

CREATE INDEX idx_futures_oi_1m_underlying_ts
    ON app.futures_oi_1m (underlying, ts DESC);

SELECT create_hypertable(
    'app.futures_oi_1m',
    by_range('ts'),
    create_default_indexes => false
);
