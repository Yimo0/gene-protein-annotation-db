from ._shared import paged, query, required
from .errors import Invalid


def get_protein(conn, *, accession, user_id=None, role=None):
    row = conn.execute(
        """
        SELECT p.protein_id, p.accession, p.entry_name, p.protein_name, p.reviewed, p.seq_length,
               sp.taxon_id, p.entry_version,
               ARRAY(SELECT jsonb_build_object('gene_id', g.gene_id, 'stable_id', g.stable_id, 'symbol', g.symbol)
                     FROM ref.gene g WHERE g.is_active AND EXISTS (
                         SELECT FROM ref.gene_protein gp WHERE gp.protein_id=p.protein_id AND gp.gene_id=g.gene_id
                     ) ORDER BY g.symbol COLLATE "C", g.gene_id) AS genes,
               jsonb_build_object('n_annotations', s.n_annotations, 'n_go_terms', s.n_go_terms,
                   'n_p', s.n_p, 'n_f', s.n_f, 'n_c', s.n_c, 'n_experimental', s.n_experimental) AS summary
        FROM ref.protein p JOIN ref.species sp USING (species_id)
        JOIN ref.v_protein_summary s USING (protein_id)
        WHERE p.accession=upper(%s) AND p.is_active
    """,
        (accession,),
    ).fetchone()
    return required(row, "Protein")


def list_annotations(
    conn,
    *,
    accession,
    aspect=None,
    evidence_category=None,
    evidence_code=None,
    include_not=False,
    page=1,
    page_size=50,
    user_id=None,
    role=None,
):
    required(
        conn.execute(
            "SELECT protein_id FROM ref.protein WHERE accession=upper(%s) AND is_active",
            (accession,),
        ).fetchone(),
        "Protein",
    )
    statement = f"""
        SELECT annotation_id, go_id, go_name, aspect, relation, is_not, evidence_code, evidence_category,
               reference, with_from, assigned_by, annotation_date, source_version, batch_id
        FROM ({query("q2")}) details ORDER BY go_id, annotation_id
    """
    params = {
        "accession": accession,
        "aspect": aspect,
        "evidence_category": evidence_category,
        "evidence_code": evidence_code,
        "include_not": include_not,
    }
    return paged(conn, statement, params, page, page_size)


def search_go_terms(
    conn, *, q, aspect=None, page=1, page_size=50, user_id=None, role=None
):
    return paged(
        conn,
        """
        SELECT t.go_id, t.name, t.aspect,
               (SELECT count(DISTINCT a.protein_id) FROM ref.annotation a JOIN ref.protein p USING (protein_id)
                WHERE a.go_id=t.go_id AND a.is_active AND NOT a.is_not AND p.is_active) AS n_proteins
        FROM ref.go_term t WHERE NOT t.is_obsolete AND (%(aspect)s::text IS NULL OR t.aspect=%(aspect)s)
          AND (starts_with(t.go_id, upper(btrim(%(q)s))) OR starts_with(lower(t.name), lower(btrim(%(q)s))))
        ORDER BY (t.go_id = upper(btrim(%(q)s))) DESC, t.name COLLATE "C", t.go_id
    """,
        {"q": q, "aspect": aspect},
        page,
        page_size,
    )


def find_proteins_by_go(
    conn,
    *,
    go_all,
    evidence_category=None,
    page=1,
    page_size=50,
    user_id=None,
    role=None,
):
    if len(go_all) < 2 or len(set(go_all)) != len(go_all):
        raise Invalid("At least two distinct GO identifiers are required.")
    statement = query("q3")
    params = {
        "go_a": go_all[0],
        "go_b": go_all[1],
        "evidence_category": evidence_category,
    }
    if len(go_all) > 2:
        # Use the canonical two-term query to narrow the candidates, then require
        # independent evidence for every remaining term from the same category.
        statement = f"""
            WITH pairs AS ({statement}), extra AS (
                SELECT p.accession, a.go_id, array_agg(DISTINCT e.code ORDER BY e.code) AS codes
                FROM pairs JOIN ref.protein p USING (accession) JOIN ref.annotation a USING (protein_id)
                JOIN ref.evidence_code e ON e.code = a.evidence_code
                WHERE a.is_active AND NOT a.is_not AND a.go_id=ANY(%(extra)s::text[])
                  AND (%(evidence_category)s::text IS NULL OR e.category=%(evidence_category)s)
                GROUP BY p.accession, a.go_id
            ), matches AS (
                SELECT accession, jsonb_object_agg(go_id, codes) AS evidence FROM extra GROUP BY accession
                HAVING count(*) = cardinality(%(extra)s::text[])
            )
            SELECT pairs.accession, pairs.protein_name, pairs.genes,
                   pairs.evidence_per_term || matches.evidence AS evidence_per_term
            FROM pairs JOIN matches USING (accession) ORDER BY pairs.accession COLLATE "C"
        """
        params["extra"] = go_all[2:]
    return paged(conn, statement, params, page, page_size)
