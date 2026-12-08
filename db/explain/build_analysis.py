"""Build the isolated full-GAF analysis database. Run from the repository root."""

import argparse
import gzip
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlencode

import psycopg
import requests

from db.migrate import migrate
from etl.fetch import download_to
from etl.import_annotations import ANNOTATION_FIELDS
from etl.import_entities import ACCESSION, gene_synonyms
from etl.manifest import GAF, OBO, RAW_MANIFEST, matches, read_json, write_json
from etl.parsers import obo, uniprot_tsv

RAW = Path(__file__).resolve().parents[2] / "data" / "raw"
CATALOGUE = "analysis_human_reviewed.tsv.gz"
CATALOGUE_URL = "https://rest.uniprot.org/uniprotkb/stream?" + urlencode(
    {
        "query": "(organism_id:9606) AND (reviewed:true)",
        "format": "tsv",
        "fields": ",".join(uniprot_tsv.FIELDS),
        "compressed": "true",
    }
)


def catalogue(raw):
    path = raw / CATALOGUE
    meta = raw / (CATALOGUE + ".json")
    if meta.exists() and matches(path, read_json(meta)):
        return read_json(meta)
    with NamedTemporaryFile(dir=raw, delete=False) as tmp:
        temp = Path(tmp.name)
    try:
        with requests.Session() as session:
            session.headers.update(
                {"User-Agent": "gpdb-course-project/0.1", "Accept-Encoding": "identity"}
            )
            record, headers = download_to(session, CATALOGUE_URL, temp)
        with gzip.open(temp, "rt", encoding="utf-8") as data:
            assert next(data).rstrip("\r\n").split("\t") == list(
                uniprot_tsv.FIELDS.values()
            )
        record["source_version"] = headers["X-UniProt-Release"]
        temp.replace(path)
        write_json(meta, record)
        return record
    finally:
        temp.unlink(missing_ok=True)


def new_batch(conn, source, meta, name):
    return conn.execute(
        """INSERT INTO etl.import_batch(source,source_url,source_version,accessed_at,file_name,sha256,
        snapshot_id,started_by) VALUES (%s,%s,%s,%s,%s,%s,'full-human-analysis','analysis-only') RETURNING batch_id""",
        (
            source,
            meta["source_url"],
            meta["source_version"],
            meta["accessed_at"],
            name,
            meta["sha256"],
        ),
    ).fetchone()[0]


def build(url, raw):
    with psycopg.connect(url) as check:
        if (
            check.execute("SELECT current_database()").fetchone()[0]
            != "gpdb_a2_analysis"
        ):
            raise ValueError("This builder requires gpdb_a2_analysis")
    provenance = read_json(raw / RAW_MANIFEST)["files"]
    for name in (GAF, OBO):
        if not matches(raw / name, provenance[name]):
            raise ValueError(f"Raw checksum mismatch: {name}")
    catalog = catalogue(raw)
    migrate(url)
    with psycopg.connect(url) as conn:
        if conn.execute("SELECT FROM etl.import_batch LIMIT 1").fetchone() is not None:
            raise ValueError("Use a newly created gpdb_a2_analysis")
        conn.execute("CREATE SCHEMA analysis")
        conn.execute(
            "COMMENT ON SCHEMA analysis IS '仅用于全量人类 GAF 性能分析。含原始非蛋白对象及最小占位蛋白。'"
        )
        species = conn.execute(
            "SELECT species_id FROM ref.species WHERE taxon_id=9606"
        ).fetchone()[0]
        bo = new_batch(conn, "go_ontology", provenance[OBO], OBO)
        bp = new_batch(conn, "uniprot", catalog, CATALOGUE)
        ba = new_batch(conn, "go_gaf", provenance[GAF], GAF)
        with (raw / OBO).open(encoding="utf-8") as f:
            ont = obo.parse_ontology(f)
        with (
            conn.cursor() as cur,
            cur.copy(
                "COPY ref.go_term(go_id,name,aspect,definition,is_obsolete,replaced_by,ontology_version,batch_id) FROM STDIN"
            ) as cp,
        ):
            for t in ont.terms.values():
                cp.write_row(
                    (
                        t.go_id,
                        t.name,
                        t.aspect,
                        t.definition or None,
                        t.is_obsolete,
                        t.replaced_by[0] if len(t.replaced_by) == 1 else None,
                        provenance[OBO]["source_version"],
                        bo,
                    )
                )
        with gzip.open(raw / CATALOGUE, "rt", encoding="utf-8") as f:
            entries = {e.accession: e for e in uniprot_tsv.parse_entries(f)}
        # Store every source row as a GAF record. RNAcentral and ComplexPortal objects retain
        # their own namespaces here instead of receiving invented UniProt accessions.
        conn.execute(
            "CREATE TABLE analysis.human_gaf(line_no bigint PRIMARY KEY,fields text[] NOT NULL CHECK(cardinality(fields)=17))"
        )
        needed = set()
        with (
            gzip.open(raw / GAF, "rt", encoding="utf-8") as f,
            conn.cursor() as cur,
            cur.copy("COPY analysis.human_gaf FROM STDIN") as cp,
        ):
            for no, line in enumerate(f, 1):
                if line.startswith("!"):
                    continue
                fields = line.rstrip("\r\n").split("\t")
                cp.write_row((no, fields))
                if (
                    fields[0] == "UniProtKB"
                    and fields[12].split("|")[0] == "taxon:9606"
                ):
                    acc = fields[1].split("-")[0]
                    if not ACCESSION.fullmatch(acc):
                        raise ValueError(f"Invalid canonical accession {acc}")
                    needed.add(acc)
        conn.execute("ANALYZE analysis.human_gaf")
        with (
            conn.cursor() as cur,
            cur.copy(
                "COPY ref.protein(accession,entry_name,reviewed,protein_name,seq_length,species_id,entry_version,first_batch_id,last_batch_id) FROM STDIN"
            ) as cp,
        ):
            for acc in sorted(needed):
                e = entries.get(acc)
                values = (
                    (
                        e.entry_name,
                        e.reviewed,
                        e.protein_name,
                        e.seq_length,
                        species,
                        e.entry_version,
                    )
                    if e
                    else (
                        acc + "_ANALYSIS",
                        False,
                        "[analysis-only] missing UniProt details",
                        1,
                        species,
                        None,
                    )
                )
                cp.write_row((acc, *values, bp, bp))
        genes, aliases, links = {}, set(), set()
        for acc in sorted(needed & entries.keys()):
            e = entries[acc]
            names = [v.strip() for v in e.gene_primary.split(";")]
            groups = [v.split() for v in e.gene_synonyms.split(";")]
            for gene, symbol in e.hgnc:
                genes[gene] = symbol
                links.add((gene, acc))
                aliases.update(((gene, symbol, "symbol"), (gene, gene, "hgnc_id")))
                aliases.update(
                    (gene, v, "synonym")
                    for v in gene_synonyms(symbol, names, groups, len(e.hgnc) == 1)
                )
                if len(e.hgnc) == 1:
                    aliases.update((gene, v, "ncbi_gene_id") for v in e.ncbi_gene_ids)
                    aliases.update(
                        (gene, v, "ensembl_gene_id") for v in e.ensembl_gene_ids
                    )
        with (
            conn.cursor() as cur,
            cur.copy(
                "COPY ref.gene(species_id,id_namespace,stable_id,symbol,first_batch_id,last_batch_id) FROM STDIN"
            ) as cp,
        ):
            for gene, symbol in sorted(genes.items()):
                cp.write_row((species, "HGNC", gene, symbol, bp, bp))
        gene_ids = dict(conn.execute("SELECT stable_id,gene_id FROM ref.gene"))
        protein_ids = dict(conn.execute("SELECT accession,protein_id FROM ref.protein"))
        with conn.cursor() as cur, cur.copy("COPY ref.gene_protein FROM STDIN") as cp:
            for gene, acc in sorted(links):
                cp.write_row((gene_ids[gene], protein_ids[acc], "hgnc_xref", bp))
        seen = set()
        with (
            conn.cursor() as cur,
            cur.copy(
                "COPY ref.gene_alias(gene_id,alias,alias_type,source,batch_id) FROM STDIN"
            ) as cp,
        ):
            for gene, alias, kind in sorted(aliases):
                key = (gene, alias.upper(), kind)
                if key not in seen:
                    cp.write_row((gene_ids[gene], alias, kind, "uniprot", bp))
                    seen.add(key)
        with conn.cursor() as cur, cur.copy("COPY ref.go_term_alt_id FROM STDIN") as cp:
            for alt, primary in ont.alternatives.items():
                cp.write_row((alt, primary))
        inserted = conn.execute(
            f"""INSERT INTO ref.annotation({ANNOTATION_FIELDS})
            SELECT p.protein_id,t.go_id,regexp_replace(f[4],'^NOT[|]',''),f[4] LIKE 'NOT|%%',f[7],f[6],
            nullif(f[8],''),f[15],to_date(f[14],'YYYYMMDD'),nullif(f[16],''),nullif(f[17],''),%s,
            encode(sha256(convert_to(array_to_string(f,E'\\t'),'UTF8')),'hex'),%s,%s
            FROM (SELECT fields f FROM analysis.human_gaf) g JOIN ref.protein p ON p.accession=split_part(f[2],'-',1)
            LEFT JOIN ref.go_term_alt_id a ON a.alt_id=f[5] JOIN ref.go_term t ON t.go_id=coalesce(a.go_id,f[5])
            WHERE f[1]='UniProtKB' AND split_part(f[13],'|',1)='taxon:9606'
            ON CONFLICT(row_hash) WHERE is_active DO NOTHING""",
            (provenance[GAF]["source_version"], ba, ba),
        ).rowcount
        total = conn.execute("SELECT count(*) FROM analysis.human_gaf").fetchone()[0]
        model_rows = conn.execute(
            "SELECT count(*) FROM analysis.human_gaf WHERE fields[1]='UniProtKB' AND split_part(fields[13],'|',1)='taxon:9606'"
        ).fetchone()[0]
        if model_rows != inserted:
            distinct_count = conn.execute("""SELECT count(DISTINCT fields) FROM analysis.human_gaf WHERE fields[1]='UniProtKB'
                AND split_part(fields[13],'|',1)='taxon:9606'""").fetchone()[0]
            if distinct_count != inserted:
                raise ValueError(
                    f"Unexpected lost protein annotations: {distinct_count} unique input rows, {inserted} loaded"
                )
        for batch, count in ((bo, len(ont.terms)), (bp, len(needed)), (ba, inserted)):
            conn.execute(
                "UPDATE etl.import_batch SET status='succeeded',n_read=%s,n_inserted=%s,finished_at=clock_timestamp() WHERE batch_id=%s",
                (count, count, batch),
            )
        print(
            f"Raw GAF {total}; protein GAF {model_rows}; unique annotations {inserted}; proteins {len(needed)}; "
            f"analysis-only placeholders {len(needed - entries.keys())}; genes {len(genes)}; aliases {len(seen)}."
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--fetch-catalogue",
        action="store_true",
        help="cache the auxiliary official UniProt catalogue only",
    )
    args = parser.parse_args()
    if args.fetch_catalogue:
        print(catalogue(RAW))
    else:
        build(os.environ["DATABASE_URL"], RAW)
