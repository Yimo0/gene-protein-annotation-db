import os
import shutil
from pathlib import Path

import psycopg
import pytest
from psycopg.conninfo import make_conninfo

from etl.cli import main
from etl.import_files import ANNOTATIONS, GENES
from etl.load import load, rollback
from etl.manifest import read_json, sha256, write_json
from etl.subset import open_output

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="module")
def test_url():
    base = os.environ["DATABASE_URL"]
    url = make_conninfo(base, dbname="gpdb_a2_test")
    with psycopg.connect(
        make_conninfo(base, dbname="postgres"), autocommit=True
    ) as admin:
        admin.execute(
            "SELECT pg_advisory_lock(hashtextextended('gpdb_a2_test.lifecycle',0))"
        )
        admin.execute("CREATE DATABASE gpdb_a2_test TEMPLATE template0 ENCODING 'UTF8'")
        try:
            yield url
        finally:
            admin.execute("DROP DATABASE gpdb_a2_test")


@pytest.fixture
def database(test_url, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", test_url)
    with psycopg.connect(test_url) as conn:
        for schema in ("etl", "ref", "app"):
            conn.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE")
        conn.execute("DROP TABLE IF EXISTS public.schema_migrations")
    return test_url


def business_state(conn):
    tables = {
        "gene": "SELECT * FROM ref.gene WHERE is_active ORDER BY gene_id",
        "protein": "SELECT * FROM ref.protein WHERE is_active ORDER BY protein_id",
        "aliases": "SELECT * FROM ref.gene_alias ORDER BY alias_id",
        "links": "SELECT * FROM ref.gene_protein ORDER BY gene_id,protein_id,mapping_source",
        "terms": "SELECT * FROM ref.go_term ORDER BY go_id",
        "alts": "SELECT * FROM ref.go_term_alt_id ORDER BY alt_id",
        "edges": "SELECT * FROM ref.go_term_relation ORDER BY child_go_id,parent_go_id,rel_type",
        "ann": "SELECT * FROM ref.annotation WHERE is_active ORDER BY annotation_id",
    }
    return {name: conn.execute(q).fetchall() for name, q in tables.items()}


def test_load_force_versions_exact_rollback(database):
    v1, v2 = (FIXTURES / n for n in ("v1", "v2"))
    with pytest.raises(ValueError, match="Pending migrations"):
        load(database, v1)
    first = load(database, v1, run_migrations=True)
    with psycopg.connect(database, autocommit=True) as conn:
        baseline = business_state(conn)
        again = load(database, v1)
        assert all(again[s] == (first[s][0], "skipped") for s in first)
        forced = load(database, v1, force=True)
        for b, _ in forced.values():
            read, inserted, unchanged = conn.execute(
                "SELECT n_read,n_inserted,n_unchanged FROM etl.import_batch WHERE batch_id=%s",
                (b,),
            ).fetchone()
            assert read > 0 and inserted == 0 and read == unchanged
        for b, _ in reversed(forced.values()):
            rollback(database, b)
        assert business_state(conn) == baseline
        assert all(
            conn.execute(
                "SELECT status FROM etl.import_batch WHERE batch_id=%s", (b,)
            ).fetchone()[0]
            == "succeeded"
            for b, _ in first.values()
        )
        second = load(database, v2)
        assert conn.execute(
            "SELECT n_inserted,n_unchanged,n_retired FROM etl.import_batch WHERE batch_id=%s",
            (second["go_gaf"][0],),
        ).fetchone() == (1, 1, 1)
        assert conn.execute(
            "SELECT name FROM ref.go_term WHERE go_id='GO:0006281'"
        ).fetchone() == ("test repair v2",)
        assert conn.execute("SELECT rel_type FROM ref.go_term_relation").fetchone() == (
            "part_of",
        )
        assert conn.execute(
            "SELECT protein_name,seq_length FROM ref.protein WHERE accession='P12345'"
        ).fetchone() == ("Protein v2", 92)
        assert conn.execute(
            "SELECT alias FROM ref.gene_alias WHERE alias LIKE 'ALIAS%'"
        ).fetchall() == [("ALIAS2",)]
        with pytest.raises(ValueError, match="newer dependent"):
            rollback(database, second["uniprot"][0])
        for b, _ in reversed(second.values()):
            rollback(database, b)
        assert business_state(conn) == baseline
        assert (
            conn.execute(
                "SELECT count(*) FROM ref.annotation WHERE NOT is_active"
            ).fetchone()[0]
            == 1
        )
        with pytest.raises(ValueError):
            rollback(database, second["go_gaf"][0])
        assert (
            conn.execute("""SELECT count(*) FROM etl.import_batch WHERE status IN ('succeeded','retired')
            AND n_read<>n_inserted+n_unchanged+n_duplicate+n_rejected+n_unmapped""").fetchone()
            == (0,)
        )


def replace_content(snapshot, name, lines):
    manifest = read_json(snapshot / "MANIFEST.json")
    with open_output(snapshot / name) as out:
        out.write("\n".join(lines) + "\n")
    manifest["files"][name].update(
        row_count=len(lines) - 1, file_sha256=sha256(snapshot / name)
    )
    write_json(snapshot / "MANIFEST.json", manifest)


def test_integrity_and_mid_transaction_failure(database, tmp_path):
    v1 = FIXTURES / "v1"
    first = load(database, v1, run_migrations=True)
    damaged = tmp_path / "bad"
    shutil.copytree(v1, damaged)
    (damaged / ANNOTATIONS).write_bytes(b"damaged")
    with psycopg.connect(database, autocommit=True) as conn:
        old = business_state(conn)
        tables = [
            s
            for (s,) in conn.execute(
                "SELECT tablename FROM pg_tables WHERE schemaname='ref' ORDER BY tablename"
            )
        ]

        def ref_counts():
            return [
                conn.execute(
                    psycopg.sql.SQL("SELECT count(*) FROM {}").format(
                        psycopg.sql.Identifier("ref", name)
                    )
                ).fetchone()[0]
                for name in tables
            ]

        before_counts = ref_counts()
        assert main(["load", "--snapshot", str(damaged)]) == 1
        assert business_state(conn) == old
        assert ref_counts() == before_counts
        assert (
            "SHA-256"
            in conn.execute(
                "SELECT error_message FROM etl.import_batch WHERE status='failed'"
            ).fetchone()[0]
        )
        # Fail in PostgreSQL after COPY and history capture, inside the target batch.
        conn.execute("""CREATE FUNCTION etl.test_fail() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN RAISE EXCEPTION 'fixture failure'; END $$""")
        conn.execute(
            "CREATE TRIGGER test_fail BEFORE INSERT ON ref.go_term_relation FOR EACH ROW EXECUTE FUNCTION etl.test_fail()"
        )
        assert main(["load", "--snapshot", str(v1), "--force"]) == 1
        assert old == business_state(conn)
        assert ref_counts() == before_counts
        assert conn.execute("""SELECT count(*) FROM etl.batch_undo u JOIN etl.import_batch b USING(batch_id)
            WHERE b.status='failed'""").fetchone() == (0,)
        assert conn.execute(
            "SELECT count(*) FROM etl.import_batch WHERE status='succeeded'"
        ).fetchone() == (len(first),)


def test_issue_classification_and_report(database, tmp_path, capsys):
    from gzip import open as gzopen

    target = tmp_path / "issues"
    shutil.copytree(FIXTURES / "v1", target)
    with gzopen(target / ANNOTATIONS, "rt", encoding="utf-8") as f:
        lines = f.read().splitlines()
    original = lines[1]
    lines.extend(
        [
            original,
            original.replace("UniProtKB\tP12345", "UniProtKB\tQ99999").replace(
                "UniProtKB:P12345-2", ""
            ),
            original.replace("\tIDA\t", "\tBAD\t"),
        ]
    )
    replace_content(target, ANNOTATIONS, lines)
    mapping = (target / GENES).read_text().splitlines()
    replace_content(target, GENES, [*mapping, "HGNC:777\tMISSING\tP99999"])
    result = load(database, target, run_migrations=True)
    batch = result["go_gaf"][0]
    with psycopg.connect(database) as conn:
        assert conn.execute(
            """SELECT n_read,n_inserted,n_duplicate,n_rejected,n_unmapped FROM etl.import_batch
            WHERE batch_id=%s""",
            (batch,),
        ).fetchone() == (5, 2, 1, 1, 1)
        assert conn.execute(
            "SELECT n_unmapped FROM etl.import_batch WHERE batch_id=%s",
            (result["gene_list"][0],),
        ).fetchone() == (1,)
    capsys.readouterr()
    assert (
        main(
            ["report", "--batch", str(batch), "--issues", "unmapped", "--format", "tsv"]
        )
        == 0
    )
    out = capsys.readouterr().out.splitlines()
    assert (
        len(out) == 2
        and out[0] == "line_no\tsource_id\tissue_type\treason"
        and "Q99999\tunmapped" in out[1]
    )
    assert main(["report", "--batch", "999999"]) == 1


def test_historical_go_fk_and_idempotence_checksum_conflict(database, tmp_path):
    import gzip

    from etl.import_files import TERMS

    v1 = FIXTURES / "v1"
    load(database, v1, run_migrations=True)
    changed = tmp_path / "changed"
    shutil.copytree(v1, changed)
    with gzip.open(changed / TERMS, "rt", encoding="utf-8") as f:
        term_lines = f.read().splitlines()
    term_lines.append("GO:9999988\tfixture new term\tP\t\tfalse\t\t")
    replace_content(changed, TERMS, term_lines)
    with pytest.raises(ValueError, match="different checksums"):
        load(database, changed, force=True)
    manifest = read_json(changed / "MANIFEST.json")
    for rec in manifest["files"].values():
        rec["source_version"] = "v2"
    write_json(changed / "MANIFEST.json", manifest)
    with gzip.open(changed / ANNOTATIONS, "rt", encoding="utf-8") as f:
        gaf_lines = f.read().splitlines()
    gaf_lines.append(gaf_lines[1].replace("GO:9999999", "GO:9999988"))
    replace_content(changed, ANNOTATIONS, gaf_lines)
    second = load(database, changed)
    for b, _ in reversed(second.values()):
        rollback(database, b)
    with psycopg.connect(database) as conn:
        assert conn.execute(
            "SELECT count(*) FROM ref.annotation WHERE NOT is_active AND go_id='GO:9999988'"
        ).fetchone() == (1,)
        assert conn.execute(
            "SELECT name FROM ref.go_term WHERE go_id='GO:9999988'"
        ).fetchone() == ("fixture new term",)
        assert conn.execute(
            "SELECT count(*) FROM etl.import_batch WHERE status='failed' AND error_message LIKE '%different checksums%'"
        ).fetchone() == (1,)
