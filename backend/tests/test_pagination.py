import pytest
from flask import request
from flask_restful import Resource

from app.pagination import parse_pagination


class Page(Resource):
    def get(self):
        page = parse_pagination(request.args)
        return page.envelope([page.offset], 208)


@pytest.fixture
def client(app):
    app.extensions["rest_api"].add_resource(Page, "/page")
    return app.test_client()


@pytest.mark.parametrize("query,page,size,offset", [
    ("", 1, 50, 0), ("?page=3&page_size=100", 3, 100, 200),
    ("?page=2&page_size=1", 2, 1, 1),
])
def test_page_envelope(client, query, page, size, offset):
    response = client.get("/api/v1/page" + query)
    assert response.status_code == 200
    assert response.json == {"items": [offset], "page": page, "page_size": size, "total": 208}


@pytest.mark.parametrize("query,field", [
    ("page=0", "page"), ("page=-1", "page"), ("page=", "page"),
    ("page=2.5", "page"), ("page_size=101", "page_size"),
    ("page_size=0", "page_size"), ("page_size=x", "page_size"),
    ("page=1&page=2", "page"),
])
def test_invalid_pagination(client, query, field):
    response = client.get("/api/v1/page?" + query)
    assert response.status_code == 400
    assert response.json["error"]["code"] == "invalid_pagination"
    assert response.json["error"]["details"] == {"field": field}
