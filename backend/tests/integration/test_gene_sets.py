import csv
from io import StringIO


def test_registered_owner_resolves_compares_exports_and_shares_sets(api):
    credentials = {"username": "integration_owner", "password": "fixture-only-password"}
    account = api("register", status=201, json=credentials)
    assert account["role"] == "researcher"
    owner = api.login(**credentials)
    assert api("get_current_user", token=owner) == account
    first = api(
        "create_gene_set", status=201, token=owner, json={"name": "Repair candidates"}
    )
    a = first["set_id"]
    assert first["owner_id"] == account["user_id"] and first["is_public"] is False
    other = api("create_gene_set", status=201, token=owner, json={"name": "Comparison"})
    b = other["set_id"]
    mine = api("list_gene_sets", token=owner, query={"scope": "mine"})
    assert {row["set_id"] for row in mine["items"]} == {a, b}

    initial = api(
        "add_gene_set_members",
        id=a,
        token=owner,
        json={"identifiers": ["BRCA1", "RNF53", "BRCA1"]},
    )
    assert initial == {
        "added": 1,
        "already_present": 0,
        "unmapped": [],
        "ambiguous": [],
    }
    mixed = {"identifiers": ["RNF53", "CDKN2A", "CDKN2A", "NO_SUCH_ID", "DEMO_REPAIR"]}
    batch = api("add_gene_set_members", id=a, token=owner, json=mixed)
    assert (batch["added"], batch["already_present"], batch["unmapped"]) == (
        1,
        1,
        ["NO_SUCH_ID"],
    )
    (issue,) = batch["ambiguous"]
    assert issue["input"] == "DEMO_REPAIR"
    assert [g["symbol"] for g in issue["candidates"]] == ["BRCA1", "BRCA2"]
    retry = api("add_gene_set_members", id=a, token=owner, json=mixed)
    assert retry == {**batch, "added": 0, "already_present": 2}
    before = api("get_gene_set", id=a, token=owner)
    assert {g["symbol"] for g in before["members"]} == {"BRCA1", "CDKN2A"}
    resolved = api(
        "add_gene_set_members",
        id=a,
        token=owner,
        json={"identifiers": ["DEMO_REPAIR"], "on_ambiguous": "all"},
    )
    assert resolved == {
        "added": 1,
        "already_present": 1,
        "unmapped": [],
        "ambiguous": [issue],
    }
    assert (
        api(
            "add_gene_set_members",
            id=b,
            token=owner,
            json={"identifiers": ["BRCA2", "RAD51"]},
        )["added"]
        == 2
    )

    counts = {"a": 3, "b": 2, "intersection": 1, "union": 4, "a_only": 2, "b_only": 1}
    for op, expected in [
        ("intersection", {"BRCA2"}),
        ("union", {"BRCA1", "BRCA2", "CDKN2A", "RAD51"}),
        ("a_minus_b", {"BRCA1", "CDKN2A"}),
        ("b_minus_a", {"RAD51"}),
    ]:
        result = api("compare_gene_sets", token=owner, query={"a": a, "b": b, "op": op})
        assert result["counts"] == counts
        assert result["total"] == len(result["items"]) == len(expected)
        assert {g["symbol"] for g in result["items"]} == expected

    for fmt, delimiter, media in [
        ("tsv", "\t", "text/tab-separated-values"),
        ("csv", ",", "text/csv"),
    ]:
        text = api(
            "export_gene_set", id=a, token=owner, query={"format": fmt}, media=media
        )
        assert list(csv.reader(StringIO(text, newline=""), delimiter=delimiter)) == [
            ["stable_id", "symbol", "accessions"],
            ["HGNC:1100", "BRCA1", "P38398"],
            ["HGNC:1101", "BRCA2", "P51587"],
            ["HGNC:1787", "CDKN2A", "P42771|Q8N726"],
        ]

    visitor = api.login("bob")
    assert (
        api("get_gene_set", id=a, token=visitor, status=403)["error"]["code"]
        == "forbidden"
    )
    shared = api("update_gene_set", id=a, token=owner, json={"is_public": True})
    assert shared["is_public"] is True
    assert (
        api(
            "add_gene_set_members",
            id=a,
            token=visitor,
            status=403,
            json={"identifiers": ["ATM"]},
        )["error"]["code"]
        == "forbidden"
    )
    assert (
        api(
            "update_gene_set", id=a, token=visitor, status=403, json={"name": "Renamed"}
        )["error"]["code"]
        == "forbidden"
    )
    for reader in (visitor, None):
        visible = api("get_gene_set", id=a, token=reader)
        assert visible["name"] == first["name"] and visible["n_members"] == 3
        assert {g["symbol"] for g in visible["members"]} == {"BRCA1", "BRCA2", "CDKN2A"}

    members = api("get_gene_set", id=b, token=owner)["members"]
    rad51 = next(g["gene_id"] for g in members if g["symbol"] == "RAD51")
    api("remove_gene_set_member", id=b, gene_id=rad51, token=owner, status=204)
    remaining = api("get_gene_set", id=b, token=owner)
    assert remaining["n_members"] == 1
    assert [g["symbol"] for g in remaining["members"]] == ["BRCA2"]
    api("delete_gene_set", id=b, token=owner, status=204)
    assert (
        api("get_gene_set", id=b, token=owner, status=404)["error"]["code"]
        == "not_found"
    )
