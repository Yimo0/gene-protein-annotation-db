import hashlib
import re
from datetime import date

from .import_entities import ACCESSION, GO
from .import_files import ANNOTATIONS, copy_rows
from .parsers.gaf import parse_line

REFERENCE = re.compile(
    r"(?:PMID|GO_REF|DOI|Reactome):[^\s|]+(?:\|[A-Za-z0-9_.-]+:[^\s|]+)*"
)
RELATIONS = {
    "F": {"enables", "contributes_to"},
    "C": {"located_in", "part_of", "is_active_in", "colocalizes_with"},
    "P": {
        "involved_in",
        "acts_upstream_of",
        "acts_upstream_of_positive_effect",
        "acts_upstream_of_negative_effect",
        "acts_upstream_of_or_within",
        "acts_upstream_of_or_within_positive_effect",
        "acts_upstream_of_or_within_negative_effect",
    },
}
ANNOTATION_FIELDS = (
    "protein_id,go_id,relation,is_not,evidence_code,reference,with_from,assigned_by,"
    "annotation_date,extension,isoform_form_id,source_version,row_hash,first_batch_id,last_seen_batch_id"
)


def annotations(conn, batch, version, files, counts):
    proteins = dict(
        conn.execute("SELECT accession,protein_id FROM ref.protein WHERE is_active")
    )
    terms = {
        k: (aspect, obsolete, repl)
        for k, aspect, obsolete, repl in conn.execute("""
        SELECT go_id,aspect,is_obsolete,replaced_by FROM ref.go_term WHERE batch_id=(
            SELECT max(batch_id) FROM etl.import_batch WHERE source='go_ontology' AND status='succeeded')""")
    }
    alt = dict(conn.execute("SELECT alt_id,go_id FROM ref.go_term_alt_id"))
    codes = {r[0] for r in conn.execute("SELECT code FROM ref.evidence_code")}
    rows = {}
    for line in files[ANNOTATIONS]:
        source_id = line.fields[1] if len(line.fields) > 1 else ""
        try:
            a = parse_line(line.raw)
            f = a.fields
            if (
                a.db != "UniProtKB"
                or a.primary_taxon != "taxon:9606"
                or not ACCESSION.fullmatch(a.accession)
            ):
                raise ValueError("Invalid UniProtKB accession or primary taxon")
            if not GO.fullmatch(a.go_id) or a.relation not in RELATIONS.get(f[8], ()):
                raise ValueError("Invalid GO ID, aspect or relation")
            if (
                a.evidence_code not in codes
                or not REFERENCE.fullmatch(f[5])
                or not f[14]
            ):
                raise ValueError("Invalid evidence, reference or assigned_by")
            if not re.fullmatch(r"[0-9]{8}", f[13]):
                raise ValueError("Invalid GAF date")
            annotated = date.fromisoformat(f[13])
        except ValueError as exc:
            counts.issue(line, source_id, "rejected", str(exc))
            continue
        protein_id = proteins.get(a.accession)
        if protein_id is None and a.isoform_form_id.startswith("UniProtKB:"):
            # GAF's own form identifier can resolve an older object ID without a network lookup.
            form = re.sub(r"-\d+$", "", a.isoform_form_id.removeprefix("UniProtKB:"))
            protein_id = proteins.get(form)
        term = alt.get(a.go_id, a.go_id)
        if protein_id is None or term not in terms:
            counts.issue(
                line,
                source_id,
                "unmapped",
                "UniProt accession absent" if protein_id is None else "GO ID absent",
            )
            continue
        aspect, obsolete, replacement = terms[term]
        if obsolete or aspect != f[8]:
            reason = (
                f"Obsolete GO term {term}" if obsolete else "GAF/OBO aspect mismatch"
            )
            counts.issue(
                line,
                source_id,
                "rejected",
                reason
                + (f"; replaced_by {replacement}" if obsolete and replacement else ""),
            )
            continue
        digest = hashlib.sha256(line.raw.encode("utf-8")).hexdigest()
        if digest in rows:
            counts.issue(line, source_id, "duplicate", "Duplicate normalized GAF row")
            continue
        rows[digest] = (
            protein_id,
            term,
            a.relation,
            a.is_not,
            a.evidence_code,
            f[5],
            f[7] or None,
            f[14],
            annotated,
            a.extension or None,
            a.isoform_form_id or None,
            version,
            digest,
            batch,
            batch,
        )
    copy_rows(
        conn,
        "new_annotation",
        "protein_id bigint,go_id text,relation text,is_not boolean,evidence_code text,"
        "reference text,with_from text,assigned_by text,annotation_date date,extension text,isoform_form_id text,"
        "source_version text,row_hash text,first_batch_id bigint,last_seen_batch_id bigint",
        rows.values(),
    )
    conn.execute("ANALYZE new_annotation")
    counts.unchanged = conn.execute("""SELECT count(*) FROM new_annotation n JOIN ref.annotation a
        ON a.row_hash=n.row_hash AND a.is_active""").fetchone()[0]
    counts.inserted = len(rows) - counts.unchanged
    conn.execute(f"""INSERT INTO ref.annotation({ANNOTATION_FIELDS}) SELECT * FROM new_annotation
        ON CONFLICT(row_hash) WHERE is_active DO UPDATE SET last_seen_batch_id=excluded.last_seen_batch_id,
        protein_id=excluded.protein_id,go_id=excluded.go_id""")
    counts.retired = conn.execute(
        """UPDATE ref.annotation a SET is_active=false,retired_batch_id=%s
        FROM etl.import_batch b WHERE a.is_active AND a.first_batch_id=b.batch_id AND b.source='go_gaf'
        AND a.last_seen_batch_id<>%s""",
        (batch, batch),
    ).rowcount
