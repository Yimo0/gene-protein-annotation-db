"""GAF 2.2 records, retaining the original 17 fields for lossless export."""

import re
from dataclasses import dataclass

GO_ID = re.compile(r"\bGO:\d{7}\b")


@dataclass(frozen=True, slots=True)
class Annotation:
    fields: tuple[str, ...]

    @property
    def db(self):
        return self.fields[0]

    @property
    def accession(self):
        return re.sub(r"-\d+$", "", self.fields[1])

    @property
    def is_not(self):
        return self.fields[3].startswith("NOT|")

    @property
    def relation(self):
        return self.fields[3].removeprefix("NOT|")

    @property
    def go_id(self):
        return self.fields[4]

    @property
    def evidence_code(self):
        return self.fields[6]

    @property
    def with_from(self):
        # GAF: pipe = alternative groups; comma = multiple IDs in one group.
        return tuple(
            tuple(group.split(",")) for group in self.fields[7].split("|") if group
        )

    @property
    def primary_taxon(self):
        return self.fields[12].partition("|")[0]

    @property
    def extension(self):
        return self.fields[15]

    @property
    def isoform_form_id(self):
        return self.fields[16]

    @property
    def context_go_ids(self):
        return GO_ID.findall(self.fields[7]) + GO_ID.findall(self.extension)


def parse_line(line: str) -> Annotation:
    fields = tuple(line.rstrip("\r\n").split("\t"))
    if len(fields) != 17:
        raise ValueError(f"GAF 2.2 requires 17 columns, got {len(fields)}")
    relation = fields[3].removeprefix("NOT|")
    if not relation or relation == "NOT" or "|" in relation:
        raise ValueError(f"Invalid GAF 2.2 relation: {fields[3]!r}")
    return Annotation(fields)
