"""Rebuild the two small, synthetic, offline loader snapshots."""

import hashlib
from pathlib import Path

from etl.import_files import (
    ANNOTATIONS,
    COLUMNS,
    EDGES,
    GENES,
    PROTEINS,
    SOURCES,
    TERMS,
)
from etl.manifest import write_json
from etl.subset import open_output


def build(root, version):
    name = f"v{version}"
    root.mkdir(exist_ok=True, parents=True)
    second = "Q23456" if version == 1 else "P34567"
    symbol = "TESTB" if version == 1 else "TESTC"
    hgnc = f"HGNC:{version + 1}"
    data = {
        TERMS: [
            ("GO:0008150", "root", "P", "", "false", "", ""),
            ("GO:0006281", f"test repair {name}", "P", "", "false", "", "GO:9999999"),
            ("GO:0005634", "nucleus", "C", "", "false", "", ""),
        ],
        EDGES: [("GO:0006281", "GO:0008150", "is_a" if version == 1 else "part_of")],
        PROTEINS: [
            (
                "P12345",
                "A_HUMAN",
                "true",
                "9606",
                "TESTA",
                f"ALIAS{version}",
                f"Protein {name}",
                str(90 + version),
                str(version),
                "HGNC:1",
                "1",
                "ENSG00000000001",
            ),
            (
                second,
                "X_HUMAN",
                "true",
                "9606",
                symbol,
                "",
                "Other protein",
                "50",
                "1",
                hgnc,
                "",
                "",
            ),
        ],
        GENES: [("HGNC:1", "TESTA", "P12345"), (hgnc, symbol, second)],
        ANNOTATIONS: [
            (
                "UniProtKB",
                "P12345",
                "TESTA",
                "involved_in",
                "GO:9999999",
                "PMID:1",
                "IDA",
                "",
                "P",
                "Protein",
                "",
                "protein",
                "taxon:9606",
                "20260102",
                "Test",
                "",
                "UniProtKB:P12345-2",
            ),
            (
                "UniProtKB",
                second,
                symbol,
                "NOT|located_in",
                "GO:0005634",
                "GO_REF:1",
                "IEA",
                "",
                "C",
                "Other",
                "",
                "protein",
                "taxon:9606",
                "20260102",
                "Test",
                "",
                "",
            ),
        ],
    }
    files = {}
    for source, names in SOURCES.items():
        for filename in names:
            path = root / filename
            with open_output(path) as out:
                out.write(
                    (
                        "!gaf-version: 2.2"
                        if filename == ANNOTATIONS
                        else "\t".join(COLUMNS[filename])
                    )
                    + "\n"
                )
                for fields in data[filename]:
                    out.write("\t".join(fields) + "\n")
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            files[filename] = {
                "source": source,
                "source_url": f"https://example.invalid/{source}/{name}",
                "source_version": name,
                "accessed_at": "2026-12-08T00:00:00Z",
                "file_sha256": digest,
                "raw_sha256": digest,
                "row_count": len(data[filename]),
                "byte_count": path.stat().st_size,
            }
    write_json(
        root / "MANIFEST.json",
        {"snapshot_id": name, "files": files, "schema_version": 1},
    )


if __name__ == "__main__":
    for v in (1, 2):
        build(Path(__file__).parent / f"v{v}", v)
