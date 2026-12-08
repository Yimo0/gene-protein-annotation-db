from flask_restful import Resource
from psycopg.errors import InvalidSchemaName, UndefinedTable

from ..db import connection


class Meta(Resource):
    def get(self):
        try:
            with connection() as conn:
                rows = conn.execute("""
                    SELECT DISTINCT ON (source)
                           source, source_version, snapshot_id, batch_id
                    FROM etl.import_batch
                    WHERE status = 'succeeded'
                    ORDER BY source, finished_at DESC NULLS LAST, batch_id DESC
                """).fetchall()
        except (UndefinedTable, InvalidSchemaName):
            # Source versions are empty until the import tables exist.
            return []
        return rows
