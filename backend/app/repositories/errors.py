"""Domain errors raised by repository functions.

The HTTP layer translates repository errors into the unified error envelope
``{"error": {"code", "message", "details"}}`` using ``status`` and ``code``.
"""


class RepositoryError(Exception):
    status = 500
    code = "internal_server_error"

    def __init__(self, message: str = "", details: dict | None = None):
        super().__init__(message)
        self.message = message
        self.details = details or {}


class NotFound(RepositoryError):
    status = 404
    code = "not_found"


class Forbidden(RepositoryError):
    status = 403
    code = "forbidden"


class Conflict(RepositoryError):
    """E.g. duplicate gene-set name, stale note version (details per openapi)."""

    status = 409
    code = "conflict"


class Invalid(RepositoryError):
    """Semantically invalid input that passed request parsing."""

    status = 422
    code = "unprocessable_entity"
