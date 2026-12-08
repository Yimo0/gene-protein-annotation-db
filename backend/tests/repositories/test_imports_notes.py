from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import psycopg
import pytest
from psycopg.rows import dict_row

from app.repositories import imports, notes
from app.repositories.errors import Conflict, Forbidden, Invalid, NotFound

from .contract import as_delimited, validate

ADMIN = {"user_id": 3, "role": "maintainer"}


def test_import_batches_and_issues(conn):
    page = validate(
        "list_imports",
        imports.list_imports(conn, source="go_gaf", page=2, page_size=1, **ADMIN),
    )
    assert page["total"] == 3 and page["items"][0]["batch_id"] == 5
    failed = validate(
        "list_imports", imports.list_imports(conn, status="failed", **ADMIN)
    )["items"][0]
    assert failed == validate(
        "get_import", imports.get_import(conn, batch_id=6, **ADMIN)
    )
    assert failed["error_message"] == "Checksum mismatch"
    report = validate("get_import", imports.get_import(conn, batch_id=5, **ADMIN))
    assert report["n_read"] == 21 and report["n_retired"] == 1
    issues = validate(
        "list_import_issues",
        imports.list_import_issues(conn, batch_id=5, page_size=1, page=2, **ADMIN),
    )
    assert issues["total"] == 3 and issues["items"][0]["issue_type"] == "duplicate"
    empty = validate(
        "list_import_issues",
        imports.list_import_issues(
            conn, batch_id=5, type="unmapped", page_size=1, page=2, **ADMIN
        ),
    )
    assert empty["total"] == 1 and empty["items"] == []
    assert (
        validate(
            "list_import_issues", imports.list_import_issues(conn, batch_id=6, **ADMIN)
        )["total"]
        == 0
    )
    rows = imports.list_import_issues(
        conn, batch_id=5, format="tsv", page=99, page_size=1, **ADMIN
    )["items"]
    assert [r["line_no"] for r in rows] == [20, 21, 22]
    text = as_delimited(rows, ["line_no", "source_id", "issue_type", "reason"], "\t")
    validate("list_import_issues", text, media="text/tab-separated-values")
    assert "Q9ZZZ9\tunmapped" in text
    for function in (imports.get_import, imports.list_import_issues):
        with pytest.raises(NotFound):
            function(conn, batch_id=999, **ADMIN)


@pytest.mark.parametrize(
    "function,kwargs",
    [
        (imports.list_imports, {}),
        (imports.get_import, {"batch_id": 5}),
        (imports.list_import_issues, {"batch_id": 5}),
        (notes.create_note, {"target_type": "gene", "target_id": 1, "body": "x"}),
        (notes.update_note, {"id": 1, "version": 1, "body": "x"}),
    ],
)
def test_maintainer_operations(conn, function, kwargs):
    with pytest.raises(Forbidden):
        function(conn, user_id=1, role="researcher", **kwargs)


@pytest.mark.parametrize(
    "target_type,target_id", [("gene", 1), ("protein", 1), ("annotation", 3)]
)
def test_note_targets_and_conflict(conn, target_type, target_id):
    created = validate(
        "create_note",
        notes.create_note(
            conn, target_type=target_type, target_id=target_id, body="first", **ADMIN
        ),
    )
    assert (
        created["target_type"] == target_type
        and created["version"] == 1
        and created["author_id"] == 3
    )
    page = validate(
        "list_notes",
        notes.list_notes(
            conn, target_type=target_type, target_id=target_id, page_size=1, page=99
        ),
    )
    assert page["items"] == [] and page["total"] >= 1
    updated = validate(
        "update_note",
        notes.update_note(
            conn, id=created["note_id"], version=1, body="second", **ADMIN
        ),
    )
    assert updated["version"] == 2 and updated["body"] == "second"
    with pytest.raises(Conflict) as caught:
        notes.update_note(conn, id=created["note_id"], version=1, body="stale", **ADMIN)
    err = caught.value
    validate(
        "update_note",
        {"error": {"code": err.code, "message": err.message, "details": err.details}},
        status="409",
    )
    assert err.details == {"current_version": 2, "current": updated}


def test_missing_notes_and_targets(conn):
    with pytest.raises(NotFound):
        notes.update_note(conn, id=999, version=1, body="x", **ADMIN)
    with pytest.raises(NotFound):
        notes.create_note(conn, target_type="gene", target_id=999, body="x", **ADMIN)
    with pytest.raises(NotFound):
        notes.list_notes(conn, target_type="protein", target_id=999)
    with pytest.raises(Invalid):
        notes.list_notes(conn, target_type="unknown", target_id=1)


def test_concurrent_edit_returns_the_committed_winner(mini_url):
    ready = Barrier(2)
    with psycopg.connect(mini_url, autocommit=True, row_factory=dict_row) as setup:
        target = notes.create_note(
            setup, target_type="gene", target_id=1, body="original", **ADMIN
        )["note_id"]

        def edit(body):
            with psycopg.connect(
                mini_url, autocommit=True, row_factory=dict_row
            ) as writer:
                ready.wait(timeout=10)
                try:
                    with writer.transaction():
                        return "updated", notes.update_note(
                            writer, id=target, version=1, body=body, **ADMIN
                        )
                except Conflict as exc:
                    return "conflict", exc.details["current"]

        try:
            with ThreadPoolExecutor(max_workers=2) as pool:
                results = dict(pool.map(edit, ["first editor", "second editor"]))
            assert (
                set(results) == {"updated", "conflict"}
                and results["updated"] == results["conflict"]
            )
            assert validate("update_note", results["updated"])["version"] == 2
        finally:
            setup.execute("DELETE FROM app.local_note WHERE note_id=%s", (target,))
