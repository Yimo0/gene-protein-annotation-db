from importlib import import_module


def call(domain, operation, conn, **kwargs):
    """Load the domain module at the point where its operation is needed."""
    module = import_module(f".repositories.{domain}", __package__)
    return getattr(module, operation)(conn, **kwargs)
