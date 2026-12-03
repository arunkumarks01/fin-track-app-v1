-- Index constituent lists downloaded from NSE's archive.
-- Each row is one member of one index as of one download date.
-- Multiple effective_dates exist as the list changes over time.
CREATE TABLE app.index_constituents (
    index_symbol   text        NOT NULL,  -- e.g. 'NSE:NIFTY 50'
    member_symbol  text        NOT NULL,  -- e.g. 'NSE:RELIANCE'
    company_name   text,
    industry       text,
    series         text        NOT NULL DEFAULT 'EQ',
    isin           text,
    weight_pct     numeric(8,4),
    effective_date date        NOT NULL,
    fetched_at     timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (index_symbol, member_symbol, effective_date)
);

CREATE INDEX idx_index_constituents_lookup
    ON app.index_constituents (index_symbol, effective_date DESC);
