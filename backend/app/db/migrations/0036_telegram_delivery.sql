-- Telegram alert management: configurable per-category subscriptions and cooldowns, a single
-- global quiet-hours window, and a durable delivery ledger (every attempt, not only successes).
-- Critical categories (risk_alert, system_alert, recovery) are a code-level invariant in
-- app/broker/telegram_delivery.py, never a DB toggle: "never suppress a new or worsening
-- critical condition" (UPGRADE_PLAN.md) must not be defeatable by an admin mistake.
CREATE TABLE app.notification_categories (
    category text PRIMARY KEY,
    enabled boolean NOT NULL DEFAULT true,
    cooldown_minutes integer NOT NULL DEFAULT 0 CHECK (cooldown_minutes >= 0),
    updated_at timestamptz NOT NULL DEFAULT now()
);

INSERT INTO app.notification_categories (category, enabled, cooldown_minutes) VALUES
    ('position_change', true, 0),
    ('watchlist_signal', true, 10),
    ('confirmed_signal', true, 5),
    ('developing_signal', true, 15),
    ('btst', true, 0),
    ('risk_alert', true, 0),
    ('system_alert', true, 0),
    ('recovery', true, 0),
    ('eod_review', true, 0),
    ('test', true, 0);

-- Single global quiet-hours window (IST, the only market timezone this app operates in).
-- A null window with enabled=true would be meaningless; the app treats enabled=false as
-- "no quiet hours configured" regardless of the stored times.
CREATE TABLE app.notification_quiet_hours (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    enabled boolean NOT NULL DEFAULT false,
    start_time time NOT NULL DEFAULT '22:00',
    end_time time NOT NULL DEFAULT '07:00',
    updated_at timestamptz NOT NULL DEFAULT now()
);
INSERT INTO app.notification_quiet_hours (singleton) VALUES (true);

-- Every send attempt, including suppressed ones — a delivery ledger must show what was held
-- back and why, not only what went out.
CREATE TABLE app.notification_deliveries (
    id bigserial PRIMARY KEY,
    category text NOT NULL,
    sent_at timestamptz NOT NULL,
    status text NOT NULL
        CHECK (status IN (
            'sent', 'failed', 'suppressed_disabled', 'suppressed_quiet_hours',
            'suppressed_dedup'
        )),
    critical boolean NOT NULL DEFAULT false,
    dedupe_key text,
    summary text NOT NULL
);
CREATE INDEX notification_deliveries_sent_at_idx ON app.notification_deliveries (sent_at DESC);
CREATE INDEX notification_deliveries_dedupe_idx
    ON app.notification_deliveries (dedupe_key, sent_at DESC)
    WHERE dedupe_key IS NOT NULL;
