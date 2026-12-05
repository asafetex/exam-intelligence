CREATE TRIGGER attempt_no_update
BEFORE UPDATE ON attempt BEGIN
    SELECT RAISE(ABORT, 'attempts are append-only');
END;
CREATE TRIGGER attempt_no_delete
BEFORE DELETE ON attempt BEGIN
    SELECT RAISE(ABORT, 'attempts are append-only');
END;

-- Prevent a parent delete from erasing an attempt via ON DELETE CASCADE.
CREATE TRIGGER session_item_with_attempt_no_delete
BEFORE DELETE ON session_item
WHEN EXISTS (SELECT 1 FROM attempt WHERE attempt.session_item_id = OLD.session_item_id)
BEGIN
    SELECT RAISE(ABORT, 'attempts are append-only');
END;
