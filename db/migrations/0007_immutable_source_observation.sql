CREATE TABLE source_observation (
    observation_id TEXT PRIMARY KEY,
    batch_id TEXT NOT NULL REFERENCES import_batch(batch_id),
    source_id TEXT NOT NULL REFERENCES source_asset(source_id),
    raw_sha256 TEXT NOT NULL,
    raw_envelope BLOB NOT NULL,
    observed_at TEXT NOT NULL
);
CREATE INDEX idx_source_observation_batch ON source_observation(batch_id, observed_at);
CREATE TRIGGER source_observation_no_update
BEFORE UPDATE ON source_observation BEGIN
    SELECT RAISE(ABORT, 'source observations are append-only');
END;
CREATE TRIGGER source_observation_no_delete
BEFORE DELETE ON source_observation BEGIN
    SELECT RAISE(ABORT, 'source observations are append-only');
END;
