CREATE TABLE ingestion_review_event (
    review_event_id TEXT PRIMARY KEY,
    record_id TEXT NOT NULL REFERENCES ingestion_record(record_id),
    reviewer TEXT NOT NULL,
    decision TEXT NOT NULL CHECK(decision IN ('accepted','rejected')),
    reason TEXT NOT NULL,
    occurred_at TEXT NOT NULL,
    decision_snapshot_json TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX idx_ingestion_review_record ON ingestion_review_event(record_id, occurred_at);
