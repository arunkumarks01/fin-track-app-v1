-- Decision journal: contemporaneous timed evidence and decision-quality distinct from P&L.
ALTER TABLE app.paper_journal
    ADD COLUMN decision_quality text
        CHECK (decision_quality IS NULL OR decision_quality IN ('good', 'neutral', 'poor')),
    ADD COLUMN decision_quality_note text
        CHECK (decision_quality_note IS NULL OR char_length(decision_quality_note) BETWEEN 1 AND 1000);

-- Append-only: a decision's evidence timeline is never edited or deleted, only extended.
CREATE TABLE app.paper_journal_evidence (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    journal_id  bigint NOT NULL REFERENCES app.paper_journal(id) ON DELETE CASCADE,
    captured_at timestamptz NOT NULL,
    source      text NOT NULL CHECK (char_length(source) BETWEEN 1 AND 60),
    note        text NOT NULL CHECK (char_length(note) BETWEEN 1 AND 1000)
);
CREATE INDEX paper_journal_evidence_journal_idx
    ON app.paper_journal_evidence (journal_id, captured_at);
