"""Apply each pending PostgreSQL migration in its own transaction."""

import os
from pathlib import Path

import psycopg

MIGRATIONS = Path(__file__).resolve().parent / "migrations"


def migrate(database_url: str, migrations_dir: Path = MIGRATIONS) -> list[str]:
    applied = []
    with psycopg.connect(database_url, autocommit=True) as conn:
        # The session lock spans file commits and is released when this connection closes.
        conn.execute(
            "SELECT pg_advisory_lock(hashtextextended('gpdb.schema_migrations', 0))"
        )
        conn.execute("""
            CREATE TABLE IF NOT EXISTS public.schema_migrations (
                filename text PRIMARY KEY,
                applied_at timestamptz NOT NULL DEFAULT now()
            )
        """)
        done = {
            row[0]
            for row in conn.execute("SELECT filename FROM public.schema_migrations")
        }
        for path in sorted(migrations_dir.glob("[0-9][0-9][0-9]_*.sql")):
            if path.name in done:
                continue
            with conn.transaction():
                conn.execute(path.read_text(encoding="utf-8"))
                conn.execute(
                    "INSERT INTO public.schema_migrations (filename) VALUES (%s)",
                    (path.name,),
                )
            applied.append(path.name)
    return applied


if __name__ == "__main__":
    new_files = migrate(os.environ["DATABASE_URL"])
    for filename in new_files:
        print(filename)
    print(f"{len(new_files)} migration(s) applied.")
