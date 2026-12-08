import csv
from datetime import UTC, date, datetime
from io import StringIO

import pytest
from jsonschema import Draft202012Validator

from app.repositories.errors import Conflict, Forbidden, Invalid, NotFound


@pytest.mark.parametrize(
    "path",
    [
        "/genes",
        "/genes?q=",
        "/genes?q=a&q=b",
        "/genes?q=BRCA1&page_size=101",
        "/proteins?go_all=GO:0006281",
        "/proteins?go_all=GO:0006281,GO:0006281",
        "/proteins?go_all=GO:0006281,GO:0005634,GO:0000724",
        "/proteins?go_all=GO:0006281,invalid",
        "/go-terms?q=DNA&aspect=X",
        "/proteins/P38398/annotations?include_not=maybe",
        "/stats/annotations?group_by=bad",
        "/stats/annotations?set_id=0",
        "/gene-sets/compare?a=2",
        "/gene-sets/0",
        "/gene-sets/9223372036854775808",
        "/gene-sets/1/export?format=xlsx",
        "/notes?target_type=protein",
        "/imports/1/issues?format=csv",
    ],
)
def test_invalid_query_never_enters_business_logic(app, fake_repos, headers, path):
    response = app.test_client().get("/api/v1" + path, headers=headers(9))
    assert response.status_code == 400 and response.is_json
    assert response.json["error"]["details"]["field"]
    assert "begin" not in fake_repos.events


@pytest.mark.parametrize(
    "method,path,payload,account",
    [
        ("post", "/gene-sets", {"name": "x" * 101}, 7),
        ("post", "/gene-sets", {"name": "repair", "owner_id": 12}, 7),
        ("post", "/gene-sets", {"name": "repair", "is_public": "false"}, 7),
        ("patch", "/gene-sets/1", {}, 7),
        ("post", "/gene-sets/1/members", {"identifiers": []}, 7),
        ("post", "/gene-sets/1/members", {"identifiers": ["x"] * 501}, 7),
        ("post", "/gene-sets/1/members", {"identifiers": [1]}, 7),
        (
            "post",
            "/gene-sets/1/members",
            {"identifiers": ["BRCA1"], "on_ambiguous": "first"},
            7,
        ),
        (
            "post",
            "/notes",
            {"target_type": "gene", "target_id": True, "body": "text"},
            9,
        ),
        ("put", "/notes/2", {"body": "text", "version": 0}, 9),
        ("post", "/auth/register", ["not", "an", "object"], 7),
    ],
)
def test_invalid_json_fields(app, fake_repos, headers, method, path, payload, account):
    response = app.test_client().open(
        "/api/v1" + path, method=method.upper(), json=payload, headers=headers(account)
    )
    assert (
        response.status_code == 422
        and response.json["error"]["code"] == "unprocessable_entity"
    )
    assert "begin" not in fake_repos.events


def test_default_inputs_and_patch_presence(app, fake_repos, headers):
    client = app.test_client()
    fake_repos.genes.search_genes.return_value = {}
    assert client.get("/api/v1/genes?q=BRCA1").status_code == 200
    fake_repos.genes.search_genes.assert_called_once_with(
        "read-connection",
        q="BRCA1",
        match="exact",
        page=1,
        page_size=50,
        user_id=None,
        role=None,
    )
    auth = headers()
    fake_repos.sets.update_gene_set.return_value = {}
    assert (
        client.patch(
            "/api/v1/gene-sets/1", json={"description": None}, headers=auth
        ).status_code
        == 200
    )
    fake_repos.sets.update_gene_set.assert_called_once_with(
        "write-connection", id=1, description=None, user_id=7, role="researcher"
    )
    fake_repos.sets.add_gene_set_members.return_value = {}
    items = ["BRCA1"] * 500
    assert (
        client.post(
            "/api/v1/gene-sets/1/members", json={"identifiers": items}, headers=auth
        ).status_code
        == 200
    )
    fake_repos.sets.add_gene_set_members.assert_called_once_with(
        "write-connection",
        id=1,
        identifiers=items,
        on_ambiguous="skip",
        user_id=7,
        role="researcher",
    )
    assert client.get("/api/v1/gene-sets?scope=mine").status_code == 401
    fake_repos.sets.list_gene_sets.assert_not_called()


@pytest.mark.parametrize(
    "data,content_type", [("{", "application/json"), ("{}", "text/plain")]
)
def test_malformed_body_returns_400(app, fake_repos, data, content_type):
    response = app.test_client().post(
        "/api/v1/auth/login", data=data, content_type=content_type
    )
    assert response.status_code == 400 and response.is_json


def test_repository_failures_and_optimistic_conflict(
    app, fake_repos, headers, contract
):
    client = app.test_client()
    fake_repos.genes.get_gene.side_effect = NotFound("Gene does not exist.")
    response = client.get("/api/v1/genes/HGNC:1100")
    assert response.status_code == 404 and response.json["error"]["code"] == "not_found"
    fake_repos.sets.delete_gene_set.side_effect = Forbidden(
        "Only the owner can delete this set."
    )
    response = client.delete("/api/v1/gene-sets/4", headers=headers())
    assert response.status_code == 403 and fake_repos.events[-1] == "rollback"
    fake_repos.sets.add_gene_set_members.side_effect = Invalid(
        "Invalid mapping.", {"field": "identifiers"}
    )
    response = client.post(
        "/api/v1/gene-sets/4/members", json={"identifiers": ["x"]}, headers=headers()
    )
    assert response.status_code == 422 and response.json["error"]["details"] == {
        "field": "identifiers"
    }
    media = contract["components"]["responses"]["VersionConflict"]["content"][
        "application/json"
    ]
    expected = media["example"]["error"]
    fake_repos.notes.update_note.side_effect = Conflict(
        expected["message"], expected["details"]
    )
    response = client.put(
        "/api/v1/notes/5", headers=headers(9), json={"body": "revision", "version": 2}
    )
    assert response.status_code == 409 and response.json["error"] == expected
    assert fake_repos.events[-1] == "rollback"
    Draft202012Validator(
        {"components": contract["components"], **media["schema"]}
    ).validate(response.json)


def test_dates_use_iso_format(app, fake_repos, headers):
    moment = datetime(2026, 12, 8, 2, 30, tzinfo=UTC)
    fake_repos.imports.get_import.return_value = {
        "started_at": moment,
        "finished_at": None,
    }
    batch = app.test_client().get("/api/v1/imports/42", headers=headers(9))
    assert batch.json == {
        "started_at": "2026-12-08T02:30:00+00:00",
        "finished_at": None,
    }
    fake_repos.proteins.list_annotations.return_value = {
        "items": [{"annotation_date": date(2026, 12, 8)}]
    }
    result = app.test_client().get("/api/v1/proteins/P38398/annotations")
    assert result.json["items"][0]["annotation_date"] == "2026-12-08"


def test_optional_identity_is_scoped_to_each_request(app, fake_repos, headers):
    lookup = fake_repos.genes.get_gene
    lookup.return_value = {}
    with app.app_context():
        client = app.test_client()
        assert (
            client.get("/api/v1/genes/HGNC:1100", headers=headers()).status_code == 200
        )
        assert lookup.call_args.kwargs["user_id"] == 7
        assert client.get("/api/v1/genes/HGNC:1100").status_code == 200
        assert lookup.call_args.kwargs == {
            "stable_id": "HGNC:1100",
            "user_id": None,
            "role": None,
        }


def test_validation_identifies_the_parameter_and_array_entry(app, fake_repos):
    response = app.test_client().get("/api/v1/proteins?go_all=GO:0006281,invalid")
    assert response.status_code == 400
    assert response.json["error"]["details"] == {"field": "go_all.1"}


@pytest.mark.parametrize("fmt,delimiter", [("csv", ","), ("tsv", "\t")])
def test_gene_set_download_quotes_fields(app, fake_repos, fmt, delimiter):
    symbol = 'BRCA,"演示"\nline\t2'
    fake_repos.sets.export_gene_set.return_value = [
        {"stable_id": "HGNC:1100", "symbol": symbol, "accessions": ["P38398", "P51587"]}
    ]
    response = app.test_client().get(f"/api/v1/gene-sets/12/export?format={fmt}")
    assert response.status_code == 200 and response.headers[
        "Content-Disposition"
    ].endswith(f"gene-set-12.{fmt}")
    rows = list(
        csv.reader(
            StringIO(response.get_data(as_text=True), newline=""), delimiter=delimiter
        )
    )
    assert rows == [
        ["stable_id", "symbol", "accessions"],
        ["HGNC:1100", symbol, "P38398|P51587"],
    ]


@pytest.mark.parametrize("paged", [False, True])
def test_tsv_issues_download_complete_filtered_set(app, fake_repos, headers, paged):
    rows = [
        {
            "line_no": n,
            "source_id": f"ID{n}",
            "issue_type": "unmapped",
            "reason": "no match",
        }
        for n in range(1, 104)
    ]
    operation = fake_repos.imports.list_import_issues
    if paged:
        operation.side_effect = [
            {"items": rows[:100], "page": 1, "page_size": 100, "total": 103},
            {"items": rows[100:], "page": 2, "page_size": 100, "total": 103},
        ]
    else:
        operation.return_value = rows
    response = app.test_client().get(
        "/api/v1/imports/42/issues?format=tsv&type=unmapped&page=99&page_size=1",
        headers=headers(9),
    )
    assert (
        response.status_code == 200 and response.mimetype == "text/tab-separated-values"
    )
    assert response.headers["Content-Disposition"].endswith("import-42-issues.tsv")
    assert (
        len(
            list(
                csv.DictReader(
                    StringIO(response.get_data(as_text=True)), delimiter="\t"
                )
            )
        )
        == 103
    )
    for page, call in enumerate(operation.call_args_list, 1):
        assert call.kwargs == {
            "batch_id": 42,
            "type": "unmapped",
            "format": "tsv",
            "page": page,
            "page_size": 100,
            "user_id": 9,
            "role": "maintainer",
        }
