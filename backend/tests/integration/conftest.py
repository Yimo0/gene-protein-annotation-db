"""Run Flask requests against a freshly migrated, isolated PostgreSQL database."""

import os

import psycopg
import pytest
from db.fixtures.load_mini import load_mini
from db.migrate import migrate
from jsonschema import Draft202012Validator
from psycopg.conninfo import make_conninfo
from werkzeug.http import parse_options_header

from app import create_app


@pytest.fixture(scope="session")
def integration_url():
    configured = os.environ.get("DATABASE_URL")
    if not configured:
        pytest.skip("Set DATABASE_URL to run the PostgreSQL HTTP flows.")
    admin_url = make_conninfo(configured, dbname="postgres")
    test_url = make_conninfo(configured, dbname="gpdb_b1_it")
    with psycopg.connect(admin_url, autocommit=True) as admin:
        admin.execute(
            "SELECT pg_advisory_lock(hashtextextended('gpdb_b1_it lifecycle', 0))"
        )
        # A pre-existing database belongs to someone else. Only drop one we created.
        admin.execute("CREATE DATABASE gpdb_b1_it TEMPLATE template0 ENCODING 'UTF8'")
        try:
            migrate(test_url)
            yield test_url
        finally:
            admin.execute("DROP DATABASE gpdb_b1_it")


class ContractClient:
    def __init__(self, app, contract):
        self.client = app.test_client()
        self.components = contract["components"]
        self.operations = {
            op["operationId"]: (method.upper(), path, op)
            for path, methods in contract["paths"].items()
            for method, op in methods.items()
        }

    def __call__(
        self,
        operation,
        *,
        status=200,
        token=None,
        query=None,
        json=None,
        media="application/json",
        **path_params,
    ):
        method, path, spec = self.operations[operation]
        url = "/api/v1" + path.format(**path_params)
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        response = self.client.open(
            url, method=method, query_string=query, json=json, headers=headers
        )
        assert response.status_code == status, (
            method,
            url,
            status,
            response.status,
        )
        declared = spec["responses"][str(status)]
        if "$ref" in declared:
            declared = self.components["responses"][declared["$ref"].split("/")[-1]]
        if "content" not in declared:
            assert response.data == b""
            return None

        assert response.mimetype == media, (method, url, response.content_type)
        schema = declared["content"][media]["schema"]
        value = (
            response.get_json() if response.is_json else response.get_data(as_text=True)
        )
        Draft202012Validator(
            {"components": self.components, "allOf": [schema]},
            format_checker=Draft202012Validator.FORMAT_CHECKER,
        ).validate(value)
        if media.startswith("text/"):
            assert response.mimetype_params["charset"].lower() == "utf-8"
            disposition, options = parse_options_header(
                response.headers["Content-Disposition"]
            )
            assert disposition == "attachment"
            extension = "csv" if media == "text/csv" else "tsv"
            assert options["filename"].endswith("." + extension)
        elif "Content-Disposition" in declared.get("headers", {}):
            assert "Content-Disposition" not in response.headers
        if status == 401:
            assert response.headers["WWW-Authenticate"] == "Bearer"
        return value

    def login(self, username, password="password"):
        result = self("login", json={"username": username, "password": password})
        return result["token"]


@pytest.fixture
def api(integration_url, contract):
    # Writes commit across HTTP requests. Reset between tests to keep each flow independent.
    load_mini(integration_url)
    app = create_app(
        {"TESTING": True, "DATABASE_URL": integration_url, "JWT_SECRET_KEY": None}
    )
    try:
        yield ContractClient(app, contract)
    finally:
        app.extensions["db_pool"].close()
