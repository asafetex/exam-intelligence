ALTER TABLE answer_key ADD COLUMN authority_status TEXT NOT NULL DEFAULT 'unverified';
ALTER TABLE answer_key ADD COLUMN source_document_sha256 TEXT;
ALTER TABLE answer_key ADD COLUMN supersedes_key_id TEXT REFERENCES answer_key(answer_key_id);
ALTER TABLE answer_key ADD COLUMN verified_by TEXT;
ALTER TABLE answer_key ADD COLUMN verification_reason TEXT;
CREATE INDEX idx_answer_key_occurrence_authority_published
    ON answer_key(occurrence_id, authority_status, published_at DESC);
