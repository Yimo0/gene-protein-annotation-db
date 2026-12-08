from contextlib import contextmanager
from weakref import finalize

from flask import current_app
from psycopg import OperationalError
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from werkzeug.exceptions import ServiceUnavailable


def init_db(app):
    dsn = app.config["DATABASE_URL"]
    pool = None
    if dsn:
        pool = ConnectionPool(
            dsn,
            min_size=0,
            max_size=app.config["DB_POOL_MAX_SIZE"],
            timeout=app.config["DB_POOL_TIMEOUT"],
            kwargs={"row_factory": dict_row, "autocommit": True},
            open=False,
        )
        finalize(app, pool.close)
    app.extensions["db_pool"] = pool


@contextmanager
def connection():
    """Borrow a dict-row connection. Standalone statements use autocommit."""
    pool = current_app.extensions["db_pool"]
    if pool is None:
        raise ServiceUnavailable("Database is not configured.")
    # Open on first use in the serving process (including Gunicorn workers).
    pool.open()
    try:
        with pool.connection() as conn:
            yield conn
    except OperationalError as exc:
        # Pool timeouts and socket failures have no SQLSTATE. Preserve other
        # SQL errors (e.g. serialization failures) for the repository caller.
        state = exc.sqlstate
        if state and not (state.startswith("08") or state in {"57P01", "57P02", "57P03"}):
            raise
        raise ServiceUnavailable("Database connection unavailable.") from exc


@contextmanager
def transaction():
    """Commit on success and roll back the entire unit on an exception."""
    with connection() as conn, conn.transaction():
        yield conn
