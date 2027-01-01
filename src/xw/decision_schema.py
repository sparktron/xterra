"""Schema for context-bound human decision history."""

DECISIONS = """
CREATE TABLE IF NOT EXISTS human_decision_events (
    id INTEGER PRIMARY KEY,
    thread_id INTEGER NOT NULL,
    claim_key TEXT NOT NULL,
    signature TEXT NOT NULL,
    claim_text TEXT NOT NULL,
    verdict TEXT,
    note TEXT NOT NULL,
    created_at TEXT NOT NULL,
    supersedes_id INTEGER UNIQUE REFERENCES human_decision_events(id)
);
CREATE INDEX IF NOT EXISTS human_decision_events_context
    ON human_decision_events(thread_id, claim_key, signature, id DESC);
"""
