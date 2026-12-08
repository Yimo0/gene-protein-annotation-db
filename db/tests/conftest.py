import os

import psycopg
import pytest
from psycopg.conninfo import make_conninfo

from db.fixtures.load_mini import load_mini
from db.migrate import MIGRATIONS, migrate

_TEST_URL = pytest.StashKey[str]()
_MINI_READY = pytest.StashKey[bool]()


@pytest.fixture(scope="session")
def database_url(request):
    # Use only the host/credentials/options supplied by the caller. Never drop their database.
    # Both test directories register this fixture. Share its owner for a combined pytest session.
    if _TEST_URL in request.session.stash:
        yield request.session.stash[_TEST_URL]
        return
    configured = os.environ["DATABASE_URL"]
    admin_url = make_conninfo(configured, dbname="postgres")
    test_url = make_conninfo(configured, dbname="gpdb_a1_test")
    with psycopg.connect(admin_url, autocommit=True) as admin:
        admin.execute(
            "SELECT pg_advisory_lock(hashtextextended('gpdb_a1_test lifecycle', 0))"
        )
        admin.execute("CREATE DATABASE gpdb_a1_test TEMPLATE template0 ENCODING 'UTF8'")
        request.session.stash[_TEST_URL] = test_url
        try:
            yield test_url
        finally:
            admin.execute("DROP DATABASE gpdb_a1_test")
            del request.session.stash[_TEST_URL]


@pytest.fixture(scope="session")
def mini_url(database_url, request):
    if _MINI_READY not in request.session.stash:
        applied = migrate(database_url)
        assert applied == [
            p.name for p in sorted(MIGRATIONS.glob("[0-9][0-9][0-9]_*.sql"))
        ]
        load_mini(database_url)
        request.session.stash[_MINI_READY] = True
    return database_url


@pytest.fixture
def db(mini_url):
    with psycopg.connect(mini_url) as connection:
        connection.execute("SET LOCAL TIME ZONE 'UTC'")
        try:
            yield connection
        finally:
            connection.rollback()
