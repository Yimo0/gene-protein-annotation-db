from flask_restful import Resource

from ..auth import require_role
from .common import invoke


class Genes(Resource):
    def get(self):
        return invoke("genes", "search_genes")


class Gene(Resource):
    @require_role(optional=True)
    def get(self, stable_id):
        return invoke("genes", "get_gene", stable_id=stable_id)


class Protein(Resource):
    def get(self, accession):
        return invoke("proteins", "get_protein", accession=accession)


class Annotations(Resource):
    def get(self, accession):
        return invoke("proteins", "list_annotations", accession=accession)


class GoTerms(Resource):
    def get(self):
        return invoke("proteins", "search_go_terms")


class Proteins(Resource):
    def get(self):
        return invoke("proteins", "find_proteins_by_go")


class AnnotationStats(Resource):
    @require_role(optional=True)
    def get(self):
        return invoke("stats", "get_annotation_stats")
