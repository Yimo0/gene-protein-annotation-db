import hashlib
import re
from pathlib import Path

import psycopg
import pytest
from werkzeug.security import check_password_hash

from db.fixtures import load_mini as fixture_loader
from db.migrate import MIGRATIONS, migrate


def test_migration_idempotency(mini_url):
    with psycopg.connect(mini_url, autocommit=True) as conn:
        ledger = "SELECT filename, applied_at FROM public.schema_migrations ORDER BY filename"
        before = conn.execute(ledger).fetchall()
        assert [row[0] for row in before] == [
            p.name for p in sorted(MIGRATIONS.glob("*.sql"))
        ]
        assert migrate(mini_url) == []
        assert conn.execute(ledger).fetchall() == before


def test_file_commit_and_failure_retry(mini_url, tmp_path):
    (tmp_path / "998_probe.sql").write_text(
        "CREATE TABLE public.migration_probe (id int);", encoding="utf-8"
    )
    retry = tmp_path / "999_probe.sql"
    retry.write_text(
        "INSERT INTO public.migration_probe VALUES (1); SELECT 1 / 0;", encoding="utf-8"
    )
    with psycopg.connect(mini_url, autocommit=True) as conn:
        try:
            with pytest.raises(psycopg.errors.DivisionByZero):
                migrate(mini_url, tmp_path)
            assert conn.execute("TABLE public.migration_probe").fetchall() == []
            assert conn.execute("""
                SELECT filename FROM public.schema_migrations WHERE filename LIKE '%probe.sql'
            """).fetchall() == [("998_probe.sql",)]
            retry.write_text(
                "INSERT INTO public.migration_probe VALUES (1);", encoding="utf-8"
            )
            assert migrate(mini_url, tmp_path) == ["999_probe.sql"]
            assert conn.execute("TABLE public.migration_probe").fetchall() == [(1,)]
        finally:
            conn.execute("DROP TABLE IF EXISTS public.migration_probe")
            conn.execute(
                "DELETE FROM public.schema_migrations WHERE filename IN ('998_probe.sql', '999_probe.sql')"
            )


def business_data(conn):
    tables = conn.execute("""
        SELECT schemaname, tablename FROM pg_tables WHERE schemaname IN ('ref','etl','app')
        ORDER BY schemaname, tablename
    """).fetchall()
    return {
        (schema, table): conn.execute(
            psycopg.sql.SQL("SELECT to_jsonb(t) FROM {} t ORDER BY to_jsonb(t)").format(
                psycopg.sql.Identifier(schema, table)
            )
        ).fetchall()
        for schema, table in tables
    }


def test_fixture_repeat_and_atomic_failure(mini_url, monkeypatch, tmp_path):
    with psycopg.connect(mini_url, autocommit=True) as conn:
        before = business_data(conn)
        conn.execute("""
            INSERT INTO app.app_user (username, password_hash)
            SELECT 'temporary', password_hash FROM app.app_user WHERE username = 'alice'
        """)
        fixture_loader.load_mini(mini_url)
        assert business_data(conn) == before
        (tmp_path / "01_fail.sql").write_text("SELECT 1 / 0", encoding="utf-8")
        monkeypatch.setattr(fixture_loader, "MINI", tmp_path)
        with pytest.raises(psycopg.errors.DivisionByZero):
            fixture_loader.load_mini(mini_url)
        assert business_data(conn) == before


def test_mini_clears_import_batch_journals(mini_url):
    with psycopg.connect(mini_url, autocommit=True) as conn:
        conn.execute(
            "CREATE TABLE etl.fixture_batch_journal (batch_id bigint REFERENCES etl.import_batch)"
        )
        try:
            conn.execute("INSERT INTO etl.fixture_batch_journal VALUES (5)")
            fixture_loader.load_mini(mini_url)
            assert conn.execute(
                "SELECT count(*) FROM etl.fixture_batch_journal"
            ).fetchone() == (0,)
            assert conn.execute("SELECT count(*) FROM ref.annotation").fetchone() == (
                19,
            )
        finally:
            conn.execute("DROP TABLE etl.fixture_batch_journal")


def test_reference_seeds_and_demo_users(db):
    categories = {
        "experimental": "EXP IDA IEP IGI IMP IPI",
        "high_throughput": "HDA HEP HGI HMP HTP",
        "phylogenetic": "IBA IBD IKR IRD",
        "computational": "IGC ISA ISM ISO ISS RCA",
        "author": "NAS TAS",
        "curator": "IC ND",
        "electronic": "IEA",
    }
    assert (
        dict(
            db.execute("""
        SELECT category, string_agg(code, ' ' ORDER BY code COLLATE "C")
        FROM ref.evidence_code GROUP BY category
    """).fetchall()
        )
        == categories
    )
    assert db.execute(
        "SELECT scientific_name FROM ref.species WHERE taxon_id = 9606"
    ).fetchone() == ("Homo sapiens",)
    users = db.execute(
        "SELECT username, role, password_hash FROM app.app_user ORDER BY user_id"
    ).fetchall()
    assert [row[:2] for row in users] == [
        ("alice", "researcher"),
        ("bob", "researcher"),
        ("admin", "maintainer"),
    ]
    assert all(check_password_hash(row[2], "password") for row in users)
    assert len({row[2] for row in users}) == 3


def test_views_and_counts(db):
    assert db.execute("""
        SELECT (SELECT count(*) FROM ref.gene), (SELECT count(*) FROM ref.protein),
               count(*), count(*) FILTER (WHERE is_active), count(*) FILTER (WHERE is_active AND NOT is_not)
        FROM ref.annotation
    """).fetchone() == (11, 12, 19, 18, 16)
    assert db.execute("""
        SELECT gene_symbols, n_annotations, n_go_terms, n_p, n_f, n_c, n_experimental
        FROM ref.v_protein_summary WHERE accession = 'P38398'
    """).fetchone() == ("BRCA1", 3, 2, 2, 0, 1, 2)
    assert db.execute("""
        SELECT gene_symbols, n_annotations FROM ref.v_protein_summary WHERE accession = 'Q8N726'
    """).fetchone() == ("CDKN2A", 0)
    assert db.execute(
        "SELECT count(*) FROM ref.v_gene_search WHERE term_norm = 'P38398'"
    ).fetchone() == (1,)
    assert db.execute("""
        SELECT aspect, evidence_category, n_proteins, n_annotations FROM ref.v_annotation_stats ORDER BY 1, 2
    """).fetchall() == [
        ("C", "electronic", 1, 1),
        ("C", "experimental", 2, 2),
        ("C", "high_throughput", 2, 2),
        ("F", "experimental", 2, 2),
        ("P", "author", 1, 1),
        ("P", "computational", 1, 1),
        ("P", "electronic", 1, 1),
        ("P", "experimental", 5, 5),
        ("P", "phylogenetic", 1, 1),
    ]


def test_active_hash_and_history(db):
    values = [
        "UniProtKB",
        "P38398",
        "BRCA1",
        "involved_in",
        "GO:0006281",
        "DOI:10.0000/gpdb-mini.1",
        "IMP",
        "",
        "P",
        "Breast cancer type 1 susceptibility protein",
        "",
        "protein",
        "taxon:9606",
        "20250102",
        "MiniFixture",
        "",
        "",
    ]
    digest = hashlib.sha256("\t".join(values).encode()).hexdigest()
    assert db.execute("""
        SELECT row_hash, first_batch_id, last_seen_batch_id FROM ref.annotation WHERE annotation_id = 1
    """).fetchone() == (digest, 4, 5)
    # Reappearance starts a new life with the same GAF hash and a fresh annotation ID.
    old = db.execute(
        "SELECT row_hash FROM ref.annotation WHERE annotation_id = 3"
    ).fetchone()[0]
    db.execute("""
        INSERT INTO ref.annotation (protein_id, go_id, relation, is_not, evidence_code, reference, with_from,
            assigned_by, annotation_date, extension, isoform_form_id, row_hash, source_version,
            first_batch_id, last_seen_batch_id)
        SELECT protein_id, go_id, relation, is_not, evidence_code, reference, with_from, assigned_by,
               annotation_date, extension, isoform_form_id, row_hash, 'gaf-2', 5, 5
        FROM ref.annotation WHERE annotation_id = 3
    """)
    assert db.execute(
        """
        SELECT is_active, retired_batch_id FROM ref.annotation WHERE row_hash = %s ORDER BY annotation_id
    """,
        (old,),
    ).fetchall() == [(False, 5), (True, None)]


def test_partial_batch_key_after_retirement(db):
    db.execute("UPDATE etl.import_batch SET status = 'retired' WHERE batch_id = 5")
    db.execute(
        "UPDATE etl.import_batch SET status = 'succeeded', error_message = NULL WHERE batch_id = 6"
    )
    assert db.execute("""
        SELECT status FROM etl.import_batch WHERE source = 'go_gaf' AND source_version = 'gaf-2' ORDER BY batch_id
    """).fetchall() == [("retired",), ("succeeded",)]


def test_casefolded_alias_member_cascade_and_note_version(db):
    with pytest.raises(psycopg.errors.UniqueViolation) as caught, db.transaction():
        db.execute("""
            INSERT INTO ref.gene_alias (gene_id, alias, alias_type, source, batch_id)
            VALUES (1, 'demo_repair', 'synonym', 'mini', 1)
        """)
    assert (
        caught.value.diag.constraint_name
        == "gene_alias_gene_id_alias_norm_alias_type_key"
    )
    db.execute("DELETE FROM app.gene_set WHERE set_id = 1")
    assert db.execute(
        "SELECT count(*) FROM app.gene_set_member WHERE set_id = 1"
    ).fetchone() == (0,)
    assert db.execute(
        "SELECT count(*) FROM app.gene_set_member WHERE set_id = 2"
    ).fetchone() == (3,)
    update = "UPDATE app.local_note SET version = version + 1 WHERE note_id = 1 AND version = 1"
    assert db.execute(update).rowcount == 1
    assert db.execute(update).rowcount == 0


def test_two_genes_can_share_a_protein_without_multiplying_evidence(db):
    db.execute("""
        INSERT INTO ref.gene_protein (gene_id, protein_id, mapping_source, batch_id)
        VALUES (2, 1, 'hgnc_xref', 2)
    """)
    assert db.execute("""
        SELECT gene_symbols, n_annotations FROM ref.v_protein_summary WHERE accession = 'P38398'
    """).fetchone() == ("BRCA1, BRCA2", 3)
    assert db.execute("""
        SELECT gene_id FROM ref.v_gene_search WHERE term_norm = 'P38398' ORDER BY gene_id
    """).fetchall() == [(1,), (2,)]


def test_storage_and_search_indexes(db):
    assert db.execute("""
        SELECT relname, relpersistence FROM pg_class WHERE relnamespace = 'etl'::regnamespace
        AND relname LIKE 'stg_%' ORDER BY relname
    """).fetchall() == [
        (n, "u") for n in ("stg_gaf", "stg_gene_list", "stg_go_term", "stg_uniprot")
    ]
    indexes = dict(
        db.execute("""
        SELECT indexname, indexdef FROM pg_indexes WHERE schemaname IN ('ref', 'app', 'etl')
    """).fetchall()
    )
    expected = {
        "gene_alias_norm_idx": "(alias_norm)",
        "gene_alias_norm_prefix_idx": "(alias_norm text_pattern_ops)",
        "annotation_active_protein_idx": "(protein_id) WHERE is_active",
        "annotation_positive_go_protein_idx": "(go_id, protein_id) WHERE (is_active AND (NOT is_not))",
        "gene_protein_protein_idx": "(protein_id)",
        "gene_set_member_gene_idx": "(gene_id)",
        "import_issue_batch_type_idx": "(batch_id, issue_type)",
    }
    for name, definition in expected.items():
        assert definition in indexes[name]


def test_dictionary_matches_all_tables_columns_and_types(db):
    dictionary = Path(__file__).resolve().parents[2] / "docs" / "数据字典.md"
    documented = {}
    for section in re.split(
        r"^### ", dictionary.read_text(encoding="utf-8"), flags=re.MULTILINE
    )[1:]:
        heading, _, body = section.partition("\n")
        for table in re.findall(r"`((?:app|etl|public|ref)\.[a-z_]+)`", heading):
            documented[table] = dict(
                re.findall(r"^\| `(\w+)` \| (\w+) \|", body, flags=re.MULTILINE)
            )
    actual = {}
    for table, column, pg_type in db.execute("""
        SELECT n.nspname || '.' || c.relname, a.attname, format_type(a.atttypid, a.atttypmod)
        FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        JOIN pg_attribute a ON a.attrelid = c.oid
        WHERE c.relkind = 'r' AND a.attnum > 0 AND NOT a.attisdropped
          AND (n.nspname IN ('ref','app','etl') OR c.oid = 'public.schema_migrations'::regclass)
    """):
        actual.setdefault(table, {})[column] = (
            "timestamptz" if pg_type == "timestamp with time zone" else pg_type
        )
    assert documented == actual
