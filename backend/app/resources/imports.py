from flask_restful import Resource

from ..auth import require_role
from ..validation import request_inputs
from .common import download, invoke


class Imports(Resource):
    @require_role("maintainer")
    def get(self):
        return invoke("imports", "list_imports")


class ImportBatch(Resource):
    @require_role("maintainer")
    def get(self, batch_id):
        return invoke("imports", "get_import", batch_id=batch_id)


class ImportIssues(Resource):
    @require_role("maintainer")
    def get(self, batch_id):
        inputs = request_inputs("list_import_issues", batch_id=batch_id)
        result = invoke("imports", "list_import_issues", inputs=inputs)
        if inputs["format"] == "json":
            return result
        if isinstance(result, list):
            rows = result
        else:
            rows = list(result["items"])
            if len(rows) < result["total"]:
                size = result["page_size"]
                for page in range(2, (result["total"] + size - 1) // size + 1):
                    more = invoke(
                        "imports", "list_import_issues", inputs={**inputs, "page": page}
                    )
                    rows.extend(more["items"])
        return download(
            rows,
            ("line_no", "source_id", "issue_type", "reason"),
            "tsv",
            f"import-{inputs['batch_id']}-issues",
        )
