from http import HTTPStatus

from flask import current_app, jsonify
from flask_restful import Api
from werkzeug.exceptions import HTTPException

from .repositories.errors import Conflict, RepositoryError


class JsonApi(Api):
    def error_router(self, original_handler, error):
        # Give Flask (including registered extension handlers) the same error
        # path for both RESTful resources and unmatched URLs.
        return original_handler(error)


def error_response(error):
    if isinstance(error, RepositoryError):
        status, code, details = error.status, error.code, error.details
        if isinstance(error, Conflict) and {"current_version", "current"} <= details.keys():
            code = "version_conflict"
        message = error.message or HTTPStatus(status).phrase
        response = current_app.response_class(status=status)
    elif isinstance(error, HTTPException):
        status = error.code
        data = getattr(error, "data", {}) or {}
        code = data.get("code", HTTPStatus(status).name.lower())
        message = data.get("message", error.description)
        details = data.get("details", {})
        if isinstance(message, dict):  # Flask-RESTful reqparse field errors
            details = {"fields": message}
            message = error.description
        response = error.get_response()
    else:
        current_app.log_exception((type(error), error, error.__traceback__))
        status, code, message, details = (
            500, "internal_server_error", "Internal server error.", {}
        )
        response = current_app.response_class(status=status)

    payload = jsonify(error={"code": code, "message": message, "details": details})
    response.set_data(payload.get_data())
    response.content_type = payload.content_type
    if status == 401:
        response.headers.setdefault("WWW-Authenticate", "Bearer")
    return response
