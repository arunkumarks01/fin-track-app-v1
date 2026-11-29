-- Pipeline scoring tables: market regime, per-symbol candidate scores, outcome tracking.

-- Daily market regime snapshot stored after each morning scan.
CREATE TABLE app.market_regime_daily (
    trade_date              date        PRIMARY KEY,
    regime                  text        NOT NULL CHECK (regime IN ('bull', 'neutral', 'caution', 'bear')),
    regime_score            integer     NOT NULL,
    vix_close_bps           integer,
    vix_regime              text        CHECK (vix_regime IN ('low', 'normal', 'elevated', 'high')),
    breadth_pct             integer     CHECK (breadth_pct BETWEEN 0 AND 100),
    fii_long_bps            integer     CHECK (fii_long_bps BETWEEN 0 AND 10000),
    detail                  text        NOT NULL,
    computed_at             timestamptz NOT NULL DEFAULT now()
);

-- Per-symbol pipeline score stored during each scan (queryable, normalized form of scan JSON).
CREATE TABLE app.candidate_scores_daily (
    id                      bigserial   PRIMARY KEY,
    symbol                  text        NOT NULL,
    mode                    text        NOT NULL CHECK (mode IN ('swing', 'intraday')),
    trade_date              date        NOT NULL,
    computed_at             timestamptz NOT NULL,
    setup_type              text        CHECK (setup_type IN ('BREAKOUT', 'PULLBACK', 'NONE')),
    regime                  text        NOT NULL CHECK (regime IN ('bull', 'neutral', 'caution', 'bear')),
    blocked                 boolean     NOT NULL DEFAULT false,
    block_reasons           text[]      NOT NULL DEFAULT '{}',
    total_score             integer     NOT NULL,
    stage_json              jsonb       NOT NULL,
    UNIQUE (symbol, mode, trade_date)
);
CREATE INDEX candidate_scores_date_idx   ON app.candidate_scores_daily (trade_date DESC);
CREATE INDEX candidate_scores_symbol_idx ON app.candidate_scores_daily (symbol, trade_date DESC);

-- Forward outcome tracking for scored candidates.
CREATE TABLE app.candidate_outcomes (
    id                      bigserial   PRIMARY KEY,
    score_id                bigint      REFERENCES app.candidate_scores_daily (id) ON DELETE SET NULL,
    symbol                  text        NOT NULL,
    mode                    text        NOT NULL,
    scored_date             date        NOT NULL,
    setup_type              text,
    entry_date              date,
    entry_paisa             integer,
    exit_date               date,
    exit_paisa              integer,
    result_bps              integer,    -- (exit - entry) / entry in bps; long = positive if profitable
    hit_target              boolean,
    hit_stop                boolean,
    max_favorable_bps       integer,    -- max intraday favourable excursion in bps
    max_adverse_bps         integer,    -- max intraday adverse excursion in bps
    bars_held               integer,
    notes                   text,
    recorded_at             timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX candidate_outcomes_symbol_idx ON app.candidate_outcomes (symbol, scored_date DESC);
