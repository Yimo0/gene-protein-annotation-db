-- Batches 4 and 5 are consecutive releases. Batch 6 is a failed retry of version 5.
INSERT INTO etl.import_batch (
    source, source_url, source_version, accessed_at, file_name, sha256, snapshot_id, status,
    n_read, n_inserted, n_unchanged, n_duplicate, n_rejected, n_unmapped, n_retired,
    error_message, started_by, started_at, finished_at
)
SELECT source, 'urn:gpdb:mini:' || file_name, version, day, file_name,
       encode(sha256(convert_to(file_name || '/' || version, 'UTF8')), 'hex'),
       snapshot_id, status, n_read, n_inserted, n_unchanged, n_duplicate,
       n_rejected, n_unmapped, n_retired, error_message, 'fixture', day, day + interval '1 minute'
FROM (VALUES
    (1, 'gene_list',   'genes-1', 'genes.tsv',   'mini-1', 'succeeded', 11, 11, 0, 0, 0, 0, 0, NULL),
    (2, 'uniprot',     'up-1',    'uniprot.tsv', 'mini-1', 'succeeded', 12, 12, 0, 0, 0, 0, 0, NULL),
    (3, 'go_ontology', 'go-1',    'go.tsv',      'mini-1', 'succeeded',  5,  5, 0, 0, 0, 0, 0, NULL),
    (4, 'go_gaf',      'gaf-1',   'old.gaf',     'mini-1', 'succeeded',  4,  4, 0, 0, 0, 0, 0, NULL),
    (5, 'go_gaf',      'gaf-2',   'current.gaf', 'mini-2', 'succeeded', 21, 15, 3, 1, 1, 1, 1, NULL),
    (6, 'go_gaf',      'gaf-2',   'retry.gaf',   'mini-2', 'failed',     0,  0, 0, 0, 0, 0, 0, 'Checksum mismatch')
) v(ord, source, version, file_name, snapshot_id, status, n_read, n_inserted, n_unchanged,
    n_duplicate, n_rejected, n_unmapped, n_retired, error_message)
CROSS JOIN LATERAL (SELECT timestamptz '2025-01-01 12:00:00+00' + (ord - 1) * interval '1 day' AS day) d
ORDER BY ord;

INSERT INTO etl.import_issue (batch_id, line_no, source_id, issue_type, reason, raw_line) VALUES
    (5, 20, 'Q9ZZZ9',     'unmapped',  'No matching protein accession', 'UniProtKB' || chr(9) || 'Q9ZZZ9'),
    (5, 21, 'P38398',     'duplicate', 'Repeated GAF row in this file', NULL),
    (5, 22, 'GO:BAD',     'rejected',  'Malformed GO identifier',       NULL);
