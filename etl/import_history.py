"""Undo only the ref projections managed by the four course import sources."""

from psycopg import sql

# A release reconfirms the current catalogue rows and replaces its association sets.
# GAF fields are immutable; resolved foreign keys and the last-seen batch can change.
BEFORE = {
    "go_ontology": {
        "go_term": "SELECT * FROM ref.go_term",
        "go_term_alt_id": "SELECT * FROM ref.go_term_alt_id",
        "go_term_relation": "SELECT * FROM ref.go_term_relation",
    },
    "uniprot": {
        "protein": "SELECT * FROM ref.protein",
        "gene": "SELECT * FROM ref.gene WHERE id_namespace='HGNC'",
        "gene_alias": "SELECT * FROM ref.gene_alias",
        "gene_protein": "SELECT * FROM ref.gene_protein",
    },
    "go_gaf": {
        "annotation": """SELECT annotation_id,last_seen_batch_id,protein_id,go_id FROM ref.annotation a
        JOIN etl.import_batch b ON b.batch_id=a.first_batch_id WHERE b.source='go_gaf' AND a.is_active"""
    },
    "gene_list": {},
}


def save(conn, batch, source, supersedes):
    conn.execute(
        "INSERT INTO etl.batch_undo(batch_id,before_state,supersedes_batch_id) VALUES (%s,'{}',%s)",
        (batch, supersedes),
    )
    for name, query in BEFORE[source].items():
        conn.execute(
            sql.SQL("""UPDATE etl.batch_undo SET before_state=before_state ||
            jsonb_build_object(%s::text,COALESCE((SELECT jsonb_agg(to_jsonb(t)) FROM ({}) t),'[]'::jsonb))
            WHERE batch_id=%s""").format(sql.SQL(query)),
            (name, batch),
        )


def restore_projection(conn, batch, table, columns, key):
    """Restore explicitly listed columns; identity values survive edits and re-imports."""
    cols = columns.split()
    keys = key.split()
    identifiers = sql.SQL(",").join(map(sql.Identifier, cols))
    changes = sql.SQL(",").join(
        sql.SQL("{0}=excluded.{0}").format(sql.Identifier(c))
        for c in cols
        if c not in keys
    )
    action = (
        sql.SQL("DO UPDATE SET {}").format(changes)
        if set(cols) - set(keys)
        else sql.SQL("DO NOTHING")
    )
    name = sql.Identifier("ref", table)
    conn.execute(
        sql.SQL("""INSERT INTO {table} ({cols}) SELECT {cols} FROM jsonb_populate_recordset(
        NULL::{table},(SELECT before_state -> %s FROM etl.batch_undo WHERE batch_id=%s))
        ON CONFLICT ({key}) {action}""").format(
            table=name,
            cols=identifiers,
            key=sql.SQL(",").join(map(sql.Identifier, keys)),
            action=action,
        ),
        (table, batch),
    )


def undo(conn, batch, source):
    if source == "go_gaf":
        conn.execute(
            """UPDATE ref.annotation SET is_active=false,retired_batch_id=%s
            WHERE first_batch_id=%s AND is_active""",
            (batch, batch),
        )
        conn.execute(
            """UPDATE ref.annotation a SET is_active=true,retired_batch_id=NULL,last_seen_batch_id=r.last_seen_batch_id,
            protein_id=r.protein_id,go_id=r.go_id
            FROM jsonb_to_recordset((SELECT before_state->'annotation' FROM etl.batch_undo WHERE batch_id=%s))
            AS r(annotation_id bigint,last_seen_batch_id bigint,protein_id bigint,go_id text) WHERE a.annotation_id=r.annotation_id""",
            (batch,),
        )
    elif source == "uniprot":
        conn.execute("DELETE FROM ref.gene_alias WHERE batch_id=%s", (batch,))
        conn.execute("DELETE FROM ref.gene_protein WHERE batch_id=%s", (batch,))
        conn.execute(
            "UPDATE ref.protein SET is_active=false WHERE first_batch_id=%s", (batch,)
        )
        conn.execute(
            "UPDATE ref.gene SET is_active=false WHERE first_batch_id=%s", (batch,)
        )
        restore_projection(
            conn,
            batch,
            "protein",
            "protein_id accession entry_name reviewed protein_name seq_length species_id entry_version is_active first_batch_id last_batch_id",
            "protein_id",
        )
        restore_projection(
            conn,
            batch,
            "gene",
            "gene_id species_id id_namespace stable_id symbol full_name is_active first_batch_id last_batch_id",
            "gene_id",
        )
        restore_projection(
            conn,
            batch,
            "gene_alias",
            "alias_id gene_id alias alias_type source batch_id",
            "alias_id",
        )
        restore_projection(
            conn,
            batch,
            "gene_protein",
            "gene_id protein_id mapping_source batch_id",
            "gene_id protein_id mapping_source",
        )
    elif source == "go_ontology":
        conn.execute("DELETE FROM ref.go_term_relation")
        conn.execute("DELETE FROM ref.go_term_alt_id")
        restore_projection(
            conn,
            batch,
            "go_term",
            "go_id name aspect definition is_obsolete replaced_by ontology_version batch_id",
            "go_id",
        )
        conn.execute(
            """DELETE FROM ref.go_term t WHERE batch_id=%s AND NOT EXISTS(
            SELECT FROM ref.annotation a WHERE a.go_id=t.go_id)""",
            (batch,),
        )
        restore_projection(conn, batch, "go_term_alt_id", "alt_id go_id", "alt_id")
        restore_projection(
            conn,
            batch,
            "go_term_relation",
            "child_go_id parent_go_id rel_type",
            "child_go_id parent_go_id rel_type",
        )
