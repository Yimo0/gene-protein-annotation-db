import sys
from pathlib import Path

import psycopg
import pytest
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from db.tests import conftest as database_fixtures

database_url = database_fixtures.database_url
mini_url = database_fixtures.mini_url


@pytest.fixture
def conn(mini_url):
    with psycopg.connect(mini_url, row_factory=dict_row) as connection:
        connection.execute("SET LOCAL TIME ZONE 'UTC'")
        try:
            yield connection
        finally:
            connection.rollback()
