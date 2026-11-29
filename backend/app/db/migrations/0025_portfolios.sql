-- Named portfolios for multi-stock hold/sell/buy-more analysis.
-- Each portfolio holds a list of symbols with quantity and average cost (integer paisa).
-- Analysis runs candidate_report() per holding and derives a recommendation.

CREATE TABLE app.portfolios (
    id          BIGSERIAL PRIMARY KEY,
    name        TEXT NOT NULL CHECK (length(trim(name)) >= 1 AND length(name) <= 100),
    description TEXT CHECK (description IS NULL OR length(description) <= 500),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE app.portfolio_holdings (
    id           BIGSERIAL PRIMARY KEY,
    portfolio_id BIGINT NOT NULL REFERENCES app.portfolios(id) ON DELETE CASCADE,
    symbol       TEXT NOT NULL
                     CHECK (symbol ~ '^[A-Za-z]+:[A-Za-z0-9 .&_-]{1,64}$'),
    quantity     INT NOT NULL CHECK (quantity > 0),
    cost_paisa   BIGINT NOT NULL CHECK (cost_paisa > 0),
    added_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (portfolio_id, symbol)
);
