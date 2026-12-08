from .errors import Conflict, Invalid


def get_user_by_username(conn, *, username):
    return conn.execute(
        """
        SELECT user_id, username, role, password_hash FROM app.app_user
        WHERE username = %s AND is_active
    """,
        (username,),
    ).fetchone()


def get_user(conn, *, user_id):
    return conn.execute(
        """
        SELECT user_id, username, role FROM app.app_user WHERE user_id = %s AND is_active
    """,
        (user_id,),
    ).fetchone()


def create_user(conn, *, username, password_hash, role="researcher"):
    if role not in {"researcher", "maintainer"}:
        raise Invalid("Unknown account role.")
    row = conn.execute(
        """
        INSERT INTO app.app_user (username, password_hash, role) VALUES (%s, %s, %s)
        ON CONFLICT (username) DO NOTHING RETURNING user_id, username, role
    """,
        (username, password_hash, role),
    ).fetchone()
    if row is None:
        raise Conflict("Username already exists.")
    return row
