"""Snapshot file contracts and physical source line numbers used by COPY and reports."""

import csv
import gzip
import hashlib
from dataclasses import dataclass
from pathlib import Path

from psycopg import sql

from .manifest import read_json
from .parsers.uniprot_tsv import SNAPSHOT_COLUMNS
from .subset import TERM_COLUMNS

TERMS = "go_terms.tsv.gz"
EDGES = "go_term_edges.tsv.gz"
PROTEINS = "uniprot_entries.tsv.gz"
ANNOTATIONS = "goa_subset.gaf.gz"
GENES = "gene_list.tsv"
SOURCES = {
    "go_ontology": (TERMS, EDGES),
    "uniprot": (PROTEINS,),
    "go_gaf": (ANNOTATIONS,),
    "gene_list": (GENES,),
}
COLUMNS = {
    TERMS: TERM_COLUMNS,
    EDGES: ("child", "parent", "rel_type"),
    PROTEINS: SNAPSHOT_COLUMNS,
    GENES: ("hgnc_id", "symbol", "accession"),
}
STAGING = {
    "go_ontology": "stg_go_term",
    "uniprot": "stg_uniprot",
    "go_gaf": "stg_gaf",
    "gene_list": "stg_gene_list",
}


@dataclass(slots=True)
class Row:
    number: int
    raw: str
    fields: tuple


class Snapshot:
    def __init__(self, directory: Path):
        self.directory = Path(directory)
        manifest = read_json(self.directory / "MANIFEST.json")
        self.id = manifest["snapshot_id"]
        self.files = manifest["files"]
        self.content = {}
        for source, names in SOURCES.items():
            for name in names:
                rec = self.files[name]
                if (
                    rec["source"] != source
                    or rec["source_version"] != self.files[names[0]]["source_version"]
                ):
                    raise ValueError(f"Invalid source/version for {name}")

    def verify(self, name):
        content = (self.directory / name).read_bytes()
        if hashlib.sha256(content).hexdigest() != self.files[name]["file_sha256"]:
            raise ValueError(f"SHA-256 mismatch: {name}")
        self.content[name] = content

    def rows(self, name):
        data = self.content[name]
        if name.endswith(".gz"):
            data = gzip.decompress(data)
        lines = data.decode("utf-8").splitlines(keepends=True)
        if name == ANNOTATIONS:
            if not any(line.rstrip("\r\n") == "!gaf-version: 2.2" for line in lines):
                raise ValueError("Missing GAF 2.2 header")
            for i, line in enumerate(lines, 1):
                if not line.startswith("!"):
                    raw = line.rstrip("\r\n")
                    yield Row(i, raw, tuple(raw.split("\t")))
            return
        reader = csv.reader(lines, delimiter="\t", strict=True)
        if tuple(next(reader, ())) != COLUMNS[name]:
            raise ValueError(f"Invalid TSV header: {name}")
        start = reader.line_num
        for fields in reader:
            end = reader.line_num
            yield Row(
                start + 1, "".join(lines[start:end]).rstrip("\r\n"), tuple(fields)
            )
            start = end


def stage(conn, snapshot, source):
    table = sql.Identifier("etl", STAGING[source])
    conn.execute(sql.SQL("TRUNCATE {}").format(table))
    ranges = {}
    end = 0
    with (
        conn.cursor() as cur,
        cur.copy(sql.SQL("COPY {} (line_no,raw_line) FROM STDIN").format(table)) as cp,
    ):
        for name in SOURCES[source]:
            start = end
            count = 0
            for row in snapshot.rows(name):
                end = start + row.number
                cp.write_row((end, row.raw))
                count += 1
            if count != snapshot.files[name]["row_count"]:
                raise ValueError(f"Manifest row count differs: {name}")
            ranges[name] = start, end
    files = {}
    for name, (start, end) in ranges.items():
        rows = []
        for number, raw in conn.execute(
            sql.SQL(
                "SELECT line_no,raw_line FROM {} WHERE line_no>%s AND line_no<=%s ORDER BY line_no"
            ).format(table),
            (start, end),
        ):
            fields = (
                raw.split("\t")
                if name == ANNOTATIONS
                else next(csv.reader([raw], delimiter="\t", strict=True))
            )
            rows.append(Row(number - start, raw, tuple(fields)))
        files[name] = rows
    return files


def copy_rows(conn, name, columns, rows):
    """COPY the validated data to an explicitly named transaction-local table."""
    conn.execute(
        sql.SQL("CREATE TEMP TABLE {} ({}) ON COMMIT DROP").format(
            sql.Identifier(name), sql.SQL(columns)
        )
    )
    with (
        conn.cursor() as cur,
        cur.copy(sql.SQL("COPY {} FROM STDIN").format(sql.Identifier(name))) as cp,
    ):
        for row in rows:
            cp.write_row(row)


class Counts:
    def __init__(self):
        self.inserted = 0
        self.unchanged = 0
        self.retired = 0
        self.issues = []

    def issue(self, row, source_id, kind, reason):
        self.issues.append((row.number, source_id or None, kind, reason, row.raw))

    def accepted(self, existing):
        if existing:
            self.unchanged += 1
        else:
            self.inserted += 1
