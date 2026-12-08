from datetime import timedelta

import pytest
from jsonschema import Draft202012Validator
from werkzeug.security import check_password_hash

from app import create_app


def assert_auth_schema(contract, path, status, value):
    content = contract["paths"][path]["get" if path.endswith("/me") else "post"][
        "responses"
    ][str(status)]["content"]
    schema = {
        "components": contract["components"],
        **content["application/json"]["schema"],
    }
    Draft202012Validator(schema).validate(value)


def test_register_login_and_me(app, fake_repos, contract):
    client = app.test_client()
    credentials = {"username": "new_researcher", "password": "testing registration"}
    created = client.post("/api/v1/auth/register", json=credentials)
    assert created.status_code == 201
    assert_auth_schema(contract, "/auth/register", 201, created.json)
    assert created.json == {
        "user_id": 10,
        "username": "new_researcher",
        "role": "researcher",
    }
    hashed = fake_repos.accounts[10]["password_hash"]
    assert hashed != credentials["password"] and check_password_hash(
        hashed, credentials["password"]
    )
    assert fake_repos.events == ["begin", "commit"]
    login = client.post("/api/v1/auth/login", json=credentials)
    assert login.status_code == 200
    assert_auth_schema(contract, "/auth/login", 200, login.json)
    auth = {"Authorization": "Bearer " + login.json["token"]}
    me = client.get("/api/v1/auth/me", headers=auth)
    assert me.status_code == 200 and me.json == created.json == login.json["user"]
    assert_auth_schema(contract, "/auth/me", 200, me.json)
    fake_repos.accounts[10]["is_active"] = False
    assert client.get("/api/v1/auth/me", headers=auth).status_code == 401
    assert client.post("/api/v1/auth/login", json=credentials).status_code == 401


def test_registration_rejects_role_and_duplicate(app, fake_repos):
    client = app.test_client()
    credentials = {"username": "demo_researcher", "password": "testing"}
    extra = client.post(
        "/api/v1/auth/register", json={**credentials, "role": "maintainer"}
    )
    assert extra.status_code == 422 and fake_repos.events == []
    assert extra.json["error"]["details"] == {"field": "role"}
    duplicate = client.post("/api/v1/auth/register", json=credentials)
    assert (
        duplicate.status_code == 409 and duplicate.json["error"]["code"] == "conflict"
    )
    assert fake_repos.events[-1] == "rollback"


@pytest.mark.parametrize("username", ["demo_researcher", "missing"])
def test_invalid_credentials(app, fake_repos, username):
    response = app.test_client().post(
        "/api/v1/auth/login", json={"username": username, "password": "wrong"}
    )
    assert response.status_code == 401
    assert response.json["error"]["message"] == "Invalid username or password."
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_missing_or_invalid_tokens_and_current_role(app, fake_repos, headers):
    client = app.test_client()
    attempts = [
        {},
        {"Authorization": "Bearer invalid"},
        {"Authorization": "Basic bad"},
        headers(7, expires_delta=timedelta(seconds=-1)),
        headers(1000),
    ]
    for auth in attempts:
        response = client.get("/api/v1/auth/me", headers=auth)
        assert response.status_code == 401
        assert response.json["error"]["code"] == "unauthorized"
        assert response.headers["WWW-Authenticate"] == "Bearer"
    assert client.get("/api/v1/genes/HGNC:1100", headers=attempts[2]).status_code == 401
    forged_role = headers(7, additional_claims={"role": "maintainer"})
    denied = client.get("/api/v1/imports", headers=forged_role)
    assert denied.status_code == 403 and denied.json["error"]["code"] == "forbidden"
    fake_repos.imports.list_imports.assert_not_called()
    fake_repos.accounts[7]["role"] = "maintainer"
    fake_repos.imports.list_imports.return_value = {
        "page": 1,
        "page_size": 50,
        "items": [],
        "total": 0,
    }
    assert client.get("/api/v1/imports", headers=forged_role).status_code == 200


def test_startup_requires_key_outside_tests():
    with pytest.raises(RuntimeError, match="JWT_SECRET_KEY"):
        create_app({"TESTING": False, "JWT_SECRET_KEY": "", "DATABASE_URL": None})


def test_cli_env_and_hidden_prompt(app, fake_repos, monkeypatch):
    cli = app.test_cli_runner()
    args = ["create-user", "--username", "curator", "--role", "maintainer"]
    monkeypatch.setenv("GPDB_USER_PASSWORD", "env-password-only")
    result = cli.invoke(args=args)
    assert result.exit_code == 0 and "env-password-only" not in result.output
    assert fake_repos.accounts[10]["role"] == "maintainer"
    assert check_password_hash(
        fake_repos.accounts[10]["password_hash"], "env-password-only"
    )
    assert cli.invoke(args=args).exit_code != 0
    monkeypatch.delenv("GPDB_USER_PASSWORD")
    result = cli.invoke(
        args=["create-user", "--username", "second", "--role", "researcher"],
        input="hidden-input\nhidden-input\n",
    )
    assert result.exit_code == 0 and "hidden-input" not in result.output
    assert check_password_hash(fake_repos.accounts[11]["password_hash"], "hidden-input")
    assert "--password" not in cli.invoke(args=["create-user", "--help"]).output
