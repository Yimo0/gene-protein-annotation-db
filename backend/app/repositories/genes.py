from ._shared import paged, query, required


def search_genes(
    conn, *, q, match="exact", page=1, page_size=50, user_id=None, role=None
):
    result = paged(conn, query("q1"), {"q": q, "match": match}, page, page_size)
    return {**result, "ambiguous": result["total"] > 1}


def get_gene(conn, *, stable_id, user_id=None, role=None):
    row = conn.execute(
        """
        SELECT g.gene_id, g.stable_id, g.symbol, g.id_namespace, g.full_name, s.taxon_id,
               ARRAY(SELECT jsonb_build_object('alias', a.alias, 'alias_type', a.alias_type, 'source', a.source)
                     FROM ref.gene_alias a WHERE a.gene_id = g.gene_id ORDER BY a.alias_norm, a.alias_id) AS aliases,
               ARRAY(SELECT to_jsonb(linked) FROM (
                   SELECT p.accession, p.reviewed, p.protein_name,
                          array_agg(gp.mapping_source ORDER BY gp.mapping_source) AS mapping_sources
                   FROM ref.gene_protein gp JOIN ref.protein p USING (protein_id)
                   WHERE gp.gene_id = g.gene_id AND p.is_active
                   GROUP BY p.protein_id ORDER BY p.accession COLLATE "C"
               ) linked) AS proteins,
               ARRAY(SELECT jsonb_build_object('set_id', gs.set_id, 'name', gs.name)
                     FROM app.gene_set_member m JOIN app.gene_set gs USING (set_id)
                     WHERE m.gene_id = g.gene_id AND gs.owner_id = %(viewer)s
                     ORDER BY gs.set_id) AS gene_sets
        FROM ref.gene g JOIN ref.species s USING (species_id)
        WHERE g.id_namespace = 'HGNC' AND g.stable_id = upper(%(stable_id)s) AND g.is_active
    """,
        {"viewer": user_id, "stable_id": stable_id},
    ).fetchone()
    return required(row, "Gene")
