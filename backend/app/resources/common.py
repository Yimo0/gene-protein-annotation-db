import csv
from io import StringIO

from flask import Response, request

from .. import db, repository
from ..auth import current_account
from ..validation import request_inputs


def invoke(domain, operation, *, inputs=None, **path):
    if inputs is None:
        inputs = request_inputs(operation, **path)
    account = current_account() or {}
    borrow = db.connection if request.method in {"GET", "HEAD"} else db.transaction
    with borrow() as conn:
        return repository.call(
            domain,
            operation,
            conn,
            **inputs,
            user_id=account.get("user_id"),
            role=account.get("role"),
        )


def download(rows, columns, fmt, basename):
    stream = StringIO(newline="")
    writer = csv.writer(stream, delimiter="," if fmt == "csv" else "\t")
    writer.writerow(columns)
    for row in rows:
        values = []
        for column in columns:
            value = row[column]
            if column == "accessions" and isinstance(value, (list, tuple)):
                value = "|".join(value)
            values.append(value)
        writer.writerow(values)
    mimetype = "text/csv" if fmt == "csv" else "text/tab-separated-values"
    response = Response(stream.getvalue(), mimetype=mimetype)
    response.headers.set(
        "Content-Disposition", "attachment", filename=f"{basename}.{fmt}"
    )
    return response
