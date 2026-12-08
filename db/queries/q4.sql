-- Q4 两个可读集合的交集、并集、A−B 和 B−A 是什么？
-- 参数 a, b bigint（调用方验证可读权限），op text（intersection / union / a_minus_b / b_minus_a）。
-- 返回一行 counts jsonb（a,b,intersection,union,a_only,b_only）及 items jsonb（gene_id,stable_id,symbol）。
WITH a AS (SELECT gene_id FROM app.gene_set_member WHERE set_id = %(a)s::bigint),
     b AS (SELECT gene_id FROM app.gene_set_member WHERE set_id = %(b)s::bigint),
     both_sets AS (SELECT gene_id FROM a INTERSECT SELECT gene_id FROM b),
     either_set AS (SELECT gene_id FROM a UNION SELECT gene_id FROM b),
     only_a AS (SELECT gene_id FROM a EXCEPT SELECT gene_id FROM b),
     only_b AS (SELECT gene_id FROM b EXCEPT SELECT gene_id FROM a),
     selected AS (
         SELECT gene_id FROM both_sets WHERE %(op)s::text = 'intersection'
         UNION ALL SELECT gene_id FROM either_set WHERE %(op)s = 'union'
         UNION ALL SELECT gene_id FROM only_a WHERE %(op)s = 'a_minus_b'
         UNION ALL SELECT gene_id FROM only_b WHERE %(op)s = 'b_minus_a'
     )
SELECT jsonb_build_object(
           'a', (SELECT count(*) FROM a), 'b', (SELECT count(*) FROM b),
           'intersection', (SELECT count(*) FROM both_sets), 'union', (SELECT count(*) FROM either_set),
           'a_only', (SELECT count(*) FROM only_a), 'b_only', (SELECT count(*) FROM only_b)
       ) AS counts,
       coalesce((SELECT jsonb_agg(jsonb_build_object(
                            'gene_id', g.gene_id, 'stable_id', g.stable_id, 'symbol', g.symbol
                        ) ORDER BY g.symbol COLLATE "C", g.gene_id)
                 FROM selected s JOIN ref.gene g USING (gene_id)), '[]'::jsonb) AS items
