CREATE TRIGGER answer_key_no_update
BEFORE UPDATE ON answer_key BEGIN
    SELECT RAISE(ABORT, 'answer-key history is append-only');
END;
CREATE TRIGGER answer_key_no_delete
BEFORE DELETE ON answer_key BEGIN
    SELECT RAISE(ABORT, 'answer-key history is append-only');
END;
CREATE TRIGGER ingestion_review_event_no_update
BEFORE UPDATE ON ingestion_review_event BEGIN
    SELECT RAISE(ABORT, 'review history is append-only');
END;
CREATE TRIGGER ingestion_review_event_no_delete
BEFORE DELETE ON ingestion_review_event BEGIN
    SELECT RAISE(ABORT, 'review history is append-only');
END;
