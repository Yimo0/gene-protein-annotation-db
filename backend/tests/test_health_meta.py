from unittest.mock import MagicMock

import pytest
from psycopg.errors import UndefinedColumn, UndefinedTable

from app.db import connection, transaction
from app.resources import meta


def test_health_queries_postgres(db_app):
    response = db_app.test_client().get("/api/v1/health")
    assert response.status_code == 200
    assert response.json == {"status": "ok", "db": "ok"}


def test_missing_database_configuration(app):
    client = app.test_client()
    health = client.get("/api/v1/health")
    assert health.status_code == 503
    assert health.json == {"status": "error", "db": "unavailable"}
    meta_response = client.get("/api/v1/meta")
    assert meta_response.status_code == 503
    assert meta_response.json["error"]["code"] == "service_unavailable"


@pytest.mark.parametrize("error,status", [(UndefinedTable, 200), (UndefinedColumn, 500)])
def test_meta_only_ignores_missing_table(app, monkeypatch, error, status):
    borrow = MagicMock()
    borrow.return_value.__enter__.return_value.execute.side_effect = error("test")
    monkeypatch.setattr(meta, "connection", borrow)
    response = app.test_client().get("/api/v1/meta")
    assert response.status_code == status
    if status == 200:
        assert response.json == []
    else:
        assert response.json["error"]["code"] == "internal_server_error"


def test_transactions_commit_or_roll_back(db_app):
    with db_app.app_context():
        with connection() as conn:
            conn.execute("CREATE TEMP TABLE transaction_test (n integer)")
        with transaction() as conn:
            conn.execute("INSERT INTO transaction_test VALUES (%s)", (1,))
        with pytest.raises(ValueError), transaction() as conn:
            conn.execute("INSERT INTO transaction_test VALUES (%s)", (2,))
            raise ValueError("cancel the second write")
        with connection() as conn:
            assert conn.execute("SELECT n FROM transaction_test").fetchall() == [{"n": 1}]
