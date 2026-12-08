from dataclasses import dataclass

from flask_restful import abort


@dataclass(frozen=True)
class Pagination:
    page: int
    page_size: int

    @property
    def offset(self):
        return (self.page - 1) * self.page_size

    def envelope(self, items, total):
        return {
            "items": items,
            "page": self.page,
            "page_size": self.page_size,
            "total": total,
        }


def parse_pagination(args):
    """Parse request.args. Missing fields use defaults; invalid fields give 400."""
    def positive_integer(name, default, maximum=None):
        values = args.getlist(name) if name in args else [str(default)]
        if len(values) == 1 and values[0].isascii() and values[0].isdecimal():
            try:
                number = int(values[0])
            except ValueError:  # Python's decimal-string conversion limit
                pass
            else:
                if number >= 1 and (maximum is None or number <= maximum):
                    return number
        message = f"{name} must be a positive integer."
        if maximum:
            message = f"{name} must be an integer between 1 and {maximum}."
        abort(400, code="invalid_pagination", message=message, details={"field": name})

    return Pagination(positive_integer("page", 1), positive_integer("page_size", 50, 100))
