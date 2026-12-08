-- Keep the exact files and undo information for a logical import (including force).
-- The current ref projections and the public import/report contracts stay intact.
CREATE TABLE etl.batch_file (
    batch_id bigint NOT NULL REFERENCES etl.import_batch,
    file_name text NOT NULL,
    sha256 text NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    row_count bigint NOT NULL CHECK (row_count >= 0),
    PRIMARY KEY (batch_id, file_name)
);
CREATE TABLE etl.batch_undo (
    batch_id bigint PRIMARY KEY REFERENCES etl.import_batch,
    before_state jsonb NOT NULL,
    supersedes_batch_id bigint REFERENCES etl.import_batch,
    rolled_back_at timestamptz,
    CHECK (supersedes_batch_id IS DISTINCT FROM batch_id)
);
