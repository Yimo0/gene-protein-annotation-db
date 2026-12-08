-- Q5 按 GO 类别、证据类别或证据代码分组，有多少种蛋白、多少条注释？
-- 参数 group_by text（aspect / evidence_category / evidence_code），set_id bigint（NULL 为全库）。
-- 返回 group, n_proteins, n_annotations。集合范围用 EXISTS，避免多个映射来源使计数翻倍。
WITH scoped AS (
    SELECT CASE %(group_by)s::text WHEN 'aspect' THEN t.aspect
               WHEN 'evidence_category' THEN e.category WHEN 'evidence_code' THEN e.code END AS bucket,
           a.protein_id
    FROM ref.annotation a
    JOIN ref.protein p ON p.protein_id = a.protein_id AND p.is_active
    JOIN ref.go_term t USING (go_id)
    JOIN ref.evidence_code e ON e.code = a.evidence_code
    WHERE a.is_active AND NOT a.is_not
      AND (%(set_id)s::bigint IS NULL OR EXISTS (
          SELECT FROM app.gene_set_member m JOIN ref.gene_protein gp USING (gene_id)
          WHERE m.set_id = %(set_id)s AND gp.protein_id = a.protein_id
      ))
)
SELECT bucket AS "group", count(DISTINCT protein_id) AS n_proteins, count(*) AS n_annotations
FROM scoped WHERE bucket IS NOT NULL GROUP BY bucket ORDER BY bucket COLLATE "C"
