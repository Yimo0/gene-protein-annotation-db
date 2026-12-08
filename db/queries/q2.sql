-- Q2 指定蛋白有哪些当前注释、证据和来源？
-- 参数 accession text，aspect / evidence_category / evidence_code text（NULL 表示全部），
-- include_not boolean（false 为直接正向注释）。batch_id、source_version 指最近见到该行的批次。
-- 返回 annotation_id, go_id, go_name, aspect, relation, is_not, evidence_code, evidence_category,
-- reference, with_from, assigned_by, annotation_date, extension, isoform_form_id, source_version, batch_id。
SELECT a.annotation_id, a.go_id, t.name AS go_name, t.aspect, a.relation, a.is_not,
       a.evidence_code, e.category AS evidence_category, a.reference, a.with_from, a.assigned_by,
       a.annotation_date, a.extension, a.isoform_form_id, b.source_version, b.batch_id
FROM ref.protein p JOIN ref.annotation a USING (protein_id)
JOIN ref.go_term t USING (go_id)
JOIN ref.evidence_code e ON e.code = a.evidence_code
JOIN etl.import_batch b ON b.batch_id = a.last_seen_batch_id
WHERE p.accession = upper(%(accession)s::text) AND p.is_active AND a.is_active
  AND (%(include_not)s::boolean OR NOT a.is_not)
  AND (%(aspect)s::text IS NULL OR t.aspect = %(aspect)s)
  AND (%(evidence_category)s::text IS NULL OR e.category = %(evidence_category)s)
  AND (%(evidence_code)s::text IS NULL OR a.evidence_code = %(evidence_code)s)
ORDER BY a.go_id, a.annotation_id
