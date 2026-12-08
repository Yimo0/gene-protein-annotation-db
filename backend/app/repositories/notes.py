from ._shared import paged, require_role, required
from .errors import Conflict, Forbidden, Invalid, NotFound

_TARGETS = {
    "gene": ("ref.gene", "gene_id"),
    "protein": ("ref.protein", "protein_id"),
    "annotation": ("ref.annotation", "annotation_id"),
}
_FIELDS = """
    note_id, CASE WHEN gene_id IS NOT NULL THEN 'gene' WHEN protein_id IS NOT NULL THEN 'protein'
                  ELSE 'annotation' END AS target_type,
    coalesce(gene_id, protein_id, annotation_id) AS target_id,
    body, version, author_id, updated_by, updated_at
"""


def _target(target_type):
    if target_type not in _TARGETS:
        raise Invalid("Unknown note target type.")
    return _TARGETS[target_type]


def list_notes(
    conn, *, target_type, target_id, page=1, page_size=50, user_id=None, role=None
):
    table, column = _target(target_type)
    required(
        conn.execute(
            f"SELECT {column} FROM {table} WHERE {column}=%s", (target_id,)
        ).fetchone(),
        "Note target",
    )
    return paged(
        conn,
        f"""
        SELECT {_FIELDS} FROM app.local_note WHERE {column}=%(target_id)s ORDER BY updated_at DESC, note_id DESC
    """,
        {"target_id": target_id},
        page,
        page_size,
    )


def create_note(conn, *, target_type, target_id, body, user_id=None, role=None):
    require_role(role, "maintainer")
    if user_id is None:
        raise Forbidden("A maintainer account is required.")
    table, column = _target(target_type)
    row = conn.execute(
        f"""
        INSERT INTO app.local_note ({column}, body, author_id, updated_by)
        SELECT t.{column}, %(body)s, %(user_id)s, %(user_id)s
        FROM {table} t WHERE t.{column}=%(target_id)s
        RETURNING {_FIELDS}
    """,
        {"body": body, "user_id": user_id, "target_id": target_id},
    ).fetchone()
    return required(row, "Note target")


def update_note(conn, *, id, body, version, user_id=None, role=None):
    require_role(role, "maintainer")
    if user_id is None:
        raise Forbidden("A maintainer account is required.")
    row = conn.execute(
        f"""
        UPDATE app.local_note SET body=%(body)s, version=version+1, updated_by=%(user_id)s,
            updated_at=statement_timestamp()
        WHERE note_id=%(id)s AND version=%(version)s RETURNING {_FIELDS}
    """,
        {"id": id, "body": body, "version": version, "user_id": user_id},
    ).fetchone()
    if row is not None:
        return required(row, "Note")
    # A distinct statement sees the winner of a concurrent update under READ COMMITTED.
    latest = conn.execute(
        f"SELECT {_FIELDS} FROM app.local_note WHERE note_id=%s", (id,)
    ).fetchone()
    if latest is None:
        raise NotFound("Note not found.")
    current = required(latest, "Note")
    error = Conflict(
        "This note has been updated.",
        {"current_version": current["version"], "current": current},
    )
    error.code = "version_conflict"
    raise error
