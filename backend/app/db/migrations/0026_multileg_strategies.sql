-- Phase 7: multi-leg option strategy groups.
-- Orders already exist in app.paper_orders.  A strategy group links legs together
-- so the UI can show them as a unit and enforce combined margin at submission time.

CREATE TABLE app.paper_strategies (
    id              BIGSERIAL PRIMARY KEY,
    account_id      BIGINT NOT NULL REFERENCES app.paper_accounts(id) ON DELETE CASCADE,
    strategy_type   TEXT NOT NULL,          -- 'iron_condor', 'straddle', etc.
    underlying      TEXT NOT NULL,          -- e.g. 'NSE:NIFTY'
    expiry_date     DATE,                   -- NULL for stock strategies
    status          TEXT NOT NULL DEFAULT 'open'
                        CHECK (status IN ('open', 'closed', 'expired')),
    max_risk_paisa  BIGINT,                 -- pre-computed max loss (NULL = unlimited)
    net_premium_paisa BIGINT NOT NULL,      -- positive = credit, negative = debit
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    closed_at       TIMESTAMPTZ
);

-- Links each leg order to its strategy group.
ALTER TABLE app.paper_orders
    ADD COLUMN strategy_id BIGINT REFERENCES app.paper_strategies(id) ON DELETE SET NULL;

CREATE INDEX paper_orders_strategy ON app.paper_orders (strategy_id)
    WHERE strategy_id IS NOT NULL;
