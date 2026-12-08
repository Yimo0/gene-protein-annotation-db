import json
from datetime import date
from pathlib import Path

import pytest

QUERIES = Path(__file__).resolve().parents[1] / "queries"


def query_cases():
    for path in sorted((QUERIES / "expected").glob("q*.json")):
        expected = json.loads(path.read_text(encoding="utf-8"))
        names = ["q3", "q3_intersect"] if path.stem == "q3" else [path.stem]
        for name in names:
            statement = (QUERIES / f"{name}.sql").read_text(encoding="utf-8")
            for case in expected["cases"]:
                yield pytest.param(
                    statement, expected["columns"], case, id=f"{name}-{case['id']}"
                )


@pytest.mark.parametrize("statement,columns,case", list(query_cases()))
def test_query(db, statement, columns, case):
    cursor = db.execute(statement, case["params"])
    assert [column.name for column in cursor.description] == columns
    rows = [
        [v.isoformat() if isinstance(v, date) else v for v in row] for row in cursor
    ]
    assert rows == case["rows"]
