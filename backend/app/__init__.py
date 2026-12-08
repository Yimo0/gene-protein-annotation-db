from datetime import date

from flask import Flask, current_app
from flask.json.provider import DefaultJSONProvider

from .auth import CurrentUser, Login, Register, init_auth
from .config import load_config
from .db import init_db
from .errors import JsonApi, error_response
from .resources.catalog import (
    Annotations,
    AnnotationStats,
    Gene,
    Genes,
    GoTerms,
    Protein,
    Proteins,
)
from .resources.health import Health
from .resources.imports import ImportBatch, ImportIssues, Imports
from .resources.meta import Meta
from .resources.notes import Note, Notes
from .resources.sets import (
    CompareSets,
    ExportSet,
    GeneSet,
    GeneSets,
    SetMember,
    SetMembers,
)


class ApiJSONProvider(DefaultJSONProvider):
    @staticmethod
    def default(value):
        if isinstance(value, date):
            return value.isoformat()  # Includes tz-aware datetime from PostgreSQL.
        return DefaultJSONProvider.default(value)


def create_app(config_overrides=None):
    app = Flask(__name__)
    app.config.from_mapping(load_config())
    if config_overrides:
        app.config.update(config_overrides)
    app.json = ApiJSONProvider(app)
    init_auth(app)
    init_db(app)
    app.register_error_handler(Exception, error_response)

    api = JsonApi(app, prefix="/api/v1")

    @api.representation("application/json")
    def json_response(data, code, headers=None):
        response = current_app.json.response(data)
        response.status_code = code
        response.headers.extend(headers or {})
        return response

    api.add_resource(Login, "/auth/login")
    api.add_resource(Register, "/auth/register")
    api.add_resource(CurrentUser, "/auth/me")
    api.add_resource(Genes, "/genes")
    api.add_resource(Gene, "/genes/<stable_id>")
    api.add_resource(Protein, "/proteins/<accession>")
    api.add_resource(Annotations, "/proteins/<accession>/annotations")
    api.add_resource(GoTerms, "/go-terms")
    api.add_resource(Proteins, "/proteins")
    api.add_resource(AnnotationStats, "/stats/annotations")
    api.add_resource(GeneSets, "/gene-sets")
    api.add_resource(GeneSet, "/gene-sets/<id>")
    api.add_resource(SetMembers, "/gene-sets/<id>/members")
    api.add_resource(SetMember, "/gene-sets/<id>/members/<gene_id>")
    api.add_resource(CompareSets, "/gene-sets/compare")
    api.add_resource(ExportSet, "/gene-sets/<id>/export")
    api.add_resource(Imports, "/imports")
    api.add_resource(ImportBatch, "/imports/<batch_id>")
    api.add_resource(ImportIssues, "/imports/<batch_id>/issues")
    api.add_resource(Notes, "/notes")
    api.add_resource(Note, "/notes/<id>")
    api.add_resource(Health, "/health")
    api.add_resource(Meta, "/meta")
    app.extensions["rest_api"] = api
    return app
