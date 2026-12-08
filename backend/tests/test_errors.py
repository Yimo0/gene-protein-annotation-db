import pytest
from flask_restful import Resource, abort


class FailingResource(Resource):
    def get(self, status):
        if status == 500:
            raise RuntimeError("private diagnostic")
        abort(status, code="example_error", message="Example message.", details={"field": "q"})


@pytest.mark.parametrize("status", [400, 401, 403, 404, 409, 422, 500])
def test_resource_errors(app, status):
    app.extensions["rest_api"].add_resource(FailingResource, "/fail/<int:status>")
    response = app.test_client().get(f"/api/v1/fail/{status}")
    assert response.status_code == status
    assert response.is_json
    if status == 500:
        assert response.json == {"error": {
            "code": "internal_server_error", "message": "Internal server error.", "details": {}
        }}
    else:
        assert response.json == {"error": {
            "code": "example_error", "message": "Example message.", "details": {"field": "q"}
        }}
    if status == 401:
        assert response.headers["WWW-Authenticate"] == "Bearer"


def test_routing_errors_keep_http_headers(app):
    client = app.test_client()
    missing = client.get("/api/v1/missing")
    assert missing.status_code == 404
    assert missing.json["error"]["code"] == "not_found"
    wrong_method = client.post("/api/v1/health")
    assert wrong_method.status_code == 405
    assert "GET" in wrong_method.headers["Allow"]
    assert wrong_method.json["error"]["code"] == "method_not_allowed"
