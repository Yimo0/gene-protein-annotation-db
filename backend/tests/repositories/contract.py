"""Validate the actual operation response, following local refs through OpenAPI 3.1."""

import csv
from io import StringIO
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator

SPEC = yaml.safe_load(
    (Path(__file__).resolve().parents[3] / "docs/api/openapi.yaml").read_text(
        encoding="utf-8"
    )
)
OPERATIONS = {
    op["operationId"]: op
    for methods in SPEC["paths"].values()
    for op in methods.values()
}


def resolve(schema):
    while "$ref" in schema:
        node = SPEC
        for part in schema["$ref"].removeprefix("#/").split("/"):
            node = node[part]
        schema = node
    return schema


def fields(schema):
    schema = resolve(schema)
    properties = dict(schema.get("properties", {}))
    for part in schema.get("allOf", []):
        for key, child in fields(part).items():
            if key in properties:
                properties[key] = {"allOf": [properties[key], child]}
            else:
                properties[key] = child
    return properties


def exact_fields(value, schema):
    schema = resolve(schema)
    if isinstance(value, dict):
        properties = fields(schema)
        if properties:
            assert set(value) == set(properties)
            for key, child in properties.items():
                exact_fields(value[key], child)
        elif isinstance(schema.get("additionalProperties"), dict):
            for item in value.values():
                exact_fields(item, schema["additionalProperties"])
    elif isinstance(value, list):
        for item in value:
            exact_fields(item, schema["items"])


def validate(
    operation, value, *, status=None, media="application/json", component=None
):
    responses = OPERATIONS[operation]["responses"]
    status = status or next(k for k in responses if k.startswith("2"))
    response = resolve(responses[status])
    if "content" not in response:
        assert value is None and status == "204"
        return value
    schema = response["content"][media]["schema"]
    if component:
        schema = resolve(schema)["properties"][component]
    rooted = {"components": SPEC["components"], "allOf": [schema]}
    Draft202012Validator(
        rooted, format_checker=Draft202012Validator.FORMAT_CHECKER
    ).validate(value)
    exact_fields(value, schema)
    return value


def as_delimited(rows, columns, delimiter):
    stream = StringIO()
    writer = csv.DictWriter(stream, columns, delimiter=delimiter, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue()
