import json
from pathlib import Path

import pytest
from werkzeug.security import check_password_hash, generate_password_hash

from app.repositories import genes, proteins, stats, users
from app.repositories.errors import Conflict, Forbidden, Invalid, NotFound

from .contract import validate

DNA, NUCLEUS, BINDING = "GO:0006281", "GO:0005634", "GO:0003677"
EXPECTED = Path(__file__).resolve().parents[3] / "db/queries/expected"


def test_users(conn):
    auth = users.get_user_by_username(conn, username="alice")
    assert check_password_hash(auth.pop("password_hash"), "password")
    validate("login", auth, component="user")
    assert validate("get_current_user", users.get_user(conn, user_id=1)) == auth
    password_hash = generate_password_hash("fixture password")
    created = validate(
        "register", users.create_user(conn, username="new", password_hash=password_hash)
    )
    assert created["role"] == "researcher"
    with pytest.raises(Conflict):
        users.create_user(conn, username="new", password_hash=password_hash)
    with pytest.raises(Invalid):
        users.create_user(
            conn, username="other", password_hash=password_hash, role="unknown"
        )
    admin = users.create_user(
        conn, username="new-admin", password_hash=password_hash, role="maintainer"
    )
    validate("get_current_user", admin)
    conn.execute("UPDATE app.app_user SET is_active=false WHERE user_id=1")
    assert users.get_user_by_username(conn, username="alice") is None
    assert users.get_user(conn, user_id=1) is None
    assert users.get_user_by_username(conn, username="absent") is None


@pytest.mark.parametrize(
    "q,mode,total",
    [
        ("DEMO_REPAIR", "exact", 2),
        ("brca", "prefix", 2),
        ("672", "exact", 1),
        ("p38398", "exact", 1),
        ("%", "prefix", 0),
    ],
)
def test_gene_search(conn, q, mode, total):
    page = validate(
        "search_genes", genes.search_genes(conn, q=q, match=mode, page_size=1)
    )
    assert page["total"] == total and len(page["items"]) == min(1, total)
    assert page["ambiguous"] is (total > 1)
    beyond = validate(
        "search_genes", genes.search_genes(conn, q=q, match=mode, page=100, page_size=1)
    )
    assert (
        beyond["items"] == []
        and beyond["total"] == total
        and beyond["ambiguous"] == (total > 1)
    )


def test_gene_and_protein_details(conn):
    detail = validate("get_gene", genes.get_gene(conn, stable_id="HGNC:1787"))
    assert detail["gene_sets"] == [] and [
        p["accession"] for p in detail["proteins"]
    ] == ["P42771", "Q8N726"]
    assert detail["proteins"][0]["mapping_sources"] == [
        "hgnc_xref",
        "uniprot_gene_name",
    ]
    owned = validate("get_gene", genes.get_gene(conn, stable_id="HGNC:1100", user_id=1))
    assert [s["set_id"] for s in owned["gene_sets"]] == [1]
    assert "RNF53" in {a["alias"] for a in owned["aliases"]}
    p = validate("get_protein", proteins.get_protein(conn, accession="p38398"))
    assert len(p["genes"]) == 1 and p["summary"]["n_annotations"] == 3
    no_evidence = validate(
        "get_protein", proteins.get_protein(conn, accession="Q8N726")
    )
    assert no_evidence["summary"]["n_annotations"] == 0
    with pytest.raises(NotFound):
        genes.get_gene(conn, stable_id="HGNC:0")
    with pytest.raises(NotFound):
        proteins.get_protein(conn, accession="unknown")


def test_annotations_and_go_terms(conn):
    positive = validate(
        "list_annotations",
        proteins.list_annotations(conn, accession="P38398", page_size=1),
    )
    assert (
        positive["total"] == 3
        and positive["items"][0]["annotation_date"] == "2025-01-02"
    )
    negative = validate(
        "list_annotations",
        proteins.list_annotations(
            conn, accession="P38398", include_not=True, aspect="F", evidence_code="IDA"
        ),
    )
    assert [a["annotation_id"] for a in negative["items"]] == [6]
    assert (
        validate(
            "list_annotations", proteins.list_annotations(conn, accession="Q8N726")
        )["total"]
        == 0
    )
    with pytest.raises(NotFound):
        proteins.list_annotations(conn, accession="unknown")
    results = validate(
        "search_go_terms", proteins.search_go_terms(conn, q="dna", page_size=1)
    )
    assert results["total"] == 2 and results["items"][0]["go_id"] == BINDING
    result = validate(
        "search_go_terms", proteins.search_go_terms(conn, q="go:0006281", aspect="P")
    )
    assert result["items"][0]["n_proteins"] == 5
    assert (
        validate("search_go_terms", proteins.search_go_terms(conn, q="%"))["total"] == 0
    )


def test_multi_term_evidence(conn):
    two = validate(
        "find_proteins_by_go",
        proteins.find_proteins_by_go(conn, go_all=[DNA, NUCLEUS], page_size=1),
    )
    assert two["total"] == 3 and two["items"][0]["accession"] == "P38398"
    three = validate(
        "find_proteins_by_go",
        proteins.find_proteins_by_go(conn, go_all=[DNA, NUCLEUS, BINDING]),
    )
    assert [r["accession"] for r in three["items"]] == ["Q06609"]
    assert three["items"][0]["evidence_per_term"] == {
        DNA: ["IMP"],
        NUCLEUS: ["IEA"],
        BINDING: ["IDA"],
    }
    filtered = proteins.find_proteins_by_go(
        conn, go_all=[DNA, NUCLEUS, BINDING], evidence_category="experimental"
    )
    assert validate("find_proteins_by_go", filtered)["total"] == 0
    for terms in ([], [DNA], [DNA, DNA]):
        with pytest.raises(Invalid):
            proteins.find_proteins_by_go(conn, go_all=terms)


def test_stats_visibility(conn):
    assert (
        validate("get_annotation_stats", stats.get_annotation_stats(conn))["items"][-1][
            "n_annotations"
        ]
        == 9
    )
    assert (
        validate(
            "get_annotation_stats",
            stats.get_annotation_stats(conn, set_id=1, user_id=1),
        )["items"][-1]["n_annotations"]
        == 4
    )
    assert validate("get_annotation_stats", stats.get_annotation_stats(conn, set_id=3))[
        "items"
    ]
    with pytest.raises(Forbidden):
        stats.get_annotation_stats(conn, set_id=1, user_id=2)
    with pytest.raises(NotFound):
        stats.get_annotation_stats(conn, set_id=999)


@pytest.mark.parametrize("name", ["q1", "q2", "q3", "q5"])
def test_canonical_expected(conn, name):
    expectations = json.loads((EXPECTED / f"{name}.json").read_text(encoding="utf-8"))
    for case in expectations["cases"]:
        params = case["params"]
        rows = [
            dict(zip(expectations["columns"], row, strict=True)) for row in case["rows"]
        ]
        if name == "q1":
            op, result = "search_genes", genes.search_genes(conn, **params)
        elif name == "q2":
            op, result = "list_annotations", proteins.list_annotations(conn, **params)
            for row in rows:
                del row["isoform_form_id"], row["extension"]
        elif name == "q3":
            if params["go_a"] == params["go_b"]:
                with pytest.raises(Invalid):
                    proteins.find_proteins_by_go(
                        conn, go_all=[params["go_a"], params["go_b"]]
                    )
                continue
            op, result = (
                "find_proteins_by_go",
                proteins.find_proteins_by_go(
                    conn,
                    go_all=[params["go_a"], params["go_b"]],
                    evidence_category=params["evidence_category"],
                ),
            )
        else:
            op, result = (
                "get_annotation_stats",
                stats.get_annotation_stats(conn, **params, user_id=1),
            )
        assert validate(op, result)["items"] == rows
