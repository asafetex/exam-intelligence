CREATE TABLE hre_match_cache (
    cache_key TEXT PRIMARY KEY,
    engine_version TEXT NOT NULL,
    result_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE hre_run (
    run_id TEXT PRIMARY KEY,
    record_id TEXT NOT NULL REFERENCES ingestion_record(record_id),
    cache_key TEXT NOT NULL REFERENCES hre_match_cache(cache_key),
    candidate_budget INTEGER NOT NULL CHECK(candidate_budget BETWEEN 1 AND 500),
    candidates_scored INTEGER NOT NULL CHECK(candidates_scored BETWEEN 0 AND candidate_budget),
    status TEXT NOT NULL CHECK(status IN ('manual_review','abstain')),
    result_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX idx_hre_run_record ON hre_run(record_id, created_at);
CREATE TRIGGER hre_run_no_update BEFORE UPDATE ON hre_run BEGIN
    SELECT RAISE(ABORT, 'HRE runs are append-only');
END;
CREATE TRIGGER hre_run_no_delete BEFORE DELETE ON hre_run BEGIN
    SELECT RAISE(ABORT, 'HRE runs are append-only');
END;
