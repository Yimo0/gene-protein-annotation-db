from ._shared import paged, query, require_role, required

_BATCH_FIELDS = """
    batch_id, source, source_url, source_version, accessed_at, file_name, sha256, snapshot_id, status,
    n_read, n_inserted, n_unchanged, n_duplicate, n_rejected, n_unmapped, n_retired, error_message,
    started_by, started_at, finished_at
"""


def list_imports(
    conn, *, source=None, status=None, page=1, page_size=50, user_id=None, role=None
):
    require_role(role, "maintainer")
    return paged(
        conn,
        f"""
        SELECT {_BATCH_FIELDS} FROM etl.import_batch
        WHERE (%(source)s::text IS NULL OR source=%(source)s) AND (%(status)s::text IS NULL OR status=%(status)s)
        ORDER BY started_at DESC, batch_id DESC
    """,
        {"source": source, "status": status},
        page,
        page_size,
    )


def get_import(conn, *, batch_id, user_id=None, role=None):
    require_role(role, "maintainer")
    row = conn.execute(
        f"SELECT {_BATCH_FIELDS} FROM ({query('q6')}) batch",
        {"batch_id": batch_id, "issue_type": None},
    ).fetchone()
    return required(row, "Import batch")


def list_import_issues(
    conn,
    *,
    batch_id,
    type=None,
    format="json",
    page=1,
    page_size=50,
    user_id=None,
    role=None,
):
    require_role(role, "maintainer")
    required(
        conn.execute(
            "SELECT batch_id FROM etl.import_batch WHERE batch_id=%s", (batch_id,)
        ).fetchone(),
        "Import batch",
    )
    statement = """
        SELECT line_no, source_id, issue_type, reason FROM etl.import_issue
        WHERE batch_id=%(batch_id)s AND (%(type)s::text IS NULL OR issue_type=%(type)s)
        ORDER BY line_no, issue_id
    """
    params = {"batch_id": batch_id, "type": type}
    if format == "tsv":
        items = conn.execute(statement, params).fetchall()
        return {"items": items, "total": len(items), "page": 1, "page_size": page_size}
    return paged(conn, statement, params, page, page_size)
