-- BTST (buy-today-sell-tomorrow): candidates identified from BTST_EVAL_AFTER_IST, tracked
-- to the next session's verified open. A scan day is always recorded, even with zero
-- candidates (an explicit no-trade outcome, never silence). A trade day can be scanned more
-- than once (continuous ranking through the session): `btst_scans` keys on the scan instant,
-- not the day, and `btst_candidates` holds each symbol/direction's LATEST state, re-ranked on
-- every rescan, with its own rank history kept in `btst_rank_history` so a rank change is
-- explainable rather than silently overwritten.
CREATE TABLE app.btst_scans (
    trade_day date NOT NULL,
    scanned_at timestamptz NOT NULL,
    symbols_evaluated integer NOT NULL CHECK (symbols_evaluated >= 0),
    candidates_found integer NOT NULL CHECK (candidates_found >= 0),
    note text,
    PRIMARY KEY (trade_day, scanned_at)
);

CREATE TABLE app.btst_candidates (
    trade_day date NOT NULL,
    symbol text NOT NULL,
    direction text NOT NULL CHECK (direction IN ('bullish', 'bearish')),
    identified_at timestamptz NOT NULL,
    last_seen_at timestamptz NOT NULL,
    still_active boolean NOT NULL DEFAULT true,
    invalidated_at timestamptz,
    close_paisa integer NOT NULL CHECK (close_paisa > 0),
    evidence jsonb NOT NULL,
    option_contract jsonb,
    historical jsonb NOT NULL,
    -- Rule-based evidence-strength ranking within one scan — never a win probability.
    rank integer CHECK (rank > 0),
    rank_score numeric,
    rank_change jsonb,
    comparison jsonb,
    scenarios jsonb,
    event_risk jsonb,
    next_session date,
    outcome text NOT NULL DEFAULT 'pending'
        CHECK (outcome IN ('pending', 'gap_as_expected', 'gap_against', 'flat')),
    next_open_paisa integer CHECK (next_open_paisa > 0),
    gap_pct numeric,
    reassessed_at timestamptz,
    -- Live premarket/opening check: provisional, from a live quote, never from a verified
    -- bhavcopy, and never written by `reassess()` or vice versa.
    premarket_outcome text CHECK (premarket_outcome IN ('gap_up', 'gap_down', 'flat', 'unavailable')),
    premarket_price_paisa integer CHECK (premarket_price_paisa > 0),
    premarket_checked_at timestamptz,
    PRIMARY KEY (trade_day, symbol, direction)
);
CREATE INDEX btst_candidates_pending_idx
    ON app.btst_candidates (next_session)
    WHERE outcome = 'pending';
CREATE INDEX btst_candidates_premarket_idx
    ON app.btst_candidates (next_session)
    WHERE outcome = 'pending' AND premarket_outcome IS NULL;

-- One row per candidate per scan: the append-only basis for rank-change explanations and
-- for research into developing (never-confirmed) BTST setups, per the cross-cutting rule to
-- preserve every signal and transition.
CREATE TABLE app.btst_rank_history (
    trade_day date NOT NULL,
    scanned_at timestamptz NOT NULL,
    symbol text NOT NULL,
    direction text NOT NULL CHECK (direction IN ('bullish', 'bearish')),
    rank integer NOT NULL CHECK (rank > 0),
    rank_score numeric NOT NULL,
    still_active boolean NOT NULL,
    PRIMARY KEY (trade_day, scanned_at, symbol, direction)
);
