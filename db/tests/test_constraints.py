"""Reject a concrete counterexample for each key, check and mandatory column."""

import psycopg
import pytest
from psycopg import sql

# All fragments below are fixed test SQL; bind externally supplied values in application queries.
CHECKS = [
    ("species_taxon_id_check", "ref.species", "taxon_id = 0"),
    ("gene_id_namespace_check", "ref.gene", "id_namespace = 'other'"),
    ("gene_stable_id_format", "ref.gene", "stable_id = 'HGNC:X'"),
    ("gene_stable_id_format", "ref.gene", "id_namespace = 'NCBIGene', stable_id = 'x'"),
    (
        "gene_stable_id_format",
        "ref.gene",
        "id_namespace = 'Ensembl', stable_id = 'ENST000001'",
    ),
    ("gene_alias_alias_type_check", "ref.gene_alias", "alias_type = 'other'"),
    ("protein_accession_check", "ref.protein", "accession = 'P38398-2'"),
    ("protein_entry_version_check", "ref.protein", "entry_version = 0"),
    ("protein_seq_length_check", "ref.protein", "seq_length = 0"),
    (
        "gene_protein_mapping_source_check",
        "ref.gene_protein",
        "mapping_source = 'guess'",
    ),
    ("go_term_go_id_check", "ref.go_term", "go_id = 'GO:123'"),
    ("go_term_aspect_check", "ref.go_term", "aspect = 'X'"),
    ("go_term_replaced_by_check", "ref.go_term", "replaced_by = 'X'"),
    ("go_term_alt_id_alt_id_check", "ref.go_term_alt_id", "alt_id = 'X'"),
    ("go_term_alt_id_check", "ref.go_term_alt_id", "alt_id = go_id"),
    ("go_term_relation_rel_type_check", "ref.go_term_relation", "rel_type = 'unknown'"),
    ("go_term_relation_check", "ref.go_term_relation", "parent_go_id = child_go_id"),
    ("evidence_code_code_check", "ref.evidence_code", "code = 'BAD'"),
    ("evidence_code_category_check", "ref.evidence_code", "category = 'unclassified'"),
    ("evidence_code_eco_id_check", "ref.evidence_code", "eco_id = 'ECO:2'"),
    ("annotation_relation_check", "ref.annotation", "relation = 'NOT|enables'"),
    ("annotation_evidence_code_check", "ref.annotation", "evidence_code = 'BAD'"),
    ("annotation_reference_check", "ref.annotation", "reference = 'citation'"),
    ("annotation_reference_check", "ref.annotation", "reference = 'PMID:123|broken'"),
    ("annotation_row_hash_check", "ref.annotation", "row_hash = 'bad hash'"),
    (
        "annotation_retirement",
        "ref.annotation",
        "is_active = false, retired_batch_id = NULL",
    ),
    (
        "annotation_retirement",
        "ref.annotation",
        "is_active = true, retired_batch_id = 5",
    ),
    ("import_batch_source_check", "etl.import_batch", "source = 'manual'"),
    ("import_batch_sha256_check", "etl.import_batch", "sha256 = repeat('g', 64)"),
    ("import_batch_status_check", "etl.import_batch", "status = 'pending'"),
    (
        "batch_finish_order",
        "etl.import_batch",
        "finished_at = started_at - interval '1 second'",
    ),
    (
        "batch_closed_counts",
        "etl.import_batch",
        "status = 'succeeded', n_read = n_read + 1",
    ),
    ("import_issue_line_no_check", "etl.import_issue", "line_no = 0"),
    ("import_issue_issue_type_check", "etl.import_issue", "issue_type = 'other'"),
    ("batch_file_sha256_check", "etl.batch_file", "sha256 = repeat('A', 64)"),
    ("batch_file_row_count_check", "etl.batch_file", "row_count = -1"),
    ("batch_undo_check", "etl.batch_undo", "supersedes_batch_id = batch_id"),
    ("app_user_role_check", "app.app_user", "role = 'root'"),
    ("app_user_password_hash_check", "app.app_user", "password_hash = 'password'"),
    ("gene_set_name_check", "app.gene_set", "name = ''"),
    ("gene_set_name_check", "app.gene_set", "name = repeat('x', 101)"),
    (
        "local_note_one_target",
        "app.local_note",
        "gene_id = NULL, protein_id = NULL, annotation_id = NULL",
    ),
    ("local_note_one_target", "app.local_note", "gene_id = 1, protein_id = 1"),
    ("local_note_version_check", "app.local_note", "version = 0"),
]
for counter in (
    "n_read",
    "n_inserted",
    "n_unchanged",
    "n_duplicate",
    "n_rejected",
    "n_unmapped",
    "n_retired",
):
    CHECKS.append(
        (
            f"import_batch_{counter}_check",
            "etl.import_batch",
            f"status = 'running', {counter} = -1",
        )
    )

PRIMARY_KEYS = {
    "public.schema_migrations": ("filename",),
    "ref.species": ("species_id",),
    "ref.gene": ("gene_id",),
    "ref.gene_alias": ("alias_id",),
    "ref.protein": ("protein_id",),
    "ref.gene_protein": ("gene_id", "protein_id", "mapping_source"),
    "ref.go_term": ("go_id",),
    "ref.go_term_alt_id": ("alt_id",),
    "ref.go_term_relation": ("child_go_id", "parent_go_id", "rel_type"),
    "ref.evidence_code": ("code",),
    "ref.annotation": ("annotation_id",),
    "etl.import_batch": ("batch_id",),
    "etl.import_issue": ("issue_id",),
    "etl.batch_file": ("batch_id", "file_name"),
    "etl.batch_undo": ("batch_id",),
    "app.app_user": ("user_id",),
    "app.gene_set": ("set_id",),
    "app.gene_set_member": ("set_id", "gene_id"),
    "app.local_note": ("note_id",),
}
UNIQUE_KEYS = [
    (f"{table.split('.')[1]}_pkey", table, columns, "true")
    for table, columns in PRIMARY_KEYS.items()
] + [
    ("species_taxon_id_key", "ref.species", ("taxon_id",), "true"),
    (
        "gene_id_namespace_stable_id_key",
        "ref.gene",
        ("id_namespace", "stable_id"),
        "true",
    ),
    (
        "gene_alias_gene_id_alias_norm_alias_type_key",
        "ref.gene_alias",
        ("gene_id", "alias", "alias_type"),
        "true",
    ),
    ("protein_accession_key", "ref.protein", ("accession",), "true"),
    ("app_user_username_key", "app.app_user", ("username",), "true"),
    ("gene_set_owner_id_name_key", "app.gene_set", ("owner_id", "name"), "true"),
    ("annotation_active_row_hash_uidx", "ref.annotation", ("row_hash",), "is_active"),
    (
        "import_batch_succeeded_uidx",
        "etl.import_batch",
        ("source", "source_version"),
        "status = 'succeeded'",
    ),
]
FOREIGN_KEYS = {
    "ref.gene": ("species_id", "first_batch_id", "last_batch_id"),
    "ref.gene_alias": ("gene_id", "batch_id"),
    "ref.protein": ("species_id", "first_batch_id", "last_batch_id"),
    "ref.gene_protein": ("gene_id", "protein_id", "batch_id"),
    "ref.go_term": ("batch_id",),
    "ref.go_term_alt_id": ("go_id",),
    "ref.go_term_relation": ("child_go_id", "parent_go_id"),
    "ref.annotation": (
        "protein_id",
        "go_id",
        "evidence_code",
        "first_batch_id",
        "last_seen_batch_id",
        "retired_batch_id",
    ),
    "etl.import_issue": ("batch_id",),
    "etl.batch_file": ("batch_id",),
    "etl.batch_undo": ("batch_id", "supersedes_batch_id"),
    "app.gene_set": ("owner_id",),
    "app.gene_set_member": ("set_id", "gene_id"),
    "app.local_note": (
        "gene_id",
        "protein_id",
        "annotation_id",
        "author_id",
        "updated_by",
    ),
}


@pytest.fixture
def conn(db, table):
    # Mini batches predate the ETL journal. Give each new table two legal rows
    # so key collisions, missing references and mandatory columns can be tested.
    if table == "etl.batch_file":
        db.execute("""
            INSERT INTO etl.batch_file (batch_id, file_name, sha256, row_count)
            VALUES (4, 'old.gaf', repeat('a', 64), 0), (5, 'new.gaf', repeat('b', 64), 1)
        """)
    elif table == "etl.batch_undo":
        db.execute("""
            INSERT INTO etl.batch_undo (batch_id, before_state, supersedes_batch_id)
            VALUES (4, '{}', 1), (5, '{}', 2)
        """)
    return db


@pytest.mark.parametrize(
    "name,table,assignment", CHECKS, ids=[item[0] for item in CHECKS]
)
def test_check(conn, name, table, assignment):
    with pytest.raises(psycopg.errors.CheckViolation) as caught, conn.transaction():
        conn.execute(
            f"UPDATE {table} SET {assignment} WHERE ctid = (SELECT ctid FROM {table} LIMIT 1)"
        )
    assert caught.value.diag.constraint_name == name


@pytest.mark.parametrize(
    "name,table,columns,predicate", UNIQUE_KEYS, ids=[item[0] for item in UNIQUE_KEYS]
)
def test_primary_and_unique_keys(conn, name, table, columns, predicate):
    if table == "ref.species":
        conn.execute(
            "INSERT INTO ref.species (taxon_id, scientific_name) VALUES (10090, 'Mus musculus')"
        )
    fields = ", ".join(columns)
    source = f"FROM {table} WHERE {predicate} ORDER BY ctid"
    with pytest.raises(psycopg.errors.UniqueViolation) as caught, conn.transaction():
        conn.execute(f"""
            UPDATE {table} SET ({fields}) = (SELECT {fields} {source} LIMIT 1)
            WHERE ctid = (SELECT ctid {source} OFFSET 1 LIMIT 1)
        """)
    assert caught.value.diag.constraint_name == name


@pytest.mark.parametrize(
    "table,column", [(t, c) for t, cols in FOREIGN_KEYS.items() for c in cols]
)
def test_foreign_key(conn, table, column):
    missing = 9_999_999
    if column.endswith("go_id"):
        missing = "GO:9999999"
    elif column == "evidence_code":
        # Use a legal but absent code so the FK is the constraint that rejects it.
        conn.execute("DELETE FROM ref.evidence_code WHERE code = 'HEP'")
        missing = "HEP"
    with pytest.raises(psycopg.errors.ForeignKeyViolation) as caught, conn.transaction():
        conn.execute(
            f"""
            UPDATE {table} SET {column} = %s
            WHERE ctid = (SELECT ctid FROM {table} WHERE {column} IS NOT NULL LIMIT 1)
        """,
            (missing,),
        )
    assert caught.value.diag.constraint_name == f"{table.split('.')[1]}_{column}_fkey"


@pytest.mark.parametrize("table", PRIMARY_KEYS)
def test_mandatory_columns(conn, table):
    columns = conn.execute(
        """
        SELECT attname FROM pg_attribute WHERE attrelid = %s::regclass AND attnum > 0
          AND NOT attisdropped AND attnotnull ORDER BY attnum
    """,
        (table,),
    ).fetchall()
    for (column,) in columns:
        ident = sql.Identifier(*table.split("."))
        with pytest.raises(psycopg.errors.NotNullViolation) as caught, conn.transaction():
            conn.execute(
                sql.SQL(
                    "UPDATE {} SET {} = NULL WHERE ctid = (SELECT ctid FROM {} LIMIT 1)"
                ).format(ident, sql.Identifier(column), ident)
            )
        assert caught.value.diag.column_name == column


def test_counterexamples_cover_catalog(db):
    actual = {
        row[0]
        for row in db.execute("""
        SELECT c.conname FROM pg_constraint c
        WHERE (c.connamespace::regnamespace::text IN ('ref', 'etl', 'app')
               OR c.conrelid = 'public.schema_migrations'::regclass) AND c.contype IN ('c','u','p','f')
        UNION
        SELECT indexrelid::regclass::text FROM pg_index
        WHERE indisunique AND indpred IS NOT NULL AND indrelid::regclass::text ~ '^(ref|etl|app)[.]'
    """)
    }
    expected = {c[0] for c in CHECKS} | {k[0] for k in UNIQUE_KEYS}
    expected.update(
        f"{table.split('.')[1]}_{col}_fkey"
        for table, cols in FOREIGN_KEYS.items()
        for col in cols
    )
    assert {name.split(".")[-1] for name in actual} == expected
