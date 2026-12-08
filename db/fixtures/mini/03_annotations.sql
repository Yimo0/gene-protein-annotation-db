-- ord fixes annotation_id. The hash is SHA-256 of the UTF-8, tab-joined 17 GAF fields.
WITH examples (ord, protein_id, go_id, relation, is_not, evidence_code, with_from, extension, isoform) AS (
    VALUES
        (1,   1, 'GO:0006281', 'involved_in', false, 'IMP', NULL, NULL, NULL),
        (2,   1, 'GO:0005634', 'located_in',  false, 'IDA', NULL, NULL, NULL),
        (3,   1, 'GO:0003677', 'enables',     false, 'IDA', NULL, NULL, NULL),
        (4,   2, 'GO:0006281', 'involved_in', false, 'IMP', NULL, NULL, NULL),
        (5,   1, 'GO:0006281', 'involved_in', false, 'IEA', 'InterPro:IPR001357', NULL, NULL),
        (6,   1, 'GO:0003677', 'enables',     true,  'IDA', NULL, NULL, 'UniProtKB:P38398-2'),
        (7,   2, 'GO:0005634', 'located_in',  false, 'IDA', NULL, NULL, NULL),
        (8,   3, 'GO:0006281', 'involved_in', false, 'IMP', NULL, NULL, NULL),
        (9,   3, 'GO:0005634', 'located_in',  false, 'IEA', 'InterPro:IPR013632', NULL, NULL),
        (10,  3, 'GO:0003677', 'enables',     false, 'IDA', NULL, 'part_of(GO:0005634)', NULL),
        (11,  4, 'GO:0006281', 'involved_in', false, 'IBA', 'PANTHER:PTN000000001', NULL, NULL),
        (12,  5, 'GO:0005634', 'located_in',  false, 'HDA', NULL, NULL, NULL),
        (13,  6, 'GO:0006281', 'involved_in', false, 'TAS', NULL, NULL, NULL),
        (14,  7, 'GO:0006298', 'involved_in', false, 'IMP', NULL, NULL, NULL),
        (15,  8, 'GO:0006298', 'involved_in', false, 'IMP', NULL, NULL, NULL),
        (16,  9, 'GO:0003677', 'enables',     false, 'IDA', NULL, NULL, NULL),
        (17, 10, 'GO:0006289', 'involved_in', false, 'ISS', 'UniProtKB:P07992', NULL, NULL),
        (18, 11, 'GO:0005634', 'located_in',  false, 'HDA', NULL, NULL, NULL),
        (19,  4, 'GO:0005634', 'located_in',  true,  'IDA', NULL, NULL, NULL)
), gaf AS (
    SELECT x.*, p.accession, p.protein_name, g.symbol, t.aspect,
           CASE WHEN x.evidence_code = 'IEA' THEN 'GO_REF:0000002'
                ELSE 'DOI:10.0000/gpdb-mini.' || x.ord END AS reference
    FROM examples x
    JOIN ref.protein p USING (protein_id)
    JOIN ref.gene_protein gp ON gp.protein_id = p.protein_id AND gp.mapping_source = 'hgnc_xref'
    JOIN ref.gene g USING (gene_id)
    JOIN ref.go_term t USING (go_id)
)
INSERT INTO ref.annotation (
    protein_id, go_id, relation, is_not, evidence_code, reference, with_from, assigned_by,
    annotation_date, extension, isoform_form_id, source_version, row_hash, is_active,
    first_batch_id, last_seen_batch_id, retired_batch_id
)
SELECT protein_id, go_id, relation, is_not, evidence_code, reference, with_from, 'MiniFixture',
       date '2025-01-02', extension, isoform, CASE WHEN ord <= 4 THEN 'gaf-1' ELSE 'gaf-2' END,
       encode(sha256(convert_to(concat_ws(chr(9),
           'UniProtKB', accession, symbol, CASE WHEN is_not THEN 'NOT|' ELSE '' END || relation,
           go_id, reference, evidence_code, coalesce(with_from, ''), aspect, protein_name, '',
           'protein', 'taxon:9606', '20250102', 'MiniFixture', coalesce(extension, ''), coalesce(isoform, '')
       ), 'UTF8')), 'hex'),
       ord <> 3, CASE WHEN ord <= 4 THEN 4 ELSE 5 END, CASE WHEN ord = 3 THEN 4 ELSE 5 END,
       CASE WHEN ord = 3 THEN 5 END
FROM gaf ORDER BY ord;
