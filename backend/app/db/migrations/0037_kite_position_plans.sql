-- Manual thesis/stop/target recorded by the user for a real Kite position. Kite itself
-- carries no FinTrack-originated trade plan (unlike a paper position, which can be traced
-- back to the scoring candidate that produced it) — this is the honest substitute: either
-- the user has recorded one, or the position monitoring view says so plainly. There is
-- exactly one real Kite account, so (exchange, tradingsymbol) is a stable key.
CREATE TABLE app.kite_position_plans (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    exchange      text NOT NULL,
    tradingsymbol text NOT NULL,
    thesis        text CHECK (thesis IS NULL OR char_length(thesis) BETWEEN 1 AND 1000),
    stop_paisa    bigint CHECK (stop_paisa IS NULL OR stop_paisa > 0),
    target_paisa  bigint CHECK (target_paisa IS NULL OR target_paisa > 0),
    created_at    timestamptz NOT NULL DEFAULT now(),
    updated_at    timestamptz NOT NULL DEFAULT now(),
    UNIQUE (exchange, tradingsymbol)
);
