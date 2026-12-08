import csv
from datetime import datetime
from io import StringIO


def test_import_report_json_tsv_and_maintainer_access(api):
    assert api("get_health") == {"status": "ok", "db": "ok"}
    latest = {row["source"]: row for row in api("get_meta")}
    gaf = latest["go_gaf"]
    assert (gaf["source_version"], gaf["snapshot_id"], gaf["batch_id"]) == (
        "gaf-2",
        "mini-2",
        5,
    )
    maintainer = api.login("admin")
    query = {"source": "go_gaf"}
    history = api("list_imports", token=maintainer, query=query)
    assert {(r["batch_id"], r["status"]) for r in history["items"]} == {
        (4, "succeeded"),
        (5, "succeeded"),
        (6, "failed"),
    }
    succeeded = api(
        "list_imports", token=maintainer, query={**query, "status": "succeeded"}
    )
    assert [r["batch_id"] for r in succeeded["items"]] == [5, 4]
    batch_id = succeeded["items"][0]["batch_id"]
    report = api("get_import", batch_id=batch_id, token=maintainer)
    assert (report["source_version"], report["snapshot_id"]) == (
        gaf["source_version"],
        gaf["snapshot_id"],
    )
    assert {k: v for k, v in report.items() if k.startswith("n_")} == {
        "n_read": 21,
        "n_inserted": 15,
        "n_unchanged": 3,
        "n_duplicate": 1,
        "n_rejected": 1,
        "n_unmapped": 1,
        "n_retired": 1,
    }

    text_media = "text/tab-separated-values"
    columns = ["line_no", "source_id", "issue_type", "reason"]
    all_rows = []
    for kind, line_no, source_id, reason in [
        ("unmapped", 20, "Q9ZZZ9", "No matching protein accession"),
        ("duplicate", 21, "P38398", "Repeated GAF row in this file"),
        ("rejected", 22, "GO:BAD", "Malformed GO identifier"),
    ]:
        page = api(
            "list_import_issues",
            batch_id=batch_id,
            token=maintainer,
            query={"type": kind},
        )
        assert page["total"] == 1
        expected = {
            "line_no": line_no,
            "source_id": source_id,
            "issue_type": kind,
            "reason": reason,
        }
        assert page["items"] == [expected]
        text = api(
            "list_import_issues",
            batch_id=batch_id,
            token=maintainer,
            media=text_media,
            query={"type": kind, "format": "tsv"},
        )
        reader = csv.DictReader(StringIO(text, newline=""), delimiter="\t")
        assert reader.fieldnames == columns
        expected_text = {**expected, "line_no": str(line_no)}
        assert list(reader) == [expected_text]
        all_rows.append(expected_text)

    page_two = {"page": 2, "page_size": 1}
    middle = api(
        "list_import_issues", batch_id=batch_id, token=maintainer, query=page_two
    )
    assert middle["total"] == 3 and [r["line_no"] for r in middle["items"]] == [21]
    complete = api(
        "list_import_issues",
        batch_id=batch_id,
        token=maintainer,
        media=text_media,
        query={**page_two, "format": "tsv"},
    )
    assert (
        list(csv.DictReader(StringIO(complete, newline=""), delimiter="\t")) == all_rows
    )

    researcher = api.login("alice")
    for operation, parameters in [
        ("list_imports", {}),
        ("get_import", {"batch_id": batch_id}),
        ("list_import_issues", {"batch_id": batch_id, "query": {"format": "json"}}),
        ("list_import_issues", {"batch_id": batch_id, "query": {"format": "tsv"}}),
    ]:
        assert (
            api(operation, status=403, token=researcher, **parameters)["error"]["code"]
            == "forbidden"
        )
    assert api("list_imports", status=401)["error"]["code"] == "unauthorized"


def test_stale_note_edit_preserves_the_committed_version(api):
    first_editor = api.login("admin")
    second_editor = api.login("admin")
    target = {"target_type": "protein", "target_id": 1}
    created = api(
        "create_note",
        token=first_editor,
        status=201,
        json={**target, "body": "待核对证据"},
    )
    note_id = created["note_id"]

    def read_note(token=None):
        notes = api("list_notes", query=target, token=token)["items"]
        return next(n for n in notes if n["note_id"] == note_id)

    first = read_note(first_editor)
    second = read_note(second_editor)
    assert first["version"] == second["version"] == created["version"] == 1
    saved = api(
        "update_note",
        id=note_id,
        token=first_editor,
        json={"body": "已核对实验依据", "version": first["version"]},
    )
    assert (saved["note_id"], saved["version"], saved["body"]) == (
        note_id,
        2,
        "已核对实验依据",
    )
    stale = api(
        "update_note",
        id=note_id,
        token=second_editor,
        status=409,
        json={"body": "旧版编辑", "version": second["version"]},
    )
    assert stale["error"]["code"] == "version_conflict"
    details = stale["error"]["details"]
    assert set(details) == {"current_version", "current"}
    assert details["current_version"] == 2

    def record(note):
        # PostgreSQL JSON may omit trailing fractional zeros in an RFC 3339 timestamp.
        return {**note, "updated_at": datetime.fromisoformat(note["updated_at"])}

    committed = record(saved)
    assert record(details["current"]) == committed
    assert record(read_note()) == committed
