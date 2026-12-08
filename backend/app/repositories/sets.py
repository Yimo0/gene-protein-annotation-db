from pathlib import Path

from psycopg.errors import UniqueViolation

from ._shared import offset, paged, query, readable_result, require_role, required
from .errors import Conflict, Forbidden, Invalid, NotFound

_UNSET = object()
_FIELDS = "s.set_id, s.owner_id, s.name, s.description, s.is_public, s.created_at, s.updated_at"
_MEMBERS = "(SELECT count(*) FROM app.gene_set_member m WHERE m.set_id=s.set_id)"
_ADD_MEMBERS = Path(__file__).with_name("add_members.sql").read_text(encoding="utf-8")


def _check_owner(owner, user_id):
    if owner is None:
        raise NotFound("Gene set not found.")
    if owner != user_id:
        raise Forbidden("Only the owner can change this gene set.")


def _owner_after_miss(conn, set_id, user_id):
    record = conn.execute(
        "SELECT owner_id FROM app.gene_set WHERE set_id=%s", (set_id,)
    ).fetchone()
    _check_owner(record["owner_id"] if record else None, user_id)


def list_gene_sets(
    conn, *, scope="readable", page=1, page_size=50, user_id=None, role=None
):
    if scope == "mine" and user_id is None:
        raise Forbidden("A user is required for this scope.")
    return paged(
        conn,
        f"""
        SELECT {_FIELDS}, {_MEMBERS} AS n_members FROM app.gene_set s
        WHERE s.owner_id=%(user_id)s OR (%(scope)s='readable' AND s.is_public)
        ORDER BY s.updated_at DESC, s.set_id
    """,
        {"user_id": user_id, "scope": scope},
        page,
        page_size,
    )


def create_gene_set(
    conn, *, name, description=None, is_public=False, user_id=None, role=None
):
    require_role(role, "researcher")
    row = conn.execute(
        """
        INSERT INTO app.gene_set AS s (owner_id, name, description, is_public)
        SELECT u.user_id, %(name)s, %(description)s, %(is_public)s FROM app.app_user u
        WHERE u.user_id=%(user_id)s AND u.is_active AND u.role='researcher'
        ON CONFLICT (owner_id,name) DO NOTHING
        RETURNING s.set_id, s.owner_id, s.name, s.description, s.is_public, s.created_at, s.updated_at, 0 AS n_members
    """,
        {
            "user_id": user_id,
            "name": name,
            "description": description,
            "is_public": is_public,
        },
    ).fetchone()
    if row is None:
        account = conn.execute(
            "SELECT FROM app.app_user WHERE user_id=%s AND is_active AND role='researcher'",
            (user_id,),
        ).fetchone()
        if account is None:
            raise Forbidden("An active researcher account is required.")
        raise Conflict("A gene set with this name already exists.")
    return required(row, "Gene set")


def get_gene_set(conn, *, id, page=1, page_size=50, user_id=None, role=None):
    result = readable_result(
        conn,
        [id],
        user_id,
        f"""
        SELECT {_FIELDS}, {_MEMBERS} AS n_members,
               ARRAY(SELECT jsonb_build_object('gene_id', g.gene_id, 'stable_id', g.stable_id,
                                'symbol', g.symbol, 'added_at', m.added_at)
                     FROM app.gene_set_member m JOIN ref.gene g USING (gene_id) WHERE m.set_id=s.set_id
                     ORDER BY g.symbol COLLATE "C", g.gene_id LIMIT %(take)s OFFSET %(skip)s) AS members
        FROM app.gene_set s WHERE s.set_id=%(id)s
    """,
        {"id": id, "take": page_size, "skip": offset(page, page_size)},
    )
    return {
        **result,
        "total": result["n_members"],
        "page": page,
        "page_size": page_size,
    }


def update_gene_set(
    conn, *, id, name=None, description=_UNSET, is_public=None, user_id=None, role=None
):
    if name is None and description is _UNSET and is_public is None:
        raise Invalid("At least one field must be supplied.")
    params = {
        "id": id,
        "user_id": user_id,
        "name": name,
        "is_public": is_public,
        "set_description": description is not _UNSET,
        "description": None if description is _UNSET else description,
    }
    try:
        row = conn.execute(
            f"""
            UPDATE app.gene_set s SET name=coalesce(%(name)s, s.name), is_public=coalesce(%(is_public)s, s.is_public),
                description=CASE WHEN %(set_description)s THEN %(description)s ELSE s.description END,
                updated_at=statement_timestamp()
            WHERE s.set_id=%(id)s AND s.owner_id=%(user_id)s AND NOT EXISTS (
                SELECT FROM app.gene_set other WHERE other.owner_id=s.owner_id AND other.set_id<>s.set_id
                  AND other.name=%(name)s
            )
            RETURNING {_FIELDS}, {_MEMBERS} AS n_members
        """,
            params,
        ).fetchone()
    except UniqueViolation as exc:
        raise Conflict("A gene set with this name already exists.") from exc
    if row is None:
        _owner_after_miss(conn, id, user_id)
        raise Conflict("A gene set with this name already exists.")
    return required(row, "Gene set")


def delete_gene_set(conn, *, id, user_id=None, role=None):
    row = conn.execute(
        "DELETE FROM app.gene_set WHERE set_id=%s AND owner_id=%s RETURNING set_id",
        (id, user_id),
    ).fetchone()
    if row is None:
        _owner_after_miss(conn, id, user_id)
        raise NotFound("Gene set not found.")


def add_gene_set_members(
    conn, *, id, identifiers, on_ambiguous="skip", user_id=None, role=None
):
    row = conn.execute(
        _ADD_MEMBERS,
        {
            "id": id,
            "user_id": user_id,
            "identifiers": identifiers,
            "on_ambiguous": on_ambiguous,
        },
    ).fetchone()
    _check_owner(row.pop("owner_id"), user_id)
    return row


def remove_gene_set_member(conn, *, id, gene_id, user_id=None, role=None):
    row = conn.execute(
        """
        WITH writable AS (
            SELECT set_id FROM app.gene_set WHERE set_id=%(id)s AND owner_id=%(user_id)s FOR UPDATE
        ), removed AS (
            DELETE FROM app.gene_set_member m USING writable s
            WHERE m.set_id=s.set_id AND m.gene_id=%(gene_id)s
            RETURNING m.set_id
        )
        UPDATE app.gene_set s SET updated_at=statement_timestamp() FROM removed
        WHERE s.set_id=removed.set_id AND s.owner_id=%(user_id)s RETURNING s.set_id
    """,
        {"id": id, "gene_id": gene_id, "user_id": user_id},
    ).fetchone()
    if row is None:
        _owner_after_miss(conn, id, user_id)
        raise NotFound("Gene set member not found.")


def compare_gene_sets(
    conn, *, a, b, op="intersection", page=1, page_size=50, user_id=None, role=None
):
    result = readable_result(
        conn,
        [a, b],
        user_id,
        f"""
        SELECT r.counts, jsonb_array_length(r.items) AS total,
               ARRAY(SELECT value FROM jsonb_array_elements(r.items) WITH ORDINALITY AS m(value, ord)
                     ORDER BY ord LIMIT %(take)s OFFSET %(skip)s) AS items
        FROM ({query("q4")}) r
    """,
        {"a": a, "b": b, "op": op, "take": page_size, "skip": offset(page, page_size)},
    )
    return {**result, "page": page, "page_size": page_size}


def export_gene_set(conn, *, id, format="tsv", user_id=None, role=None):
    result = readable_result(
        conn,
        [id],
        user_id,
        """
        SELECT ARRAY(SELECT to_jsonb(member) FROM (
            SELECT g.stable_id, g.symbol, coalesce((
                SELECT string_agg(DISTINCT p.accession, '|' ORDER BY p.accession)
                FROM ref.gene_protein gp JOIN ref.protein p USING (protein_id)
                WHERE gp.gene_id=g.gene_id AND p.is_active
            ), '') AS accessions
            FROM app.gene_set_member m JOIN ref.gene g USING (gene_id) WHERE m.set_id=%(id)s
            ORDER BY g.symbol COLLATE "C", g.gene_id
        ) member) AS items
    """,
        {"id": id},
    )
    return result["items"]
