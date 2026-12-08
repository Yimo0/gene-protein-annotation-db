from flask import Response
from flask_restful import Resource
from werkzeug.exceptions import Unauthorized

from ..auth import current_account, require_role
from ..validation import request_inputs
from .common import download, invoke


class GeneSets(Resource):
    @require_role(optional=True)
    def get(self):
        inputs = request_inputs("list_gene_sets")
        if inputs["scope"] == "mine" and not current_account():
            raise Unauthorized("Sign in to list your own sets.")
        return invoke("sets", "list_gene_sets", inputs=inputs)

    @require_role("researcher")
    def post(self):
        inputs = request_inputs("create_gene_set")
        inputs.setdefault("description", None)
        return invoke("sets", "create_gene_set", inputs=inputs), 201


class GeneSet(Resource):
    @require_role(optional=True)
    def get(self, id):
        return invoke("sets", "get_gene_set", id=id)

    @require_role()
    def patch(self, id):
        return invoke("sets", "update_gene_set", id=id)

    @require_role()
    def delete(self, id):
        invoke("sets", "delete_gene_set", id=id)
        return Response(status=204)


class SetMembers(Resource):
    @require_role()
    def post(self, id):
        return invoke("sets", "add_gene_set_members", id=id)


class SetMember(Resource):
    @require_role()
    def delete(self, id, gene_id):
        invoke("sets", "remove_gene_set_member", id=id, gene_id=gene_id)
        return Response(status=204)


class CompareSets(Resource):
    @require_role(optional=True)
    def get(self):
        return invoke("sets", "compare_gene_sets")


class ExportSet(Resource):
    @require_role(optional=True)
    def get(self, id):
        inputs = request_inputs("export_gene_set", id=id)
        rows = invoke("sets", "export_gene_set", inputs=inputs)
        return download(
            rows,
            ("stable_id", "symbol", "accessions"),
            inputs["format"],
            f"gene-set-{inputs['id']}",
        )
