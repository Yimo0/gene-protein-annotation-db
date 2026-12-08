"""Keep the snapshot intact and scope temporary API accounts to this run."""

import os
import secrets

import psycopg
import pytest
from psycopg.conninfo import make_conninfo
from psycopg.rows import dict_row


def pytest_configure(config):
    config.addinivalue_line(
        "markers", "consistency: compare the 2026-12-08 snapshot SQL and Flask API"
    )


@pytest.fixture(scope="module")
def snapshot_url():
    base = os.environ.get("DATABASE_URL")
    if not base:
        pytest.skip("Set DATABASE_URL to the server hosting gpdb_a1_check.")
    with psycopg.connect(make_conninfo(base, dbname="postgres")) as admin:
        if not admin.execute(
            "SELECT 1 FROM pg_database WHERE datname = 'gpdb_a1_check'"
        ).fetchone():
            pytest.skip("Optional snapshot database gpdb_a1_check does not exist.")
    return make_conninfo(base, dbname="gpdb_a1_check")


@pytest.fixture(scope="module")
def snapshot_db(snapshot_url):
    with psycopg.connect(snapshot_url, autocommit=True, row_factory=dict_row) as conn:
        sources = conn.execute("""
            SELECT source FROM etl.import_batch
            WHERE snapshot_id = '2026-12-08' AND status = 'succeeded'
        """).fetchall()
        assert sorted(row["source"] for row in sources) == [
            "gene_list",
            "go_gaf",
            "go_ontology",
            "uniprot",
        ], "Load data/snapshot/2026-12-08 into gpdb_a1_check before running T19."
        yield conn


@pytest.fixture(scope="module")
def client(snapshot_url):
    from backend.app import create_app

    app = create_app({"DATABASE_URL": snapshot_url, "TESTING": True})
    try:
        yield app.test_client()
    finally:
        app.extensions["db_pool"].close()


@pytest.fixture(scope="module")
def accounts(client, snapshot_db):
    names = []
    headers = {}
    try:
        for role in ("researcher", "maintainer"):
            username = f"t19_{role}_{secrets.token_hex(6)}"
            password = secrets.token_urlsafe(24)
            credentials = {"username": username, "password": password}
            if role == "researcher":
                response = client.post("/api/v1/auth/register", json=credentials)
                assert response.status_code == 201, response.get_json()
            else:
                result = client.application.test_cli_runner().invoke(
                    args=["create-user", "--username", username, "--role", role],
                    env={"GPDB_USER_PASSWORD": password},
                )
                assert result.exit_code == 0, result.output
            names.append(username)
            login = client.post("/api/v1/auth/login", json=credentials)
            assert login.status_code == 200, login.get_json()
            session = login.get_json()
            assert session["user"]["role"] == role
            headers[role] = {"Authorization": "Bearer " + session["token"]}
        yield headers
    finally:
        with snapshot_db.transaction():
            snapshot_db.execute(
                """
                DELETE FROM app.gene_set WHERE owner_id IN (
                    SELECT user_id FROM app.app_user WHERE username = ANY(%s)
                )
            """,
                (names,),
            )
            snapshot_db.execute(
                "DELETE FROM app.app_user WHERE username = ANY(%s)", (names,)
            )


@pytest.fixture(scope="module")
def gene_sets(client, accounts):
    headers = accounts["researcher"]
    ids = []
    for name, members in (
        ("T19 A", ["BRCA1", "BRCA2", "RAD51"]),
        ("T19 B", ["BRCA2", "RAD51", "ATM"]),
    ):
        created = client.post("/api/v1/gene-sets", headers=headers, json={"name": name})
        assert created.status_code == 201, created.get_json()
        set_id = created.get_json()["set_id"]
        added = client.post(
            f"/api/v1/gene-sets/{set_id}/members",
            headers=headers,
            json={"identifiers": members, "on_ambiguous": "skip"},
        )
        assert added.status_code == 200, added.get_json()
        assert added.get_json() == {
            "added": len(members),
            "already_present": 0,
            "ambiguous": [],
            "unmapped": [],
        }
        ids.append(set_id)
    return tuple(ids)
