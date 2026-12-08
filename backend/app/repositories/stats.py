from ._shared import query, readable_result


def get_annotation_stats(
    conn, *, group_by="aspect", set_id=None, user_id=None, role=None
):
    statement = query("q5")
    params = {"group_by": group_by, "set_id": set_id}
    if set_id is None:
        return {"items": conn.execute(statement, params).fetchall()}
    report = f"SELECT ARRAY(SELECT to_jsonb(r) FROM ({statement}) r) AS items"
    return readable_result(conn, [set_id], user_id, report, params)
