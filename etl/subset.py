"""Build a versioned, offline snapshot from the verified raw artifacts."""

import csv
import gzip
import io
import re
from collections import Counter, defaultdict
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

from . import __version__
from .manifest import (
    GAF,
    OBO,
    RAW_FILES,
    RAW_MANIFEST,
    UNIPROT,
    check_go_versions,
    matches,
    read_json,
    sha256,
    write_json,
)
from .parsers import gaf, obo, uniprot_tsv

THEME = "GO:0006281"
EXPERIMENTAL = {
    "EXP",
    "IDA",
    "IPI",
    "IMP",
    "IGI",
    "IEP",
    "HTP",
    "HDA",
    "HMP",
    "HGI",
    "HEP",
}
TERM_COLUMNS = (
    "go_id",
    "name",
    "aspect",
    "definition",
    "is_obsolete",
    "replaced_by",
    "alt_ids",
)
ISOFORM = re.compile(r"(?:UniProtKB:)?[A-Z0-9]+-\d+$")
SNAPSHOT_MANIFEST = "MANIFEST.json"


def read_candidates(path):
    with path.open(encoding="utf-8") as stream:
        entries = {}
        for entry in uniprot_tsv.parse_entries(stream):
            if not entry.reviewed or entry.taxon_id != 9606:
                raise ValueError(f"UniProt query scope mismatch: {entry.accession}")
            if entry.accession in entries:
                raise ValueError(f"Duplicate UniProt accession: {entry.accession}")
            entries[entry.accession] = entry
    return entries


def read_annotations(path, entries):
    headers, rows = [], []
    counts = dict.fromkeys(
        (
            "raw_gaf_rows",
            "filtered_non_uniprotkb_rows",
            "filtered_other_taxon_rows",
            "filtered_non_candidate_rows",
        ),
        0,
    )
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        for lineno, line in enumerate(stream, 1):
            if line.startswith("!"):
                headers.append(line.rstrip("\r\n"))
                continue
            counts["raw_gaf_rows"] += 1
            if line.partition("\t")[0] != "UniProtKB":
                counts["filtered_non_uniprotkb_rows"] += 1
                continue
            try:
                row = gaf.parse_line(line)
            except ValueError as exc:
                raise ValueError(f"GAF line {lineno}: {exc}") from exc
            if row.primary_taxon != "taxon:9606":
                counts["filtered_other_taxon_rows"] += 1
            elif row.accession not in entries:
                counts["filtered_non_candidate_rows"] += 1
            else:
                rows.append(row)
    if "!gaf-version: 2.2" not in headers:
        raise ValueError("Missing GAF 2.2 version line")
    return headers, rows, counts


def select_genes(entries, rows, ontology):
    all_genes = {gene for entry in entries.values() for gene, _ in entry.hgnc}
    if len(all_genes) <= 550:
        decision = "all_below_450" if len(all_genes) < 450 else "all_within_450_550"
        return set(entries), all_genes, decision
    subtree = ontology.descendants(THEME)
    evidence = defaultdict(set)
    for row in rows:
        go_id = ontology.primary(row.go_id)
        if not row.is_not and go_id in subtree and row.evidence_code in EXPERIMENTAL:
            for gene, _ in entries[row.accession].hgnc:
                evidence[gene].add((go_id, row.evidence_code, row.fields[5]))
    ranked = sorted(
        all_genes, key=lambda gene: (-len(evidence[gene]), int(gene.split(":")[1]))
    )
    genes = set(ranked[:500])
    proteins = {
        key
        for key, entry in entries.items()
        if any(gene in genes for gene, _ in entry.hgnc)
    }
    return proteins, genes, "top_500_above_550"


@contextmanager
def open_output(path):
    if path.suffix != ".gz":
        with path.open("w", encoding="utf-8", newline="") as stream:
            yield stream
        return
    with (
        path.open("wb") as output,
        gzip.GzipFile(
            filename="", mode="wb", fileobj=output, compresslevel=9, mtime=0
        ) as compressed,
        io.TextIOWrapper(compressed, encoding="utf-8", newline="") as stream,
    ):
        yield stream


def write_table(path, columns, rows):
    with open_output(path) as stream:
        writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
        writer.writerow(columns)
        count = 0
        for row in rows:
            writer.writerow(row)
            count += 1
        return count


def write_gaf(path, headers, rows):
    with open_output(path) as stream:
        for header in headers:
            stream.write(header + "\n")
        for row in rows:
            stream.write("\t".join(row.fields) + "\n")
    return len(rows)


def quality_metrics(entries, proteins, genes, annotations, ontology):
    evidence = Counter(row.evidence_code for row in annotations)
    obsolete = {term.go_id for term in ontology.terms.values() if term.is_obsolete}
    old_targets = {
        i
        for i, row in enumerate(annotations)
        if ontology.primary(row.go_id) in obsolete
    }
    old_contexts = {
        i
        for i, row in enumerate(annotations)
        if any(ontology.primary(term) in obsolete for term in row.context_go_ids)
    }
    return {
        "candidate_proteins": len(entries),
        "candidate_hgnc_genes": len(
            {gene for entry in entries.values() for gene, _ in entry.hgnc}
        ),
        "candidate_proteins_without_hgnc": sum(
            not entry.hgnc for entry in entries.values()
        ),
        "selected_proteins": len(proteins),
        "selected_hgnc_genes": len(genes),
        "proteins_without_hgnc": sum(not entries[acc].hgnc for acc in proteins),
        "proteins_without_gaf_rows": len(
            proteins - {row.accession for row in annotations}
        ),
        "selected_gaf_rows": len(annotations),
        "not_rows": sum(row.is_not for row in annotations),
        "form_id_rows": sum(bool(row.isoform_form_id) for row in annotations),
        "canonical_form_id_rows": sum(
            row.isoform_form_id == f"UniProtKB:{row.accession}" for row in annotations
        ),
        "isoform_rows": sum(
            bool(
                ISOFORM.fullmatch(row.isoform_form_id)
                or ISOFORM.fullmatch(row.fields[1])
            )
            for row in annotations
        ),
        "extension_rows": sum(bool(row.extension) for row in annotations),
        "iea_rows": evidence["IEA"],
        "iea_fraction": round(evidence["IEA"] / len(annotations), 8)
        if annotations
        else None,
        "evidence_code_counts": dict(evidence),
        "obsolete_term_rows": len(old_targets),
        "obsolete_context_term_rows": len(old_contexts),
        "any_obsolete_term_rows": len(old_targets | old_contexts),
        "alt_id_rows": sum(row.go_id in ontology.alternatives for row in annotations),
    }


def generate(raw, dest, snapshot_id, provenance):
    entries = read_candidates(raw / UNIPROT)
    with (raw / OBO).open(encoding="utf-8") as stream:
        ontology = obo.parse_ontology(stream)
    headers, candidates, quality = read_annotations(raw / GAF, entries)
    proteins, genes, decision = select_genes(entries, candidates, ontology)
    annotations = sorted(
        (row for row in candidates if row.accession in proteins),
        key=lambda row: row.fields,
    )
    direct = {ontology.primary(row.go_id) for row in annotations}
    context = {
        ontology.primary(term) for row in annotations for term in row.context_go_ids
    }
    direct_with_ancestors = ontology.ancestors(direct)
    terms = direct_with_ancestors | ontology.ancestors(context)
    edges = sorted(
        {
            (child, ontology.primary(parent), rel)
            for child in terms
            for parent, rel in ontology.terms[child].parents
        }
    )
    gene_rows = sorted(
        {
            (gene, symbol, acc)
            for acc in proteins
            for gene, symbol in entries[acc].hgnc
            if gene in genes
        }
    )
    quality.update(quality_metrics(entries, proteins, genes, annotations, ontology))
    quality.update(
        filtered_by_gene_ranking_rows=len(candidates) - len(annotations),
        gaf_header_lines=len(headers),
        distinct_direct_terms=len(direct),
        distinct_context_terms=len(context),
        direct_terms_with_ancestors=len(direct_with_ancestors),
        terms_added_by_context=len(terms - direct_with_ancestors),
        terms_with_ancestors=len(terms),
    )
    files = {}

    def record(name, source, raw_name, count):
        origin = provenance["files"][raw_name]
        files[name] = {
            key: origin[key] for key in ("source_url", "source_version", "accessed_at")
        }
        files[name].update(
            source=source,
            raw_file=raw_name,
            raw_sha256=origin["sha256"],
            row_count=count,
            file_sha256=sha256(dest / name),
            byte_count=(dest / name).stat().st_size,
        )

    name = "uniprot_entries.tsv.gz"
    record(
        name,
        "uniprot",
        UNIPROT,
        write_table(
            dest / name,
            uniprot_tsv.SNAPSHOT_COLUMNS,
            (entries[acc].snapshot_row() for acc in sorted(proteins)),
        ),
    )
    name = "goa_subset.gaf.gz"
    record(name, "go_gaf", GAF, write_gaf(dest / name, headers, annotations))
    name = "go_terms.tsv.gz"
    record(
        name,
        "go_ontology",
        OBO,
        write_table(
            dest / name,
            TERM_COLUMNS,
            (ontology.terms[term].snapshot_row() for term in sorted(terms)),
        ),
    )
    name = "go_term_edges.tsv.gz"
    record(
        name,
        "go_ontology",
        OBO,
        write_table(dest / name, ("child", "parent", "rel_type"), edges),
    )
    name = "gene_list.tsv"
    record(
        name,
        "gene_list",
        UNIPROT,
        write_table(dest / name, ("hgnc_id", "symbol", "accession"), gene_rows),
    )

    manifest = {
        "schema_version": 1,
        "snapshot_id": snapshot_id,
        "generator_version": __version__,
        "files": files,
        "raw_manifest": provenance,
        "quality": quality,
        "selection": {
            "uniprot_query": uniprot_tsv.QUERY,
            "theme_go_id": THEME,
            "decision": decision,
            "gene_count_unit": "Distinct HGNC IDs from full UniProt HGNC ID/symbol pairs.",
            "size_rule": "At most 550 distinct HGNC genes: keep all returned proteins and mapped genes, "
            "even below 450. Above 550: keep the top 500 genes and their candidate proteins.",
            "ranking": "Rank by descending count of distinct (primary subtree GO ID, experimental code, "
            "GAF reference field) triples on positive, human UniProtKB rows; tie by numeric HGNC ID.",
            "experimental_codes_including_high_throughput": sorted(EXPERIMENTAL),
            "annotation_rule": "Keep all 17 fields, all evidence codes, NOT and isoforms for selected canonical "
            "accessions with DB=UniProtKB and first taxon=taxon:9606. Preserve duplicates.",
            "ontology_rule": "Resolve alt IDs in GAF column 5 and GO identifiers in columns 8/16. "
            "Include these terms and all is_a/part_of ancestors and edges; retain obsolete terms.",
        },
    }
    write_json(dest / SNAPSHOT_MANIFEST, manifest)
    return manifest


def publish(stage, target, manifest):
    try:
        stage.rename(target)
        return
    except OSError:
        if not target.is_dir():
            raise
    prior_path = target / SNAPSHOT_MANIFEST
    if not prior_path.exists():
        raise ValueError(f"Incomplete snapshot directory already exists: {target}")
    prior = read_json(prior_path)

    def hashes(files):
        return {name: (v["raw_sha256"], v["file_sha256"]) for name, v in files.items()}

    if hashes(prior["files"]) != hashes(manifest["files"]):
        raise ValueError(
            f"{target.name} already identifies different data; choose another --snapshot-id"
        )
    # Regeneration already finished in staging. Restore any missing/damaged payload atomically.
    for name, info in manifest["files"].items():
        existing = target / name
        if not existing.is_file() or sha256(existing) != info["file_sha256"]:
            (stage / name).replace(existing)
    if (stage / SNAPSHOT_MANIFEST).read_bytes() != prior_path.read_bytes():
        (stage / SNAPSHOT_MANIFEST).replace(prior_path)


def subset(data: Path, snapshot_id: str):
    if date.fromisoformat(snapshot_id).isoformat() != snapshot_id:
        raise ValueError("--snapshot-id must be YYYY-MM-DD")
    raw = data / "raw"
    provenance = read_json(raw / RAW_MANIFEST)
    for name in RAW_FILES:
        if name not in provenance["files"] or not matches(
            raw / name, provenance["files"][name]
        ):
            raise ValueError(
                f"Raw checksum or size mismatch: {name}. Run fetch to restore it."
            )
    check_go_versions(provenance["files"])
    root = data / "snapshot"
    root.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=f".{snapshot_id}-", dir=root) as staging:
        stage = Path(staging)
        manifest = generate(raw, stage, snapshot_id, provenance)
        size = sum(path.stat().st_size for path in stage.iterdir())
        if size >= 10_000_000:
            raise ValueError(f"Snapshot is {size} bytes (limit < 10 MB)")
        publish(stage, root / snapshot_id, manifest)
    for name, info in sorted(manifest["files"].items()):
        print(
            f"{name}  {info['row_count']} rows  {info['byte_count']} bytes  {info['file_sha256']}"
        )
    quality = manifest["quality"]
    print(
        f"{quality['selected_hgnc_genes']} HGNC genes, {quality['selected_proteins']} proteins; "
        f"{size} bytes including MANIFEST.json"
    )
    return manifest
