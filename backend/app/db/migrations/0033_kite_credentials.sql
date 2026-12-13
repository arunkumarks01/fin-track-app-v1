CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE app.kite_credentials (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    ciphertext bytea NOT NULL,
    updated_at timestamptz NOT NULL DEFAULT now()
);
