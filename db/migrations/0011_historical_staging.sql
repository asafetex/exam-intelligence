CREATE TABLE historical_artifact (
    artifact_id TEXT PRIMARY KEY,
    source_package TEXT NOT NULL,
    logical_path TEXT NOT NULL,
    media_type TEXT NOT NULL,
    byte_size INTEGER NOT NULL CHECK(byte_size >= 0),
    sha256 TEXT NOT NULL,
    manifest_status TEXT NOT NULL,
    read_status TEXT NOT NULL CHECK(read_status IN ('read','not_read','failed')),
    source_id TEXT REFERENCES source_asset(source_id),
    UNIQUE(source_package, logical_path)
);

CREATE TABLE historical_projection (
    projection_id TEXT PRIMARY KEY,
    record_id TEXT NOT NULL UNIQUE REFERENCES ingestion_record(record_id),
    artifact_id TEXT NOT NULL REFERENCES historical_artifact(artifact_id),
    projection_kind TEXT NOT NULL,
    source_record_id TEXT,
    physical_locator TEXT NOT NULL,
    raw_record_sha256 TEXT NOT NULL,
    eligibility TEXT NOT NULL DEFAULT 'ineligible' CHECK(eligibility = 'ineligible'),
    homologation_status TEXT NOT NULL DEFAULT 'unverified' CHECK(homologation_status = 'unverified'),
    alerts_json TEXT NOT NULL DEFAULT '[]',
    gaps_json TEXT NOT NULL DEFAULT '[]',
    conflict_json TEXT NOT NULL DEFAULT '[]',
    UNIQUE(artifact_id, physical_locator)
);
CREATE INDEX idx_historical_projection_external ON historical_projection(projection_kind, source_record_id);

CREATE TABLE historical_crosswalk_candidate (
    candidate_id TEXT PRIMARY KEY,
    left_projection_id TEXT NOT NULL REFERENCES historical_projection(projection_id),
    right_projection_id TEXT NOT NULL REFERENCES historical_projection(projection_id),
    match_method TEXT NOT NULL,
    confidence REAL NOT NULL CHECK(confidence >= 0 AND confidence <= 1),
    evidence_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'candidate' CHECK(status IN ('candidate','ambiguous','rejected')),
    UNIQUE(left_projection_id, right_projection_id, match_method)
);
CREATE INDEX idx_historical_crosswalk_status ON historical_crosswalk_candidate(status, match_method);
