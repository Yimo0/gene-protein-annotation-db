"""Run the canonical queries against the same snapshot served by the Flask client."""

from collections import Counter
from datetime import date, datetime
from pathlib import Path

import pytest

pytestmark = pytest.mark.consistency
QUERIES = Path(__file__).resolve().parents[2] / "queries"


def run_sql(conn, filename, **params):
    statement = (QUERIES / filename).read_text(encoding="utf-8")
    rows = conn.execute(statement, params).fetchall()
    return [
        {
            key: value.isoformat() if isinstance(value, date) else value
            for key, value in row.items()
        }
        for row in rows
    ]


def get(client, path, params=None, headers=None):
    query = {
        key: str(value).lower() if isinstance(value, bool) else value
        for key, value in (params or {}).items()
        if value is not None
    }
    response = client.get("/api/v1" + path, query_string=query, headers=headers)
    assert response.status_code == 200, (path, query, response.get_json())
    return response.get_json()


def all_pages(client, path, params, *, size=50, headers=None):
    def fetch(number):
        return get(client, path, {**params, "page": number, "page_size": size}, headers)

    first = fetch(1)
    total = first["total"]
    items = []
    metadata = {k: v for k, v in first.items() if k not in ("page", "items")}
    for number in range(1, max(1, (total + size - 1) // size) + 1):
        page = first if number == 1 else fetch(number)
        assert page["page"] == number and page["page_size"] == size
        assert {k: v for k, v in page.items() if k not in ("page", "items")} == metadata
        assert len(page["items"]) == min(size, total - len(items))
        items.extend(page["items"])
    assert len(items) == total
    return {**metadata, "items": items}


def same_rows(sql_rows, api_rows, key):
    sql_ids = [row[key] for row in sql_rows]
    api_ids = [row[key] for row in api_rows]
    assert len(sql_ids) == len(set(sql_ids))
    assert api_ids == sql_ids
    assert api_rows == sql_rows


@pytest.mark.parametrize(
    ("term", "match", "symbols"),
    [
        ("FACD", "exact", ["BRCA2", "FANCD2"]),
        ("BRCA", "prefix", ["BRCA1", "BRCA2"]),
        ("P38398", "exact", ["BRCA1"]),
    ],
)
def test_q1_search(snapshot_db, client, term, match, symbols):
    params = {"q": term, "match": match}
    rows = run_sql(snapshot_db, "q1.sql", **params)
    result = all_pages(client, "/genes", params, size=1)
    same_rows(rows, result["items"], "gene_id")
    assert result["ambiguous"] == (len(rows) > 1)
    assert [row["symbol"] for row in rows] == symbols


@pytest.mark.parametrize(
    ("accession", "aspect", "category", "include_not", "count", "negative"),
    [
        ("P38398", None, None, False, 331, 0),
        ("P38398", "F", "experimental", False, 135, 0),
        ("Q99497", None, None, True, 288, 6),
    ],
)
def test_q2_annotations(
    snapshot_db, client, accession, aspect, category, include_not, count, negative
):
    filters = {
        "aspect": aspect,
        "evidence_category": category,
        "evidence_code": None,
        "include_not": include_not,
    }
    rows = run_sql(snapshot_db, "q2.sql", accession=accession, **filters)
    for row in rows:
        # These two GAF columns are only returned by SQL.
        del row["extension"], row["isoform_form_id"]
    result = all_pages(client, f"/proteins/{accession}/annotations", filters)
    same_rows(rows, result["items"], "annotation_id")
    assert len(rows) == count
    assert sum(row["is_not"] for row in rows) == negative


@pytest.mark.parametrize(
    ("category", "count", "has_brca1"),
    [
        (None, 201, True),
        ("experimental", 57, False),
        ("electronic", 101, True),
    ],
)
def test_q3_two_go_terms(snapshot_db, client, category, count, has_brca1):
    go_a, go_b = "GO:0006281", "GO:0005634"
    params = {"go_a": go_a, "go_b": go_b, "evidence_category": category}
    rows = run_sql(snapshot_db, "q3.sql", **params)
    assert run_sql(snapshot_db, "q3_intersect.sql", **params) == rows
    result = all_pages(
        client,
        "/proteins",
        {
            "go_all": f"{go_a},{go_b}",
            "evidence_category": category,
        },
    )
    same_rows(rows, result["items"], "accession")
    assert len(rows) == count
    assert any(row["accession"] == "P38398" for row in rows) == has_brca1


@pytest.mark.parametrize(
    "operations",
    [
        ("intersection",),
        ("union",),
        ("a_minus_b", "b_minus_a"),
    ],
    ids=["intersection", "union", "both-differences"],
)
def test_q4_compare_sets(snapshot_db, client, accounts, gene_sets, operations):
    a, b = gene_sets
    symbols = {
        "intersection": ["BRCA2", "RAD51"],
        "union": ["ATM", "BRCA1", "BRCA2", "RAD51"],
        "a_minus_b": ["BRCA1"],
        "b_minus_a": ["ATM"],
    }
    for op in operations:
        params = {"a": a, "b": b, "op": op}
        (sql_result,) = run_sql(snapshot_db, "q4.sql", **params)
        result = all_pages(
            client, "/gene-sets/compare", params, size=1, headers=accounts["researcher"]
        )
        assert (
            result["counts"]
            == sql_result["counts"]
            == {
                "a": 3,
                "b": 3,
                "intersection": 2,
                "union": 4,
                "a_only": 1,
                "b_only": 1,
            }
        )
        same_rows(sql_result["items"], result["items"], "gene_id")
        assert [row["symbol"] for row in result["items"]] == symbols[op]


def check_stats(conn, client, group_by, set_id=None, headers=None):
    params = {"group_by": group_by, "set_id": set_id}
    rows = run_sql(conn, "q5.sql", **params)
    result = get(client, "/stats/annotations", params, headers)
    same_rows(rows, result["items"], "group")
    print(
        group_by,
        "global" if set_id is None else "set A",
        [(r["group"], r["n_proteins"], r["n_annotations"]) for r in result["items"]],
    )
    return rows


@pytest.mark.parametrize("group_by", ["aspect", "evidence_category"])
def test_q5_global_stats(snapshot_db, client, group_by):
    rows = check_stats(snapshot_db, client, group_by)
    assert sum(row["n_annotations"] for row in rows) == 40601


def test_q5_set_stats(snapshot_db, client, accounts, gene_sets):
    rows = check_stats(
        snapshot_db, client, "aspect", gene_sets[0], accounts["researcher"]
    )
    assert {row["group"] for row in rows} == {"C", "F", "P"}
    assert all(0 < row["n_proteins"] <= 3 for row in rows)


@pytest.mark.parametrize(
    ("source", "issue_type", "read", "inserted", "unchanged"),
    [
        ("go_ontology", "duplicate", 12688, 12688, 0),
        ("go_gaf", None, 40667, 40667, 0),
        ("gene_list", "unmapped", 440, 0, 440),
    ],
)
def test_q6_batch_report(
    snapshot_db, client, accounts, source, issue_type, read, inserted, unchanged
):
    headers = accounts["maintainer"]
    listed = all_pages(
        client,
        "/imports",
        {"source": source, "status": "succeeded"},
        size=1,
        headers=headers,
    )
    sql_ids = snapshot_db.execute(
        """
        SELECT batch_id FROM etl.import_batch WHERE source = %s AND status = 'succeeded'
        ORDER BY started_at DESC, batch_id DESC
    """,
        (source,),
    ).fetchall()
    assert [b["batch_id"] for b in listed["items"]] == [r["batch_id"] for r in sql_ids]
    (batch,) = [b for b in listed["items"] if b["snapshot_id"] == "2026-12-08"]
    batch_id = batch["batch_id"]
    (report,) = run_sql(snapshot_db, "q6.sql", batch_id=batch_id, issue_type=issue_type)
    path = f"/imports/{batch_id}"
    issues = all_pages(client, path + "/issues", {"type": issue_type}, headers=headers)
    assert issues["items"] == report.pop("issues")
    all_issues = (
        issues
        if issue_type is None
        else all_pages(client, path + "/issues", {}, headers=headers)
    )["items"]
    by_type = Counter(row["issue_type"] for row in all_issues)
    for kind in ("unmapped", "duplicate", "rejected"):
        assert by_type[kind] == report.pop("issue_" + kind) == report["n_" + kind]
    assert set(report.pop("unmapped_ids")) == {
        row["source_id"]
        for row in all_issues
        if row["issue_type"] == "unmapped" and row["source_id"] is not None
    }
    detail = get(client, path, headers=headers)
    # PostgreSQL JSON can omit trailing fractional zeros in the list response.
    for row in (detail, batch, report):
        for field in ("accessed_at", "started_at", "finished_at"):
            row[field] = datetime.fromisoformat(row[field])
    assert detail == batch == report
    assert (batch["n_read"], batch["n_inserted"], batch["n_unchanged"]) == (
        read,
        inserted,
        unchanged,
    )
