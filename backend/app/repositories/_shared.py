"""Common query loading, pagination and access checks for dict-row connections."""

from datetime import date
from functools import cache
from pathlib import Path

from .errors import Forbidden, NotFound

QUERY_DIR = Path(__file__).resolve().parents[3] / "db" / "queries"


@cache
def query(name):
    return (QUERY_DIR / f"{name}.sql").read_text(encoding="utf-8")


def required(row, label):
    if row is None:
        raise NotFound(f"{label} not found.")
    return {k: v.isoformat() if isinstance(v, date) else v for k, v in row.items()}


def require_role(role, expected):
    if role != expected:
        raise Forbidden(f"This operation requires the {expected} role.")


def offset(page, page_size):
    return min((page - 1) * page_size, 2**63 - 1)


def paged(conn, statement, params, page, page_size):
    # Share one ordered result and one MVCC snapshot between count and page,
    # including requests whose offset is beyond the last item.
    row = conn.execute(
        f"""
        WITH result AS MATERIALIZED ({statement})
        SELECT (SELECT count(*) FROM result) AS total,
               ARRAY(SELECT to_jsonb(r) FROM result r LIMIT %(take)s OFFSET %(skip)s) AS items
    """,
        {**params, "take": page_size, "skip": offset(page, page_size)},
    ).fetchone()
    return {**row, "page": page, "page_size": page_size}


def readable_result(conn, ids, user_id, statement, params):
    """Return a one-row query only if every referenced set is readable in this snapshot."""
    ids = sorted(set(ids))
    row = conn.execute(
        f"""
        WITH access AS (
            SELECT count(*) AS found, bool_and(is_public OR owner_id IS NOT DISTINCT FROM %(viewer)s::bigint)
                   AS readable
            FROM app.gene_set WHERE set_id = ANY(%(access_ids)s::bigint[])
        )
        SELECT found, readable, CASE WHEN found = %(needed)s AND readable
               THEN (SELECT to_jsonb(r) FROM ({statement}) r) END AS payload FROM access
    """,
        {**params, "viewer": user_id, "access_ids": ids, "needed": len(ids)},
    ).fetchone()
    if row["found"] != len(ids):
        raise NotFound("Gene set not found.")
    if not row["readable"]:
        raise Forbidden("This gene set is private.")
    return row["payload"]
