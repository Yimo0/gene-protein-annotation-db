import os
import secrets
from functools import wraps

import click
from flask import request
from flask_jwt_extended import (
    JWTManager,
    create_access_token,
    get_current_user,
    verify_jwt_in_request,
)
from flask_restful import Resource
from werkzeug.exceptions import Forbidden, Unauthorized
from werkzeug.security import check_password_hash, generate_password_hash

from . import db, repository
from .errors import error_response
from .repositories.errors import RepositoryError
from .validation import request_inputs


def _public_user(user):
    return {key: user[key] for key in ("user_id", "username", "role")}


def _create_user(username, password, role):
    hashed = generate_password_hash(password)
    with db.transaction() as conn:
        user = repository.call(
            "users",
            "create_user",
            conn,
            username=username,
            password_hash=hashed,
            role=role,
        )
    return _public_user(user)


def current_account():
    return request.environ.get("gpdb.account")


def require_role(*roles, optional=False):
    def decorate(method):
        @wraps(method)
        def protected(*args, **kwargs):
            verify_jwt_in_request(
                optional=optional and "Authorization" not in request.headers
            )
            account = get_current_user()
            request.environ["gpdb.account"] = account
            if roles and (not account or account["role"] not in roles):
                raise Forbidden("This account does not have the required role.")
            return method(*args, **kwargs)

        return protected

    return decorate


def init_auth(app):
    if not (app.config["JWT_SECRET_KEY"] or "").strip():
        if not app.testing:
            raise RuntimeError(
                "JWT_SECRET_KEY must be set before starting the application."
            )
        app.config["JWT_SECRET_KEY"] = secrets.token_hex(32)
    app.config["JWT_TOKEN_LOCATION"] = ["headers"]
    jwt = JWTManager(app)

    @jwt.user_lookup_loader
    def lookup_user(_header, token):
        identity = token["sub"]
        if (
            not isinstance(identity, str)
            or not identity.isascii()
            or not identity.isdecimal()
        ):
            return None
        if len(identity) > 19 or not 0 < int(identity) < 2**63:
            return None
        with db.connection() as conn:
            user = repository.call("users", "get_user", conn, user_id=int(identity))
        if user and user.get("is_active", True):
            return _public_user(user)
        return None

    def reject(*_args):
        return error_response(Unauthorized("A valid access token is required."))

    jwt.unauthorized_loader(reject)
    jwt.invalid_token_loader(reject)
    jwt.expired_token_loader(reject)
    jwt.revoked_token_loader(reject)
    jwt.needs_fresh_token_loader(reject)
    jwt.user_lookup_error_loader(reject)
    jwt.token_verification_failed_loader(reject)

    @app.cli.command("create-user")
    @click.option("--username", required=True)
    @click.option(
        "--role", type=click.Choice(["researcher", "maintainer"]), required=True
    )
    def create_user_command(username, role):
        """Create a local account using a hidden prompt or GPDB_USER_PASSWORD."""
        password = os.getenv("GPDB_USER_PASSWORD")
        if password is None:
            password = click.prompt(
                "Password", hide_input=True, confirmation_prompt=True
            )
        if not username or not password:
            raise click.ClickException("Username and password must be nonempty.")
        try:
            user = _create_user(username, password, role)
        except RepositoryError as exc:
            raise click.ClickException(exc.message) from exc
        click.echo(f"Created {user['role']} {user['username']} (ID {user['user_id']}).")


class Login(Resource):
    def post(self):
        data = request_inputs("login")
        with db.connection() as conn:
            user = repository.call(
                "users", "get_user_by_username", conn, username=data["username"]
            )
        if (
            not user
            or not user.get("is_active", True)
            or not check_password_hash(user["password_hash"], data["password"])
        ):
            raise Unauthorized("Invalid username or password.")
        return {
            "token": create_access_token(identity=str(user["user_id"])),
            "user": _public_user(user),
        }


class Register(Resource):
    def post(self):
        return _create_user(**request_inputs("register"), role="researcher"), 201


class CurrentUser(Resource):
    @require_role()
    def get(self):
        return current_account()
