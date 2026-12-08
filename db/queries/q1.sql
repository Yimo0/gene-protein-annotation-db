-- Q1 哪些基因匹配输入的标识符，歧义时返回哪些候选？
-- 参数 q text，match text（exact / prefix，字面前缀）。每个基因保留最佳匹配。
-- 返回 gene_id, stable_id, symbol, full_name, matched_term, match_type, n_proteins。
WITH input AS (
    SELECT upper(btrim(%(q)s::text)) AS term, %(match)s::text AS mode
), matches AS (
    SELECT s.*, s.term_norm = i.term AS exact_hit,
           CASE s.match_type WHEN 'symbol' THEN 1 WHEN 'hgnc_id' THEN 2
                WHEN 'ncbi_gene_id' THEN 3 WHEN 'ensembl_gene_id' THEN 4
                WHEN 'accession' THEN 5 WHEN 'previous_symbol' THEN 6 ELSE 7 END AS priority
    FROM ref.v_gene_search s CROSS JOIN input i
    WHERE (i.mode = 'exact' AND s.term_norm = i.term)
       OR (i.mode = 'prefix' AND starts_with(s.term_norm, i.term))
), best AS (
    SELECT DISTINCT ON (gene_id) *
    FROM matches
    ORDER BY gene_id, exact_hit DESC, priority, length(matched_term), matched_term COLLATE "C"
)
SELECT g.gene_id, g.stable_id, g.symbol, g.full_name, b.matched_term, b.match_type,
       (SELECT count(DISTINCT gp.protein_id)
        FROM ref.gene_protein gp JOIN ref.protein p USING (protein_id)
        WHERE gp.gene_id = g.gene_id AND p.is_active) AS n_proteins
FROM best b JOIN ref.gene g USING (gene_id)
ORDER BY b.exact_hit DESC, b.priority, g.symbol COLLATE "C", g.gene_id
