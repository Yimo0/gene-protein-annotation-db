from functools import cache
from pathlib import Path

import yaml
from flask import request
from flask_restful import abort
from jsonschema import Draft202012Validator, FormatChecker

from .pagination import Pagination, parse_pagination

CONTRACT = Path(__file__).resolve().parents[2] / "docs/api/openapi.yaml"
FORMATS = FormatChecker()


@FORMATS.checks("int64")
def _fits_bigint(value):
    return not isinstance(value, (float, int)) or -(2**63) <= value < 2**63


@cache
def _operations():
    document = yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))
    components = document["components"]

    def rules(schema):
        if "$ref" in schema:
            schema = components["schemas"][schema["$ref"].split("/")[-1]]
        return Draft202012Validator(
            {"components": components, **schema}, format_checker=FORMATS
        )

    parameters = {}
    for key, parameter in components["parameters"].items():
        parameters[key] = (parameter, rules(parameter["schema"]))

    operations = {}
    for methods in document["paths"].values():
        for op in methods.values():
            params = [
                parameters[p["$ref"].split("/")[-1]] for p in op.get("parameters", [])
            ]
            body = op.get("requestBody")
            validator = (
                rules(body["content"]["application/json"]["schema"]) if body else None
            )
            operations[op["operationId"]] = (params, validator)
    return operations


def _invalid(status, field, reason):
    abort(status, message=f"Invalid {field} ({reason}).", details={"field": field})


def _validate(value, validator, field, status):
    error = next(validator.iter_errors(value), None)
    if error is None:
        return
    path = [] if field == "body" else [field]
    path.extend(str(part) for part in error.absolute_path)
    if error.validator == "required":
        path.append(
            next(key for key in error.validator_value if key not in error.instance)
        )
        reason = "required field is missing"
    elif error.validator == "additionalProperties":
        path.append(
            next(key for key in error.instance if key not in error.schema["properties"])
        )
        reason = "unexpected field"
    else:
        # Report the rule without echoing credentials or a large list of identifiers.
        reason = f"expected {error.validator} {error.validator_value}"
    _invalid(status, ".".join(path) or field, reason)


def _parameter(raw, validator, field):
    kind = validator.schema["type"]
    if kind == "integer":
        if not raw.isascii() or not raw.isdecimal():
            _invalid(400, field, "expected an integer")
        try:
            raw = int(raw)
        except ValueError:
            _invalid(400, field, "integer too large")
    elif kind == "boolean":
        if raw.lower() not in ("true", "false"):
            _invalid(400, field, "expected true or false")
        raw = raw.lower() == "true"
    elif kind == "array":
        raw = [part.strip() for part in raw.split(",")]
    _validate(raw, validator, field, 400)
    return raw


def request_inputs(operation, **path):
    """Return only contract-declared keywords, with query types and defaults applied."""
    parameters, body = _operations()[operation]
    result = {}
    for parameter, validator in parameters:
        name = parameter["name"]
        if name == "page":
            # A TSV issues download selects the whole batch regardless of the URL's page.
            if (
                operation == "list_import_issues"
                and request.args.get("format") == "tsv"
            ):
                page = Pagination(1, 100)
            else:
                page = parse_pagination(request.args)
            result.update(page=page.page, page_size=page.page_size)
        elif name != "page_size":
            values = (
                [path[name]]
                if parameter["in"] == "path"
                else request.args.getlist(name)
            )
            if not values and not parameter.get("required"):
                result[name] = validator.schema.get("default")
            elif len(values) != 1:
                _invalid(400, name, "provide exactly one value")
            else:
                result[name] = _parameter(values[0], validator, name)
    if body is not None:
        if not request.is_json:
            _invalid(400, "body", "expected application/json")
        payload = request.get_json()  # Malformed JSON raises HTTP 400.
        _validate(payload, body, "body", 422)
        for name, schema in body.schema["properties"].items():
            if name in payload:
                value = payload[name]
                if (
                    schema.get("type") == "integer"
                    or schema.get("$ref") == "#/components/schemas/Id"
                ):
                    value = int(value)
                result[name] = value
            elif "default" in schema:
                result[name] = schema["default"]
    return result
