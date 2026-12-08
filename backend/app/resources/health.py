from flask_restful import Resource
from psycopg import OperationalError
from werkzeug.exceptions import ServiceUnavailable

from ..db import connection


class Health(Resource):
    def get(self):
        try:
            with connection() as conn:
                conn.execute("SELECT 1").fetchone()
        except (OperationalError, ServiceUnavailable):
            return {"status": "error", "db": "unavailable"}, 503
        return {"status": "ok", "db": "ok"}
