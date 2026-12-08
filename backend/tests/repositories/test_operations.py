import inspect

from app.repositories import genes, imports, notes, proteins, sets, stats, users

from .contract import OPERATIONS, fields, resolve


def test_frozen_operation_ids_and_parameter_names():
    modules = {
        "genes": genes,
        "proteins": proteins,
        "stats": stats,
        "sets": sets,
        "imports": imports,
        "notes": notes,
    }
    auth = {
        "login": users.get_user_by_username,
        "register": users.create_user,
        "get_current_user": users.get_user,
    }
    for name, definition in OPERATIONS.items():
        tag = definition["tags"][0]
        if tag == "system":
            assert name in {"get_health", "get_meta"}
            continue
        if tag == "auth":
            assert callable(auth[name])
            continue
        function = getattr(modules[tag], name)
        parameters = inspect.signature(function).parameters
        expected = {resolve(p)["name"] for p in definition.get("parameters", [])}
        if "requestBody" in definition:
            schema = definition["requestBody"]["content"]["application/json"]["schema"]
            expected.update(fields(schema))
        assert set(parameters) == expected | {"conn", "user_id", "role"}, name
        assert all(
            p.kind is inspect.Parameter.KEYWORD_ONLY
            for key, p in parameters.items()
            if key != "conn"
        )
