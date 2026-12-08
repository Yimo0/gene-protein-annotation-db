import pytest
from jsonschema import Draft202012Validator


def validate(value, schema, contract):
    # Local JSON pointers must resolve from the OpenAPI document root.
    root = {"components": contract["components"], **schema}
    Draft202012Validator(
        root, format_checker=Draft202012Validator.FORMAT_CHECKER
    ).validate(value)


def test_documented_examples_match_schemas(contract):
    components = contract["components"]
    for parameter in components["parameters"].values():
        validate(parameter["example"], parameter["schema"], contract)
    messages = list(components["responses"].values())
    for path in contract["paths"].values():
        for operation in path.values():
            if "requestBody" in operation:
                messages.append(operation["requestBody"])
            messages.extend(operation["responses"].values())
    for message in messages:
        for media in message.get("content", {}).values():
            if "example" in media:
                validate(media["example"], media["schema"], contract)
            for example in media.get("examples", {}).values():
                validate(example["value"], media["schema"], contract)


@pytest.mark.parametrize("path", ["/health", "/meta"])
def test_live_responses_match_contract(db_app, contract, path):
    response = db_app.test_client().get("/api/v1" + path)
    assert response.status_code == 200
    media = contract["paths"][path]["get"]["responses"]["200"]["content"][
        "application/json"
    ]
    validate(response.json, media["schema"], contract)


def test_route_map_exactly_covers_frozen_contract(app, contract):
    import re

    mapped = {
        (re.sub(r"<(\w+)>", r"{\1}", rule.rule.removeprefix("/api/v1")), method.lower())
        for rule in app.url_map.iter_rules()
        if rule.rule.startswith("/api/v1/")
        for method in rule.methods - {"HEAD", "OPTIONS"}
    }
    expected = {
        (path, method) for path, item in contract["paths"].items() for method in item
    }
    assert mapped == expected


def _sample(media):
    if "example" in media:
        return media["example"]
    return next(iter(media["examples"].values()))["value"]


@pytest.mark.parametrize(
    "path,method",
    [
        ("/genes", "get"),
        ("/genes/{stable_id}", "get"),
        ("/go-terms", "get"),
        ("/proteins", "get"),
        ("/proteins/{accession}", "get"),
        ("/proteins/{accession}/annotations", "get"),
        ("/stats/annotations", "get"),
        ("/gene-sets", "get"),
        ("/gene-sets", "post"),
        ("/gene-sets/compare", "get"),
        ("/gene-sets/{id}", "get"),
        ("/gene-sets/{id}", "patch"),
        ("/gene-sets/{id}", "delete"),
        ("/gene-sets/{id}/members", "post"),
        ("/gene-sets/{id}/members/{gene_id}", "delete"),
        ("/gene-sets/{id}/export", "get"),
        ("/imports", "get"),
        ("/imports/{batch_id}", "get"),
        ("/imports/{batch_id}/issues", "get"),
        ("/notes", "get"),
        ("/notes", "post"),
        ("/notes/{id}", "put"),
    ],
)
def test_resource_calls_repository_and_matches_contract(
    app, contract, fake_repos, headers, path, method
):
    operation = contract["paths"][path][method]
    tag = operation["tags"][0]
    name = operation["operationId"]
    call = getattr(getattr(fake_repos, tag), name)
    url, query, arguments = path, {}, {}
    for ref in operation.get("parameters", []):
        spec = contract["components"]["parameters"][ref["$ref"].split("/")[-1]]
        field, value = spec["name"], spec["example"]
        arguments[field] = value
        if spec["in"] == "path":
            url = url.replace("{" + field + "}", str(value))
        else:
            query[field] = ",".join(value) if isinstance(value, list) else str(value)

    payload = None
    if "requestBody" in operation:
        payload = _sample(operation["requestBody"]["content"]["application/json"])
        arguments.update(payload)
    status = next(int(code) for code in operation["responses"] if code.startswith("2"))
    content = operation["responses"][str(status)].get("content", {})
    if "application/json" in content:
        call.return_value = _sample(content["application/json"])
    elif name == "export_gene_set":
        call.return_value = [
            {"stable_id": "HGNC:1100", "symbol": "BRCA1", "accessions": ["P38398"]}
        ]
    else:
        call.return_value = None
    user_id, role, auth = None, None, {}
    if operation["security"]:
        user_id, role = (
            (9, "maintainer") if tag in {"imports", "notes"} else (7, "researcher")
        )
        auth = headers(user_id)
    response = app.test_client().open(
        "/api/v1" + url,
        method=method.upper(),
        headers=auth,
        query_string=query,
        json=payload,
    )
    assert response.status_code == status, response.get_data(as_text=True)
    conn = "read-connection" if method == "get" else "write-connection"
    call.assert_called_once_with(conn, **arguments, user_id=user_id, role=role)
    if method != "get":
        assert fake_repos.events[-2:] == ["begin", "commit"]
    if status == 204:
        assert response.data == b""
    else:
        actual = response.json if response.is_json else response.get_data(as_text=True)
        media = content[response.mimetype]
        validate(actual, media["schema"], contract)
        if response.is_json:
            assert actual == call.return_value
        else:
            assert actual.splitlines() == media["example"].splitlines()
