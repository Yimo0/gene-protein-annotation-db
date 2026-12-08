import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from time import perf_counter

import psycopg
import pytest
from psycopg.rows import dict_row

from app.repositories import sets
from app.repositories.errors import Conflict, Forbidden, Invalid, NotFound

from .contract import as_delimited, validate

ALICE = {"user_id": 1, "role": "researcher"}
BOB = {"user_id": 2, "role": "researcher"}


def test_list_and_detail(conn):
    assert [
        r["set_id"]
        for r in validate("list_gene_sets", sets.list_gene_sets(conn))["items"]
    ] == [3]
    mine = validate(
        "list_gene_sets", sets.list_gene_sets(conn, scope="mine", page_size=1, **ALICE)
    )
    assert mine["total"] == 2 and mine["items"][0]["owner_id"] == 1
    assert validate("list_gene_sets", sets.list_gene_sets(conn, **ALICE))["total"] == 3
    with pytest.raises(Forbidden):
        sets.list_gene_sets(conn, scope="mine")
    public = validate(
        "get_gene_set", sets.get_gene_set(conn, id=3, page_size=1, page=3)
    )
    assert public["members"] == [] and public["total"] == public["n_members"] == 2
    page = validate(
        "get_gene_set", sets.get_gene_set(conn, id=1, page_size=1, page=2, **ALICE)
    )
    assert page["members"][0]["symbol"] == "BRCA2"
    with pytest.raises(Forbidden):
        sets.get_gene_set(conn, id=1, **BOB)
    with pytest.raises(NotFound):
        sets.get_gene_set(conn, id=999)


def test_create_patch_and_delete(conn):
    created = validate(
        "create_gene_set",
        sets.create_gene_set(conn, name="Brand new", description="initial", **ALICE),
    )
    assert created["n_members"] == 0 and not created["is_public"]
    sid = created["set_id"]
    with pytest.raises(Conflict):
        sets.create_gene_set(conn, name="Brand new", **ALICE)
    with pytest.raises(Forbidden):
        sets.create_gene_set(conn, name="New", user_id=3, role="maintainer")
    with pytest.raises(Conflict):
        sets.update_gene_set(conn, id=sid, name="Repair A", **ALICE)
    changed = validate(
        "update_gene_set", sets.update_gene_set(conn, id=sid, is_public=True, **ALICE)
    )
    assert changed["description"] == "initial" and changed["is_public"]
    assert (
        validate(
            "update_gene_set",
            sets.update_gene_set(
                conn, id=sid, name="Revised", description=None, **ALICE
            ),
        )["description"]
        is None
    )
    with pytest.raises(Invalid):
        sets.update_gene_set(conn, id=sid, **ALICE)
    with pytest.raises(NotFound):
        sets.update_gene_set(conn, id=999, name="X", **ALICE)
    assert (
        validate("delete_gene_set", sets.delete_gene_set(conn, id=sid, **ALICE)) is None
    )
    with pytest.raises(NotFound):
        sets.delete_gene_set(conn, id=sid, **ALICE)


@pytest.mark.parametrize(
    "function,kwargs",
    [
        (sets.update_gene_set, {"name": "other"}),
        (sets.delete_gene_set, {}),
        (sets.add_gene_set_members, {"identifiers": ["ATM"]}),
        (sets.remove_gene_set_member, {"gene_id": 6}),
    ],
)
def test_public_nonowner_cannot_write(conn, function, kwargs):
    with pytest.raises(Forbidden):
        function(conn, id=3, **ALICE, **kwargs)
    with pytest.raises(NotFound):
        function(conn, id=999, **ALICE, **kwargs)
    assert sets.get_gene_set(conn, id=3)["n_members"] == 2


def test_bulk_resolution_order_and_retries(conn):
    sid = sets.create_gene_set(conn, name="Empty", **ALICE)["set_id"]
    identifiers = [
        " DEMO_REPAIR ",
        "NOT_A",
        "RNF53",
        "P38398",
        "NOT_B",
        "NOT_A",
        "DEMO_REPAIR",
    ]
    result = validate(
        "add_gene_set_members",
        sets.add_gene_set_members(conn, id=sid, identifiers=identifiers, **ALICE),
    )
    assert result["added"] == 1 and result["already_present"] == 0
    assert result["unmapped"] == ["NOT_A", "NOT_B", "NOT_A"]
    assert [x["input"] for x in result["ambiguous"]] == [" DEMO_REPAIR ", "DEMO_REPAIR"]
    assert [x["symbol"] for x in result["ambiguous"][0]["candidates"]] == [
        "BRCA1",
        "BRCA2",
    ]
    saved = conn.execute(
        "SELECT input_identifier FROM app.gene_set_member WHERE set_id=%s", (sid,)
    ).fetchone()
    assert saved["input_identifier"] == "RNF53"
    all_result = validate(
        "add_gene_set_members",
        sets.add_gene_set_members(
            conn,
            id=sid,
            identifiers=["DEMO_REPAIR", "BRCA1"],
            on_ambiguous="all",
            **ALICE,
        ),
    )
    assert (
        all_result["added"],
        all_result["already_present"],
        len(all_result["ambiguous"]),
    ) == (1, 1, 1)
    repeat = sets.add_gene_set_members(
        conn, id=sid, identifiers=["DEMO_REPAIR"], on_ambiguous="all", **ALICE
    )
    assert (repeat["added"], repeat["already_present"]) == (0, 2)
    assert (
        validate(
            "remove_gene_set_member",
            sets.remove_gene_set_member(conn, id=sid, gene_id=2, **ALICE),
        )
        is None
    )
    with pytest.raises(NotFound):
        sets.remove_gene_set_member(conn, id=sid, gene_id=2, **ALICE)


def test_compare_and_export(conn):
    gold = Path(__file__).resolve().parents[3] / "db/queries/expected/q4.json"
    for case in json.loads(gold.read_text(encoding="utf-8"))["cases"]:
        result = validate(
            "compare_gene_sets", sets.compare_gene_sets(conn, **case["params"], **ALICE)
        )
        assert [result["counts"], result["items"]] == case["rows"][0]
    page = validate(
        "compare_gene_sets",
        sets.compare_gene_sets(
            conn, a=1, b=2, op="union", page=6, page_size=1, **ALICE
        ),
    )
    assert (
        page["total"] == 4
        and page["items"] == []
        and page["counts"]["intersection"] == 2
    )
    assert (
        validate("compare_gene_sets", sets.compare_gene_sets(conn, a=3, b=3))["total"]
        == 2
    )
    with pytest.raises(Forbidden):
        sets.compare_gene_sets(conn, a=3, b=1)
    with pytest.raises(NotFound):
        sets.compare_gene_sets(conn, a=999, b=3)
    for fmt, media, delimiter in (
        ("tsv", "text/tab-separated-values", "\t"),
        ("csv", "text/csv", ","),
    ):
        rows = sets.export_gene_set(conn, id=3, format=fmt)
        assert rows == [
            {
                "stable_id": "HGNC:1787",
                "symbol": "CDKN2A",
                "accessions": "P42771|Q8N726",
            },
            {"stable_id": "HGNC:12828", "symbol": "XRCC1", "accessions": "P18887"},
        ]
        validate(
            "export_gene_set",
            as_delimited(rows, ["stable_id", "symbol", "accessions"], delimiter),
            media=media,
        )
    with pytest.raises(Forbidden):
        sets.export_gene_set(conn, id=1)
    with pytest.raises(NotFound):
        sets.export_gene_set(conn, id=999)


def test_500_identifiers_one_statement_one_transaction(mini_url):
    class CountStatements:
        def __init__(self, connection):
            self.connection = connection
            self.calls = 0

        def execute(self, *args):
            self.calls += 1
            return self.connection.execute(*args)

    identifiers = ["BRCA1", "RNF53", "DEMO_REPAIR", "ATM", "UNKNOWN"] * 100
    with psycopg.connect(mini_url, row_factory=dict_row, autocommit=True) as connection:
        sid = sets.create_gene_set(connection, name="500-input measurement", **ALICE)[
            "set_id"
        ]
        try:
            counter = CountStatements(connection)
            started = perf_counter()
            with connection.transaction():
                result = sets.add_gene_set_members(
                    counter,
                    id=sid,
                    identifiers=identifiers,
                    on_ambiguous="all",
                    **ALICE,
                )
            elapsed = (perf_counter() - started) * 1000
            print(
                f"500 identifiers: {elapsed:.2f} ms including commit, {counter.calls} SQL statement"
            )
            validate("add_gene_set_members", result)
            assert (
                counter.calls == 1
                and result["added"] == 3
                and result["already_present"] == 0
            )
            assert len(result["ambiguous"]) == len(result["unmapped"]) == 100
            assert sets.get_gene_set(connection, id=sid, **ALICE)["n_members"] == 3
            with pytest.raises(RuntimeError), connection.transaction():
                sets.add_gene_set_members(
                    connection, id=sid, identifiers=["ATR"], **ALICE
                )
                raise RuntimeError("caller rollback")
            assert sets.get_gene_set(connection, id=sid, **ALICE)["n_members"] == 3
        finally:
            sets.delete_gene_set(connection, id=sid, **ALICE)


def test_overlapping_concurrent_batches(mini_url):
    ready = Barrier(2)
    with psycopg.connect(mini_url, row_factory=dict_row, autocommit=True) as setup:
        sid = sets.create_gene_set(setup, name="two writers", **ALICE)["set_id"]

        def add(identifiers):
            with psycopg.connect(
                mini_url, row_factory=dict_row, autocommit=True
            ) as writer:
                ready.wait(timeout=10)
                with writer.transaction():
                    return sets.add_gene_set_members(
                        writer, id=sid, identifiers=identifiers, **ALICE
                    )

        try:
            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(add, [["BRCA1", "BRCA2"], ["RNF53", "BRCA2"]]))
            assert sorted((r["added"], r["already_present"]) for r in results) == [
                (0, 2),
                (2, 0),
            ]
            assert sets.get_gene_set(setup, id=sid, **ALICE)["total"] == 2
        finally:
            sets.delete_gene_set(setup, id=sid, **ALICE)
