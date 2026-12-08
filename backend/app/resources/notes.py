from flask_restful import Resource

from ..auth import require_role
from .common import invoke


class Notes(Resource):
    def get(self):
        return invoke("notes", "list_notes")

    @require_role("maintainer")
    def post(self):
        return invoke("notes", "create_note"), 201


class Note(Resource):
    @require_role("maintainer")
    def put(self, id):
        return invoke("notes", "update_note", id=id)
