"""Atomically replace business data with the reproducible SQL fixture."""

import os
from pathlib import Path

import psycopg
from psycopg import sql

MINI = Path(__file__).resolve().parent / "mini"


def load_mini(database_url: str) -> None:
    with psycopg.connect(database_url) as conn:
        # Batch issues and rollback journals own rows tied to the discarded batches.
        # Limit discovery to direct FK children in etl; keep TRUNCATE without CASCADE.
        batch_children = conn.execute("""
            SELECT DISTINCT t.relname FROM pg_constraint fk JOIN pg_class t ON t.oid=fk.conrelid
            WHERE fk.contype='f' AND fk.confrelid='etl.import_batch'::regclass
              AND t.relnamespace='etl'::regnamespace AND t.oid<>fk.confrelid
            ORDER BY t.relname
        """).fetchall()
        batch_tables = [sql.Identifier("etl", "import_batch")] + [
            sql.Identifier("etl", name) for (name,) in batch_children
        ]
        conn.execute(
            sql.SQL("""
            TRUNCATE app.local_note, app.gene_set_member, app.gene_set, app.app_user,
                     ref.annotation, ref.gene_protein, ref.gene_alias, ref.gene, ref.protein,
                     ref.go_term_relation, ref.go_term_alt_id, ref.go_term,
                     etl.stg_gene_list, etl.stg_uniprot, etl.stg_go_term, etl.stg_gaf,
                     {} RESTART IDENTITY
        """).format(sql.SQL(", ").join(batch_tables))
        )
        for path in sorted(MINI.glob("*.sql")):
            conn.execute(path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    load_mini(os.environ["DATABASE_URL"])
    print("Mini fixture loaded.")
