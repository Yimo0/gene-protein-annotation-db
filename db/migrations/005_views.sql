CREATE VIEW ref.v_protein_summary AS
WITH symbols AS (
    SELECT gp.protein_id, string_agg(DISTINCT g.symbol, ', ' ORDER BY g.symbol) AS gene_symbols
    FROM ref.gene_protein gp
    JOIN ref.gene g ON g.gene_id = gp.gene_id AND g.is_active
    GROUP BY gp.protein_id
), counts AS (
    SELECT a.protein_id, count(*) AS n_annotations, count(DISTINCT a.go_id) AS n_go_terms,
           count(*) FILTER (WHERE t.aspect = 'P') AS n_p,
           count(*) FILTER (WHERE t.aspect = 'F') AS n_f,
           count(*) FILTER (WHERE t.aspect = 'C') AS n_c,
           count(*) FILTER (WHERE e.category = 'experimental') AS n_experimental
    FROM ref.annotation a
    JOIN ref.go_term t USING (go_id)
    JOIN ref.evidence_code e ON e.code = a.evidence_code
    WHERE a.is_active AND NOT a.is_not
    GROUP BY a.protein_id
)
SELECT p.protein_id, p.accession, p.protein_name, p.is_active,
       coalesce(s.gene_symbols, '') AS gene_symbols,
       coalesce(c.n_annotations, 0) AS n_annotations, coalesce(c.n_go_terms, 0) AS n_go_terms,
       coalesce(c.n_p, 0) AS n_p, coalesce(c.n_f, 0) AS n_f, coalesce(c.n_c, 0) AS n_c,
       coalesce(c.n_experimental, 0) AS n_experimental
FROM ref.protein p
LEFT JOIN symbols s USING (protein_id)
LEFT JOIN counts c USING (protein_id);

CREATE VIEW ref.v_gene_search AS
SELECT upper(g.symbol) AS term_norm, 'symbol'::text AS match_type, g.gene_id, g.symbol AS matched_term
FROM ref.gene g WHERE g.is_active
UNION
SELECT upper(g.stable_id),
       CASE g.id_namespace WHEN 'HGNC' THEN 'hgnc_id' WHEN 'NCBIGene' THEN 'ncbi_gene_id'
                           WHEN 'Ensembl' THEN 'ensembl_gene_id' END,
       g.gene_id, g.stable_id
FROM ref.gene g WHERE g.is_active
UNION
SELECT a.alias_norm, a.alias_type, a.gene_id, a.alias
FROM ref.gene_alias a JOIN ref.gene g USING (gene_id) WHERE g.is_active
UNION
SELECT upper(p.accession), 'accession', gp.gene_id, p.accession
FROM ref.gene_protein gp JOIN ref.gene g USING (gene_id) JOIN ref.protein p USING (protein_id)
WHERE g.is_active AND p.is_active;

CREATE VIEW ref.v_annotation_stats AS
SELECT t.aspect, e.category AS evidence_category,
       count(DISTINCT a.protein_id) AS n_proteins, count(*) AS n_annotations
FROM ref.annotation a
JOIN ref.protein p ON p.protein_id = a.protein_id AND p.is_active
JOIN ref.go_term t USING (go_id)
JOIN ref.evidence_code e ON e.code = a.evidence_code
WHERE a.is_active AND NOT a.is_not
GROUP BY t.aspect, e.category;

CREATE VIEW etl.v_import_batch_report AS
SELECT b.*, coalesce(i.issue_unmapped, 0) AS issue_unmapped,
       coalesce(i.issue_duplicate, 0) AS issue_duplicate, coalesce(i.issue_rejected, 0) AS issue_rejected
FROM etl.import_batch b
LEFT JOIN (
    SELECT batch_id, count(*) FILTER (WHERE issue_type = 'unmapped') AS issue_unmapped,
           count(*) FILTER (WHERE issue_type = 'duplicate') AS issue_duplicate,
           count(*) FILTER (WHERE issue_type = 'rejected') AS issue_rejected
    FROM etl.import_issue GROUP BY batch_id
) i USING (batch_id);
