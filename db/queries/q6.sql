-- Q6 一次导入如何结算，哪些源标识符未映射，哪些输入被判重复或拒绝？
-- 参数 batch_id bigint，issue_type text（NULL 为全部，可取 unmapped / duplicate / rejected）。
-- 返回 etl.v_import_batch_report 的全部列，另有 unmapped_ids text[] 和 issues jsonb。
-- issues 元素为 line_no, source_id, issue_type, reason；issue_type 仅过滤清单，计数和未映射 ID 始终为整批。
SELECT r.*,
       ARRAY(SELECT DISTINCT i.source_id FROM etl.import_issue i
             WHERE i.batch_id = r.batch_id AND i.issue_type = 'unmapped' AND i.source_id IS NOT NULL
             ORDER BY i.source_id) AS unmapped_ids,
       coalesce((SELECT jsonb_agg(jsonb_build_object(
                            'line_no', i.line_no, 'source_id', i.source_id,
                            'issue_type', i.issue_type, 'reason', i.reason
                        ) ORDER BY i.line_no, i.issue_id)
                 FROM etl.import_issue i WHERE i.batch_id = r.batch_id
                   AND (%(issue_type)s::text IS NULL OR i.issue_type = %(issue_type)s)), '[]'::jsonb) AS issues
FROM etl.v_import_batch_report r WHERE r.batch_id = %(batch_id)s::bigint
