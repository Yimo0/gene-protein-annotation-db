"""Read GO Basic term stanzas and traverse their is_a / part_of relationships."""

import re
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass

ASPECT = {
    "biological_process": "P",
    "molecular_function": "F",
    "cellular_component": "C",
}
QUOTED_DEFINITION = re.compile(r'^"((?:\\.|[^"\\])*)"')
OBO_ESCAPE = {"n": "\n", "t": "\t", "W": " "}


@dataclass(frozen=True, slots=True)
class Term:
    go_id: str
    name: str
    aspect: str
    definition: str
    is_obsolete: bool
    replaced_by: tuple[str, ...]
    alt_ids: tuple[str, ...]
    parents: tuple[tuple[str, str], ...]

    def snapshot_row(self):
        return (
            self.go_id,
            self.name,
            self.aspect,
            self.definition,
            str(self.is_obsolete).lower(),
            "|".join(self.replaced_by),
            "|".join(self.alt_ids),
        )


@dataclass
class Ontology:
    terms: dict[str, Term]
    alternatives: dict[str, str]

    def primary(self, go_id):
        return self.alternatives.get(go_id, go_id)

    def ancestors(self, seeds):
        selected = set()
        pending = [self.primary(go_id) for go_id in seeds]
        while pending:
            go_id = pending.pop()
            if go_id in selected:
                continue
            if go_id not in self.terms:
                raise ValueError(f"Referenced term absent from go-basic.obo: {go_id}")
            selected.add(go_id)
            pending.extend(
                self.primary(parent) for parent, _ in self.terms[go_id].parents
            )
        return selected

    def descendants(self, root):
        if root not in self.terms:
            raise ValueError(f"Theme term absent from go-basic.obo: {root}")
        children = defaultdict(set)
        for term in self.terms.values():
            for parent, _ in term.parents:
                children[self.primary(parent)].add(term.go_id)
        found = {root}
        pending = [root]
        while pending:
            for child in children[pending.pop()]:
                if child not in found:
                    found.add(child)
                    pending.append(child)
        return found


def term_from_tags(tags):
    definition = ""
    if "def" in tags:
        match = QUOTED_DEFINITION.match(tags["def"][0])
        if not match:
            raise ValueError(f"Invalid definition for {tags['id'][0]}")
        definition = re.sub(r"\\(.)", lambda m: OBO_ESCAPE.get(m[1], m[1]), match[1])
    parents = {(value.split()[0], "is_a") for value in tags["is_a"]}
    for value in tags["relationship"]:
        rel, parent, *_ = value.split()
        if rel == "part_of":
            parents.add((parent, rel))
    return Term(
        tags["id"][0],
        tags["name"][0],
        ASPECT[tags["namespace"][0]],
        definition,
        any(value.split()[0] == "true" for value in tags["is_obsolete"]),
        tuple(sorted(value.split()[0] for value in tags["replaced_by"])),
        tuple(sorted(value.split()[0] for value in tags["alt_id"])),
        tuple(sorted(parents)),
    )


def term_stanzas(lines):
    tags = None
    for line in lines:
        value = line.strip()
        if value.startswith("["):
            if tags is not None:
                yield term_from_tags(tags)
            tags = defaultdict(list) if value == "[Term]" else None
        elif tags is not None and value and not value.startswith("!"):
            key, sep, content = value.partition(": ")
            if sep:
                tags[key].append(content)
    if tags is not None:
        yield term_from_tags(tags)


def parse_ontology(lines: Iterable[str]) -> Ontology:
    terms, alternatives = {}, {}
    for term in term_stanzas(lines):
        if term.go_id in terms:
            raise ValueError(f"Duplicate primary GO ID: {term.go_id}")
        terms[term.go_id] = term
        for alias in term.alt_ids:
            if alias in alternatives:
                raise ValueError(f"Duplicate GO alt_id: {alias}")
            alternatives[alias] = term.go_id
    if not terms or terms.keys() & alternatives.keys():
        raise ValueError("Empty or overlapping GO ID namespaces in OBO")
    return Ontology(terms, alternatives)
