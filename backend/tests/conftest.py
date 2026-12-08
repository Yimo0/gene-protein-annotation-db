import os
import sys
from contextlib import contextmanager
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock

import pytest
import yaml
from flask_jwt_extended import create_access_token
from werkzeug.security import generate_password_hash

from app import create_app, db
from app.repositories.errors import Conflict


@pytest.fixture
def app():
    return create_app({"TESTING": True, "DATABASE_URL": None, "JWT_SECRET_KEY": None})


@pytest.fixture
def db_app():
    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        pytest.skip("Set DATABASE_URL to run PostgreSQL integration tests.")
    app = create_app({"TESTING": True, "DATABASE_URL": dsn, "DB_POOL_MAX_SIZE": 1})
    yield app
    app.extensions["db_pool"].close()


@pytest.fixture(scope="session")
def contract():
    path = Path(__file__).resolve().parents[2] / "docs/api/openapi.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def password_hash():
    return generate_password_hash("example-password-only")


@pytest.fixture
def fake_repos(monkeypatch, contract, password_hash):
    """Stub the repositories while exercising Flask, validation, JWT and password hashing."""
    modules = {}
    events = []
    accounts = {}

    @contextmanager
    def read():
        events.append("read")
        yield "read-connection"

    @contextmanager
    def write():
        events.append("begin")
        try:
            yield "write-connection"
        except Exception:
            events.append("rollback")
            raise
        else:
            events.append("commit")

    monkeypatch.setattr(db, "connection", read)
    monkeypatch.setattr(db, "transaction", write)
    for domain in ("users", "genes", "proteins", "sets", "stats", "imports", "notes"):
        mod = ModuleType(f"app.repositories.{domain}")
        monkeypatch.setitem(sys.modules, mod.__name__, mod)
        modules[domain] = mod
    for path in contract["paths"].values():
        for op in path.values():
            domain = op["tags"][0]
            if domain not in {"auth", "system"}:
                setattr(
                    modules[domain], op["operationId"], Mock(name=op["operationId"])
                )

    def create(conn, *, username, password_hash, role):
        if any(a["username"] == username for a in accounts.values()):
            raise Conflict("Username already exists.")
        key = max(accounts, default=0) + 1
        accounts[key] = {
            "user_id": key,
            "username": username,
            "role": role,
            "password_hash": password_hash,
            "is_active": True,
        }
        return accounts[key]

    for key, role in ((7, "researcher"), (9, "maintainer")):
        accounts[key] = {
            "user_id": key,
            "username": "demo_" + role,
            "role": role,
            "password_hash": password_hash,
            "is_active": True,
        }
    users = modules["users"]
    users.create_user = Mock(side_effect=create)
    users.get_user = Mock(side_effect=lambda conn, *, user_id: accounts.get(user_id))
    users.get_user_by_username = Mock(
        side_effect=lambda conn, *, username: next(
            (a for a in accounts.values() if a["username"] == username), None
        )
    )
    return SimpleNamespace(**modules, accounts=accounts, events=events)


@pytest.fixture
def headers(app):
    def for_account(user_id=7, **kwargs):
        with app.app_context():
            token = create_access_token(identity=str(user_id), **kwargs)
        return {"Authorization": "Bearer " + token}

    return for_account
