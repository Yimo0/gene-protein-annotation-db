"""UniProtKB stream TSV. Full cross-references contain literal quote delimiters."""

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass

QUERY = "(organism_id:9606) AND (reviewed:true) AND (go:0006281)"
# Multi-value database fields support the full form (ID, properties and isoform).
FIELDS = {
    "accession": "Entry",
    "id": "Entry Name",
    "reviewed": "Reviewed",
    "organism_id": "Organism (ID)",
    "gene_primary": "Gene Names (primary)",
    "gene_synonym": "Gene Names (synonym)",
    "protein_name": "Protein names",
    "length": "Length",
    "version": "Entry version",
    "xref_hgnc_full": "HGNC",
    "xref_geneid": "GeneID",
    "xref_ensembl_full": "Ensembl",
}
SNAPSHOT_COLUMNS = (
    "accession",
    "entry_name",
    "reviewed",
    "taxon_id",
    "gene_primary",
    "gene_synonyms",
    "protein_name",
    "seq_length",
    "entry_version",
    "hgnc_ids",
    "ncbi_gene_ids",
    "ensembl_gene_ids",
)


@dataclass(frozen=True)
class Entry:
    accession: str
    entry_name: str
    reviewed: bool
    taxon_id: int
    gene_primary: str
    gene_synonyms: str
    protein_name: str
    seq_length: int
    entry_version: int
    hgnc: tuple[tuple[str, str], ...]
    ncbi_gene_ids: tuple[str, ...]
    ensembl_gene_ids: tuple[str, ...]

    def snapshot_row(self):
        return (
            self.accession,
            self.entry_name,
            str(self.reviewed).lower(),
            self.taxon_id,
            self.gene_primary,
            self.gene_synonyms,
            self.protein_name,
            self.seq_length,
            self.entry_version,
            "|".join(key for key, _ in self.hgnc),
            "|".join(self.ncbi_gene_ids),
            "|".join(self.ensembl_gene_ids),
        )


def hgnc_pairs(text: str) -> tuple[tuple[str, str], ...]:
    pairs = []
    for record in re.findall(r'"([^"]+)"', text):
        # The terminal period precedes any isoform label in a full UniProt xref.
        annotation = re.sub(r"\s+\[[^]]+\]$", "", record).removesuffix(".")
        hgnc_id, symbol = (field.strip() for field in annotation.split(";", 1))
        if not re.fullmatch(r"HGNC:\d+", hgnc_id) or not symbol:
            raise ValueError(f"Invalid full HGNC cross-reference: {record}")
        pairs.append((hgnc_id, symbol))
    if text.count("HGNC:") != len(pairs):
        raise ValueError(f"Expected xref_hgnc_full with HGNC ID/symbol pairs: {text}")
    return tuple(sorted(set(pairs)))


def parse_entries(lines: Iterable[str]) -> Iterator[Entry]:
    stream = iter(lines)
    header = next(stream, "").rstrip("\r\n").split("\t")
    if len(set(header)) != len(header) or not set(FIELDS.values()).issubset(header):
        raise ValueError(f"Missing or duplicate UniProt TSV columns: {header}")
    for lineno, line in enumerate(stream, 2):
        try:
            row = dict(zip(header, line.rstrip("\r\n").split("\t"), strict=True))
            reviewed = {"reviewed": True, "unreviewed": False}[row["Reviewed"]]
            yield Entry(
                row["Entry"],
                row["Entry Name"],
                reviewed,
                int(row["Organism (ID)"]),
                row["Gene Names (primary)"],
                row["Gene Names (synonym)"],
                row["Protein names"],
                int(row["Length"]),
                int(row["Entry version"]),
                hgnc_pairs(row["HGNC"]),
                tuple(sorted(set(re.findall(r"(?:^|;)\s*(\d+)\b", row["GeneID"])))),
                tuple(sorted(set(re.findall(r"\bENSG\d+\b", row["Ensembl"])))),
            )
        except (KeyError, ValueError) as exc:
            raise ValueError(f"UniProt TSV line {lineno}: {exc}") from exc
