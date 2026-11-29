-- Journal: one entry per closed trade, keyed by account + symbol + open date.
-- thesis is written before/at entry; review is written after close.
-- open_day is the date of the first fill for that position (from paper_fills).
CREATE TABLE app.paper_journal (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    account_id  bigint NOT NULL REFERENCES app.paper_accounts(id) ON DELETE CASCADE,
    symbol      text NOT NULL,
    open_day    date NOT NULL,
    thesis      text NOT NULL CHECK (char_length(thesis) BETWEEN 1 AND 1000),
    review      text CHECK (review IS NULL OR char_length(review) BETWEEN 1 AND 1000),
    created_at  timestamptz NOT NULL DEFAULT now(),
    updated_at  timestamptz NOT NULL DEFAULT now(),
    UNIQUE (account_id, symbol, open_day)
);

CREATE INDEX paper_journal_account ON app.paper_journal (account_id, open_day DESC);
