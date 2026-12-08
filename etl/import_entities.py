"""Validate catalogue input and replace only the current source projections."""

import re
from collections import defaultdict

from .import_files import EDGES, GENES, PROTEINS, TERMS, copy_rows

GO = re.compile(r"GO:[0-9]{7}")
HGNC = re.compile(r"HGNC:[0-9]+")
ACCESSION = re.compile(
    r"(?:[OPQ][0-9][A-Z0-9]{3}[0-9]|[A-NR-Z][0-9](?:[A-Z][A-Z0-9]{2}[0-9]){1,2})"
)


def gene_synonyms(symbol, primaries, groups, single_gene):
    if symbol in primaries:
        index = primaries.index(symbol)
    elif single_gene and len(primaries) == 1 and primaries[0]:
        index = 0
    else:
        return set()
    names = set(groups[index]) if index < len(groups) else set()
    names.add(primaries[index])
    return names - {symbol, ""}


def ontology(conn, batch, version, files, counts):
    old = {r[0] for r in conn.execute("SELECT go_id FROM ref.go_term")}
    old_edges = set(
        conn.execute(
            "SELECT child_go_id,parent_go_id,rel_type FROM ref.go_term_relation"
        )
    )
    terms, alts, edges = {}, {}, set()
    for row in files[TERMS]:
        key = row.fields[0] if row.fields else ""
        if len(row.fields) != 7:
            counts.issue(row, key, "rejected", "GO term column count")
            continue
        key, name, aspect, definition, obsolete, replacement, alternatives = row.fields
        ids = [a for a in alternatives.split("|") if a]
        if not (
            GO.fullmatch(key)
            and name
            and aspect in ("P", "F", "C")
            and obsolete in ("true", "false")
            and (not replacement or GO.fullmatch(replacement))
            and all(GO.fullmatch(a) and a != key for a in ids)
        ):
            counts.issue(row, key, "rejected", "Invalid GO term fields")
        elif key in terms:
            counts.issue(row, key, "duplicate", "Duplicate GO term")
        elif key in alts or any(a in terms or a in alts for a in ids):
            counts.issue(row, key, "rejected", "Conflicting GO alt_id")
        else:
            terms[key] = (
                key,
                name,
                aspect,
                definition or None,
                obsolete == "true",
                replacement or None,
                version,
                batch,
            )
            alts.update((a, key) for a in ids)
            counts.accepted(key in old)
    for row in files[EDGES]:
        edge = row.fields
        child = edge[0] if edge else ""
        if len(edge) != 3 or edge[2] not in ("is_a", "part_of") or child == edge[1]:
            counts.issue(row, child, "rejected", "Invalid GO edge")
        elif child not in terms or edge[1] not in terms:
            counts.issue(row, child, "unmapped", "GO edge endpoint absent")
        elif edge in edges:
            counts.issue(row, child, "duplicate", "Duplicate GO edge")
        else:
            edges.add(edge)
            counts.accepted(edge in old_edges)
    copy_rows(
        conn,
        "new_terms",
        "go_id text,name text,aspect text,definition text,is_obsolete boolean,replaced_by text,ontology_version text,batch_id bigint",
        terms.values(),
    )
    copy_rows(conn, "new_alts", "alt_id text,go_id text", alts.items())
    copy_rows(
        conn,
        "new_edges",
        "child_go_id text,parent_go_id text,rel_type text",
        sorted(edges),
    )
    conn.execute("""INSERT INTO ref.go_term SELECT * FROM new_terms
        ON CONFLICT (go_id) DO UPDATE SET name=excluded.name,aspect=excluded.aspect,
        definition=excluded.definition,is_obsolete=excluded.is_obsolete,replaced_by=excluded.replaced_by,
        ontology_version=excluded.ontology_version,batch_id=excluded.batch_id""")
    conn.execute("DELETE FROM ref.go_term_alt_id")
    conn.execute("INSERT INTO ref.go_term_alt_id SELECT * FROM new_alts")
    conn.execute("DELETE FROM ref.go_term_relation")
    conn.execute("INSERT INTO ref.go_term_relation SELECT * FROM new_edges")
    deleted = conn.execute("""DELETE FROM ref.go_term t WHERE NOT EXISTS (SELECT FROM new_terms n WHERE n.go_id=t.go_id)
        AND NOT EXISTS (SELECT FROM ref.annotation a WHERE a.go_id=t.go_id)""").rowcount
    counts.retired = len(old_edges - edges) + deleted


def uniprot(conn, batch, files, counts, gene_rows):
    symbols = defaultdict(lambda: defaultdict(set))
    for row in gene_rows:
        if len(row.fields) == 3:
            gene, symbol, accession = row.fields
            if HGNC.fullmatch(gene) and symbol:
                symbols[accession][gene].add(symbol)
    species = conn.execute(
        "SELECT species_id FROM ref.species WHERE taxon_id=9606"
    ).fetchone()[0]
    existing = {
        r[0] for r in conn.execute("SELECT accession FROM ref.protein WHERE is_active")
    }
    proteins, genes, aliases, links = {}, {}, set(), set()
    for row in files[PROTEINS]:
        key = row.fields[0] if row.fields else ""
        try:
            (
                acc,
                entry,
                reviewed,
                taxon,
                primary,
                synonyms,
                name,
                length,
                ver,
                hgnc,
                ncbi,
                ensembl,
            ) = row.fields
            ids = hgnc.split("|") if hgnc else []
            if not (
                ACCESSION.fullmatch(acc)
                and entry
                and name
                and reviewed == "true"
                and taxon == "9606"
                and 0 < int(length) < 2**31
                and (not ver or 0 < int(ver) < 2**31)
                and all(HGNC.fullmatch(g) for g in ids)
            ):
                raise ValueError
        except ValueError:
            counts.issue(row, key, "rejected", "Invalid UniProt fields")
            continue
        if acc in proteins:
            counts.issue(row, acc, "duplicate", "Duplicate UniProt accession")
            continue
        counts.accepted(acc in existing)
        proteins[acc] = (
            acc,
            entry,
            True,
            name,
            int(length),
            species,
            int(ver) if ver else None,
            batch,
            batch,
        )
        primaries = [s.strip() for s in primary.split(";")]
        synonym_groups = [v.split() for v in synonyms.split(";")]
        for gene in ids:
            labels = symbols[acc][gene]
            if len(labels) > 1:
                labels = labels.intersection(primaries)
            symbol = (
                next(iter(labels))
                if len(labels) == 1
                else (primaries[0] if len(ids) == len(primaries) == 1 else "")
            )
            if not symbol:
                continue
            if gene in genes and genes[gene] != symbol:
                raise ValueError(f"Conflicting gene symbols for {gene}")
            genes[gene] = symbol
            links.add((gene, acc, "hgnc_xref"))
            aliases.update(((gene, symbol, "symbol"), (gene, gene, "hgnc_id")))
            if symbol in primaries:
                links.add((gene, acc, "uniprot_gene_name"))
            aliases.update(
                (gene, v, "synonym")
                for v in gene_synonyms(symbol, primaries, synonym_groups, len(ids) == 1)
            )
            if len(ids) == 1:
                aliases.update((gene, v, "ncbi_gene_id") for v in ncbi.split("|") if v)
                aliases.update(
                    (gene, v, "ensembl_gene_id") for v in ensembl.split("|") if v
                )
    copy_rows(
        conn,
        "new_p",
        "accession text,entry_name text,reviewed boolean,protein_name text,seq_length int,species_id bigint,entry_version int,first_batch_id bigint,last_batch_id bigint",
        proteins.values(),
    )
    copy_rows(conn, "new_g", "stable_id text,symbol text", sorted(genes.items()))
    copy_rows(
        conn, "new_alias", "stable_id text,alias text,alias_type text", sorted(aliases)
    )
    copy_rows(
        conn,
        "new_link",
        "stable_id text,accession text,mapping_source text",
        sorted(links),
    )
    conn.execute("""INSERT INTO ref.protein(accession,entry_name,reviewed,protein_name,seq_length,species_id,entry_version,first_batch_id,last_batch_id)
        SELECT * FROM new_p ON CONFLICT(accession) DO UPDATE SET entry_name=excluded.entry_name,
        reviewed=excluded.reviewed,protein_name=excluded.protein_name,seq_length=excluded.seq_length,
        species_id=excluded.species_id,entry_version=excluded.entry_version,is_active=true,last_batch_id=excluded.last_batch_id""")
    conn.execute(
        """INSERT INTO ref.gene(stable_id,symbol,id_namespace,species_id,first_batch_id,last_batch_id)
        SELECT stable_id,symbol,'HGNC',%s,%s,%s FROM new_g ON CONFLICT(id_namespace,stable_id)
        DO UPDATE SET symbol=excluded.symbol,is_active=true,last_batch_id=excluded.last_batch_id""",
        (species, batch, batch),
    )
    conn.execute(
        """INSERT INTO ref.gene_alias(gene_id,alias,alias_type,source,batch_id)
        SELECT DISTINCT ON (g.gene_id,upper(a.alias),a.alias_type) g.gene_id,a.alias,a.alias_type,'uniprot',%s
        FROM new_alias a JOIN ref.gene g USING(stable_id) WHERE g.id_namespace='HGNC'
        ORDER BY g.gene_id,upper(a.alias),a.alias_type,a.alias COLLATE "C"
        ON CONFLICT(gene_id,alias_norm,alias_type) DO UPDATE SET alias=excluded.alias,source=excluded.source,batch_id=excluded.batch_id""",
        (batch,),
    )
    conn.execute(
        """INSERT INTO ref.gene_protein SELECT g.gene_id,p.protein_id,l.mapping_source,%s FROM new_link l
        JOIN ref.gene g USING(stable_id) JOIN ref.protein p USING(accession) WHERE g.id_namespace='HGNC'
        ON CONFLICT(gene_id,protein_id,mapping_source) DO UPDATE SET batch_id=excluded.batch_id""",
        (batch,),
    )
    for table in ("gene_alias", "gene_protein"):
        conn.execute(
            f"""DELETE FROM ref.{table} x USING etl.import_batch b WHERE x.batch_id=b.batch_id
            AND b.source='uniprot' AND x.batch_id<>%s""",
            (batch,),
        )
    for table in ("gene", "protein"):
        retired = conn.execute(
            f"""UPDATE ref.{table} x SET is_active=false,last_batch_id=%s FROM etl.import_batch b
            WHERE x.last_batch_id=b.batch_id AND b.source='uniprot' AND x.is_active AND x.last_batch_id<>%s""",
            (batch, batch),
        )
        if table == "protein":
            counts.retired = retired.rowcount


def verify_genes(conn, files, counts):
    mapped = set(
        conn.execute("""SELECT g.stable_id,g.symbol,p.accession FROM ref.gene g
        JOIN ref.gene_protein gp USING(gene_id) JOIN ref.protein p USING(protein_id)
        WHERE g.is_active AND p.is_active AND gp.mapping_source='hgnc_xref'""")
    )
    seen = set()
    for row in files[GENES]:
        fields = row.fields
        key = fields[0] if fields else ""
        if (
            len(fields) != 3
            or not HGNC.fullmatch(key)
            or not fields[1]
            or not ACCESSION.fullmatch(fields[2])
        ):
            counts.issue(row, key, "rejected", "Invalid HGNC mapping fields")
        elif fields not in mapped:
            counts.issue(row, key, "unmapped", "HGNC/symbol/accession mapping absent")
        elif fields in seen:
            counts.issue(row, key, "duplicate", "Duplicate HGNC mapping")
        else:
            seen.add(fields)
            counts.unchanged += 1
