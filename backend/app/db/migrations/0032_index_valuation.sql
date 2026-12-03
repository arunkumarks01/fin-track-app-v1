-- NSE's published daily index valuation (P/E, P/B, dividend yield) from
-- ind_close_all_DDMMYYYY.csv. The dividend yield is the input Black-Scholes needs for
-- IV and Greeks, and it differs sharply per index (0.51% PHARMA vs 3.53% IT on
-- 2026-12-02), so there is no sound global default — it is resolved per underlying.
--
-- This is a TRAILING yield: NSE computes it from dividends already paid, not a forecast.
-- Stored with its source file and trade date so an analysis can use only what was
-- published on or before its own timestamp, and so any stored Greek is auditable.
CREATE TABLE app.index_valuation (
    index_symbol    text    NOT NULL,          -- EXCHANGE:TRADINGSYMBOL, e.g. NSE:NIFTY BANK
    trade_date      date    NOT NULL,          -- NSE's "Index Date" for the row
    close_paisa     bigint  NOT NULL CHECK (close_paisa > 0),
    pe              numeric(10, 2) CHECK (pe > 0),
    pb              numeric(10, 2) CHECK (pb > 0),
    -- Trailing dividend yield in basis points. 0 is a real, published value for an index
    -- whose members paid nothing, so it is allowed; NULL means NSE did not publish one.
    div_yield_bps   integer CHECK (div_yield_bps >= 0 AND div_yield_bps <= 20000),
    source_file     text    NOT NULL,          -- the archive file this row was parsed from
    fetched_at      timestamptz NOT NULL,
    PRIMARY KEY (index_symbol, trade_date)
);

CREATE INDEX index_valuation_symbol_date_idx
    ON app.index_valuation (index_symbol, trade_date DESC);
