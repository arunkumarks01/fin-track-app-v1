-- RBI 91-day T-bill auction results: the shared risk-free rate assumption for option pricing
-- (Greeks, risk scenarios, scoring, BTST; see app/analytics/assumptions.py). No new table for
-- dividends — those are resolved on read from app.corporate_actions + app.adjustment_days.
--
-- cutoff_price_1e4 is RBI's published cut-off price per Rs.100 face value, scaled by 10^4 to
-- keep its full 4-decimal precision exactly (e.g. 98.5651 -> 985651): this is a pricing ratio,
-- not a rupee amount, so it is deliberately NOT paisa-scaled (2 decimals would lose precision
-- that materially shifts the derived continuous rate).
CREATE TABLE app.tbill_auctions (
    id                  bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    term_days           smallint NOT NULL CHECK (term_days > 0),
    auction_date        date NOT NULL,
    cutoff_price_1e4    bigint NOT NULL CHECK (cutoff_price_1e4 > 0),
    ytm_simple_bps      integer,
    rate_continuous_bps integer NOT NULL,
    source_url          text NOT NULL CHECK (char_length(source_url) BETWEEN 1 AND 500),
    raw_excerpt         text NOT NULL CHECK (char_length(raw_excerpt) BETWEEN 1 AND 2000),
    fetched_at          timestamptz NOT NULL,
    verified            boolean NOT NULL DEFAULT false,
    UNIQUE (term_days, auction_date)
);
CREATE INDEX tbill_auctions_term_date ON app.tbill_auctions (term_days, auction_date DESC);
