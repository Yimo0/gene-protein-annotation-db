"""Transactional import, logical rollback and batch reports for PostgreSQL 16."""

import csv
import sys
from collections import Counter

import psycopg
from psycopg.rows import dict_row

from db.migrate import MIGRATIONS, migrate

from . import import_history
from .import_annotations import annotations
from .import_entities import ontology, uniprot, verify_genes
from .import_files import GENES, SOURCES, Counts, Snapshot, stage

LOCK = "SELECT pg_advisory_lock(hashtextextended('gpdb.course.etl',0))"
COUNT_FIELDS = (
    "n_read",
    "n_inserted",
    "n_unchanged",
    "n_duplicate",
    "n_rejected",
    "n_unmapped",
    "n_retired",
)


def check_schema(conn):
    exists = conn.execute("SELECT to_regclass('public.schema_migrations')").fetchone()[
        0
    ]
    done = (
        {r[0] for r in conn.execute("SELECT filename FROM public.schema_migrations")}
        if exists
        else set()
    )
    missing = sorted(
        p.name for p in MIGRATIONS.glob("[0-9][0-9][0-9]_*.sql") if p.name not in done
    )
    if missing:
        raise ValueError(
            f"Pending migrations: {', '.join(missing)}. Use load --migrate."
        )


def register(conn, snapshot, source):
    name = SOURCES[source][0]
    meta = snapshot.files[name]
    return conn.execute(
        """INSERT INTO etl.import_batch(source,source_url,source_version,accessed_at,file_name,
        sha256,snapshot_id,started_by) VALUES (%s,%s,%s,%s,%s,%s,%s,'gpdb-etl') RETURNING batch_id""",
        (
            source,
            meta["source_url"],
            meta["source_version"],
            meta["accessed_at"],
            name,
            meta["file_sha256"],
            snapshot.id,
        ),
    ).fetchone()[0]


def fail(conn, batch, exc):
    conn.execute(
        """UPDATE etl.import_batch SET status='failed',finished_at=clock_timestamp(),error_message=%s
        WHERE batch_id=%s AND status='running'""",
        (str(exc) or type(exc).__name__, batch),
    )


def reject_attempt(conn, snapshot, source, message):
    exc = ValueError(message)
    fail(conn, register(conn, snapshot, source), exc)
    raise exc


def file_info(snapshot, source):
    names = SOURCES[source] + ((GENES,) if source == "uniprot" else ())
    return {
        n: (snapshot.files[n]["file_sha256"], snapshot.files[n]["row_count"])
        for n in names
    }


def import_batch(conn, snapshot, source, force):
    version = snapshot.files[SOURCES[source][0]]["source_version"]
    prior = conn.execute(
        """SELECT batch_id,sha256 FROM etl.import_batch
        WHERE source=%s AND source_version=%s AND status='succeeded'""",
        (source, version),
    ).fetchone()
    files = file_info(snapshot, source)
    if prior:
        previous = {
            n: (sha, count)
            for n, sha, count in conn.execute(
                "SELECT file_name,sha256,row_count FROM etl.batch_file WHERE batch_id=%s",
                (prior[0],),
            )
        }
        if previous != files or prior[1] != files[SOURCES[source][0]][0]:
            reject_attempt(
                conn,
                snapshot,
                source,
                f"{source} {version}: different checksums for an already successful version",
            )
        if not force:
            return prior[0], "skipped"
        if (
            conn.execute(
                """SELECT FROM etl.import_batch WHERE source=%s AND status='succeeded' AND batch_id>%s
            LIMIT 1""",
                (source, prior[0]),
            ).fetchone()
            is not None
        ):
            reject_attempt(
                conn,
                snapshot,
                source,
                f"Cannot force an older {source} release over a newer successful batch",
            )
    batch = register(conn, snapshot, source)
    try:
        with conn.transaction():
            import_history.save(conn, batch, source, prior[0] if prior else None)
            with conn.cursor() as cur:
                cur.executemany(
                    "INSERT INTO etl.batch_file VALUES (%s,%s,%s,%s)",
                    [(batch, n, *values) for n, values in files.items()],
                )
            content = stage(conn, snapshot, source)
            counts = Counts()
            if source == "go_ontology":
                ontology(conn, batch, version, content, counts)
            elif source == "uniprot":
                uniprot(conn, batch, content, counts, snapshot.rows(GENES))
            elif source == "go_gaf":
                annotations(conn, batch, version, content, counts)
            else:
                verify_genes(conn, content, counts)
            by_type = Counter(r[2] for r in counts.issues)
            if counts.issues:
                with (
                    conn.cursor() as cur,
                    cur.copy("""COPY etl.import_issue(batch_id,line_no,source_id,issue_type,reason,raw_line)
                    FROM STDIN""") as cp,
                ):
                    for issue in counts.issues:
                        cp.write_row((batch, *issue))
            if prior:
                conn.execute(
                    "UPDATE etl.import_batch SET status='retired' WHERE batch_id=%s",
                    (prior[0],),
                )
            conn.execute(
                """UPDATE etl.import_batch SET status='succeeded',finished_at=clock_timestamp(),
                n_read=%s,n_inserted=%s,n_unchanged=%s,n_duplicate=%s,n_rejected=%s,n_unmapped=%s,n_retired=%s
                WHERE batch_id=%s""",
                (
                    sum(len(rows) for rows in content.values()),
                    counts.inserted,
                    counts.unchanged,
                    by_type["duplicate"],
                    by_type["rejected"],
                    by_type["unmapped"],
                    counts.retired,
                    batch,
                ),
            )
        return batch, "succeeded"
    except Exception as exc:
        fail(conn, batch, exc)
        raise


def load(database_url, directory, force=False, run_migrations=False):
    snapshot = Snapshot(directory)
    if run_migrations:
        applied = migrate(database_url)
        print(f"{len(applied)} migration(s) applied.")
    results = {}
    with psycopg.connect(database_url, autocommit=True) as conn:
        conn.execute(LOCK)
        check_schema(conn)
        conn.execute("""UPDATE etl.import_batch SET status='failed',error_message='Previous loader disconnected',
            finished_at=clock_timestamp() WHERE status='running' AND started_by='gpdb-etl'""")
        # Verify every file before changing any source, including before an idempotent skip.
        for source, names in SOURCES.items():
            for name in names:
                try:
                    snapshot.verify(name)
                except (OSError, ValueError) as exc:
                    fail(conn, register(conn, snapshot, source), exc)
                    raise
        print("\t".join(("source", "batch_id", "action", *COUNT_FIELDS)), flush=True)
        for source in SOURCES:
            batch, state = import_batch(conn, snapshot, source, force)
            results[source] = batch, state
            counts = conn.execute(
                "SELECT n_read,n_inserted,n_unchanged,n_duplicate,n_rejected,n_unmapped,n_retired "
                "FROM etl.import_batch WHERE batch_id=%s",
                (batch,),
            ).fetchone()
            print("\t".join(map(str, (source, batch, state, *counts))), flush=True)
    return results


def rollback(database_url, batch):
    with psycopg.connect(database_url, autocommit=True) as conn, conn.transaction():
        conn.execute(LOCK)
        check_schema(conn)
        record = conn.execute(
            """SELECT b.source,b.status,u.supersedes_batch_id,u.rolled_back_at
            FROM etl.import_batch b JOIN etl.batch_undo u USING(batch_id) WHERE b.batch_id=%s FOR UPDATE""",
            (batch,),
        ).fetchone()
        if record is None or record[1] != "succeeded" or record[3] is not None:
            raise ValueError(
                f"Batch {batch} has no pending successful import to roll back"
            )
        source, _, prior, _ = record
        depends = [source]
        if source in ("go_ontology", "uniprot"):
            depends.append("go_gaf")
        newer = conn.execute(
            """SELECT batch_id FROM etl.import_batch WHERE source=ANY(%s)
            AND status='succeeded' AND batch_id>%s ORDER BY batch_id DESC LIMIT 1""",
            (depends, batch),
        ).fetchone()
        if newer:
            raise ValueError(f"Roll back newer dependent batch {newer[0]} first")
        import_history.undo(conn, batch, source)
        conn.execute(
            "UPDATE etl.import_batch SET status='retired' WHERE batch_id=%s", (batch,)
        )
        if prior:
            conn.execute(
                "UPDATE etl.import_batch SET status='succeeded' WHERE batch_id=%s",
                (prior,),
            )
        conn.execute(
            "UPDATE etl.batch_undo SET rolled_back_at=clock_timestamp() WHERE batch_id=%s",
            (batch,),
        )
    print(f"batch {batch} retired")


def report(database_url, batch, issue_type=None, fmt="table"):
    with psycopg.connect(database_url, row_factory=dict_row) as conn:
        summary = conn.execute(
            "SELECT * FROM etl.v_import_batch_report WHERE batch_id=%s", (batch,)
        ).fetchone()
        if summary is None:
            raise ValueError(f"Unknown batch {batch}")
        issues = conn.execute(
            """SELECT line_no,source_id,issue_type,reason FROM etl.import_issue
            WHERE batch_id=%s AND (%s::text IS NULL OR issue_type=%s) ORDER BY line_no,issue_id""",
            (batch, issue_type, issue_type),
        ).fetchall()
    writer = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
    if fmt == "table":
        for field in (
            "batch_id",
            "source",
            "source_version",
            "status",
            *COUNT_FIELDS,
            "error_message",
        ):
            print(f"{field:<15} {summary[field] if summary[field] is not None else ''}")
    if fmt == "tsv" and issue_type is None:
        writer.writerow(summary)
        writer.writerow(summary.values())
    if fmt == "table" or issue_type is not None:
        writer.writerow(("line_no", "source_id", "issue_type", "reason"))
        writer.writerows(r.values() for r in issues)
