-- INTERSECT 实现。与 q3.sql 接受相同参数并返回相同列，可分别执行 EXPLAIN。
-- Q3 哪些蛋白同时具有指定的两个直接正向 GO 术语？
-- 参数 go_a, go_b text（两个不同主 GO ID），evidence_category text（NULL 表示所有证据）。
-- 返回 accession, protein_name, genes jsonb（gene_id,stable_id,symbol）, evidence_per_term jsonb（GO ID → 证据代码数组）。
WITH eligible AS (
    SELECT a.protein_id, a.go_id, a.evidence_code
    FROM ref.annotation a JOIN ref.evidence_code e ON e.code = a.evidence_code
    WHERE a.is_active AND NOT a.is_not AND a.go_id IN (%(go_a)s::text, %(go_b)s::text)
      AND (%(evidence_category)s::text IS NULL OR e.category = %(evidence_category)s)
), hits AS (
    SELECT protein_id FROM eligible WHERE go_id = %(go_a)s AND %(go_a)s::text <> %(go_b)s::text
    INTERSECT
    SELECT protein_id FROM eligible WHERE go_id = %(go_b)s
), per_term AS (
    SELECT e.protein_id, e.go_id, array_agg(DISTINCT e.evidence_code ORDER BY e.evidence_code) AS codes
    FROM eligible e JOIN hits h USING (protein_id)
    GROUP BY e.protein_id, e.go_id
), evidence AS (
    SELECT protein_id, jsonb_object_agg(go_id, codes) AS evidence_per_term
    FROM per_term GROUP BY protein_id
)
SELECT p.accession, p.protein_name,
       coalesce((SELECT jsonb_agg(jsonb_build_object(
                            'gene_id', g.gene_id, 'stable_id', g.stable_id, 'symbol', g.symbol
                        ) ORDER BY g.symbol COLLATE "C", g.gene_id)
                 FROM ref.gene g WHERE g.is_active AND EXISTS (
                     SELECT FROM ref.gene_protein gp
                     WHERE gp.gene_id = g.gene_id AND gp.protein_id = p.protein_id
                 )), '[]'::jsonb) AS genes,
       e.evidence_per_term
FROM evidence e JOIN ref.protein p USING (protein_id)
WHERE p.is_active ORDER BY p.accession COLLATE "C"
