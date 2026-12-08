-- Preserve the input order for diagnostics, deduplicate by resolved gene for the write.
WITH target AS MATERIALIZED (
    SELECT set_id, owner_id FROM app.gene_set WHERE set_id = %(id)s FOR UPDATE
), writable AS (
    SELECT set_id FROM target WHERE owner_id = %(user_id)s
), inputs AS (
    SELECT u.input, u.ord, upper(btrim(u.input)) AS term
    FROM writable CROSS JOIN unnest(%(identifiers)s::text[]) WITH ORDINALITY AS u(input, ord)
), candidates AS (
    SELECT DISTINCT s.term_norm, g.gene_id, g.stable_id, g.symbol
    FROM (SELECT DISTINCT term FROM inputs) i
    JOIN ref.v_gene_search s ON s.term_norm = i.term
    JOIN ref.gene g USING (gene_id)
), matches AS (
    SELECT term_norm, count(*) AS n,
           jsonb_agg(jsonb_build_object('gene_id', gene_id, 'stable_id', stable_id, 'symbol', symbol)
                     ORDER BY symbol COLLATE "C", gene_id) AS choices
    FROM candidates GROUP BY term_norm
), selected AS (
    SELECT DISTINCT ON (c.gene_id) c.gene_id, i.input
    FROM inputs i JOIN candidates c ON c.term_norm=i.term JOIN matches m ON m.term_norm=i.term
    WHERE m.n=1 OR %(on_ambiguous)s='all'
    ORDER BY c.gene_id, i.ord
), inserted AS (
    INSERT INTO app.gene_set_member (set_id, gene_id, input_identifier)
    SELECT w.set_id, s.gene_id, s.input FROM writable w CROSS JOIN selected s ORDER BY s.gene_id
    ON CONFLICT (set_id, gene_id) DO NOTHING RETURNING gene_id
), touched AS (
    UPDATE app.gene_set gs SET updated_at=statement_timestamp()
    WHERE gs.set_id=%(id)s AND gs.owner_id=%(user_id)s AND EXISTS (SELECT FROM inserted)
)
SELECT (SELECT owner_id FROM target) AS owner_id, (SELECT count(*) FROM inserted) AS added,
       (SELECT count(*) FROM selected) - (SELECT count(*) FROM inserted) AS already_present,
       ARRAY(SELECT i.input FROM inputs i LEFT JOIN matches m ON m.term_norm=i.term
             WHERE m.n IS NULL ORDER BY i.ord) AS unmapped,
       ARRAY(SELECT jsonb_build_object('input', i.input, 'candidates', m.choices)
             FROM inputs i JOIN matches m ON m.term_norm=i.term WHERE m.n>1 ORDER BY i.ord) AS ambiguous
