from io import StringIO

import pytest

from etl.parsers import gaf, obo, uniprot_tsv


def uniprot_data():
    header = "\t".join(uniprot_tsv.FIELDS.values())
    records = [
        (
            "Q00002",
            "TWO_HUMAN",
            "reviewed",
            "9606",
            "",
            "",
            "No mapped gene",
            "17",
            "2",
            "",
            "",
            "",
        ),
        (
            "P00001",
            "ONE_HUMAN",
            "reviewed",
            "9606",
            "B; A",
            "ALIAS1 ALIAS2; OLD",
            "Test protein",
            "123",
            "9",
            '"HGNC:1; A.";"HGNC:2; B. [P00001-2]";',
            "19;20 [P00001-2];",
            '"ENST0000003.1; ENSP0000008.1; ENSG0000001.7. [P00001-2]";',
        ),
    ]
    return header + "\n" + "".join("\t".join(row) + "\n" for row in records)


def gaf_line(
    accession="P00001",
    go_id="GO:1999999",
    relation="involved_in",
    evidence="IDA",
    db="UniProtKB",
    taxon="taxon:9606",
    with_from="",
    extension="",
    form="",
):
    fields = (
        db,
        accession,
        "A",
        relation,
        go_id,
        "PMID:7",
        evidence,
        with_from,
        "P",
        "Test name",
        "ALIAS",
        "protein",
        taxon,
        "20260701",
        "UnitTest",
        extension,
        form,
    )
    return "\t".join(fields)


TINY_OBO = r"""format-version: 1.2
data-version: releases/2026-07-26

[Term]
id: GO:0008150
name: root
namespace: biological_process

[Term]
id: GO:0006281
name: DNA repair
namespace: biological_process
is_a: GO:0008150 ! root

[Term]
id: GO:1000001
name: child
namespace: biological_process
def: "Definition with \"quotes\" and a \\ character." [PMID:7]
alt_id: GO:1999999
relationship: part_of GO:0006281 ! DNA repair
relationship: regulates GO:1000004 ! outside allowed edges

[Typedef]
id: regulates
name: regulates

[Term]
id: GO:1000002
name: obsolete example
namespace: molecular_function
is_obsolete: true
replaced_by: GO:1000001

[Term]
id: GO:1000003
name: context
namespace: cellular_component
is_a: GO:0008150

[Term]
id: GO:1000004
name: unrelated
namespace: biological_process"""


def test_uniprot_reads_full_xrefs_and_preserves_gene_groups():
    missing, mapped = list(uniprot_tsv.parse_entries(StringIO(uniprot_data())))
    assert (missing.hgnc, missing.ensembl_gene_ids) == ((), ())
    assert (mapped.gene_primary, mapped.gene_synonyms) == ("B; A", "ALIAS1 ALIAS2; OLD")
    assert mapped.hgnc == (("HGNC:1", "A"), ("HGNC:2", "B"))
    assert mapped.ncbi_gene_ids == ("19", "20")
    assert mapped.ensembl_gene_ids == ("ENSG0000001",)
    actual = dict(zip(uniprot_tsv.SNAPSHOT_COLUMNS, mapped.snapshot_row(), strict=True))
    assert (actual["entry_name"], actual["seq_length"], actual["entry_version"]) == (
        "ONE_HUMAN",
        123,
        9,
    )
    assert (actual["reviewed"], actual["taxon_id"], actual["hgnc_ids"]) == (
        "true",
        9606,
        "HGNC:1|HGNC:2",
    )


def test_uniprot_detects_a_missing_column_and_unpaired_hgnc():
    with pytest.raises(ValueError, match="columns"):
        list(uniprot_tsv.parse_entries(["Entry\tLength\n"]))
    with pytest.raises(ValueError, match="xref_hgnc_full"):
        uniprot_tsv.hgnc_pairs("HGNC:12;HGNC:13;")


def test_gaf_qualifier_with_from_extension_and_isoform():
    line = gaf_line(
        relation="NOT|acts_upstream_of_or_within_positive_effect",
        with_from="GO:0006281,UniProtKB:X|GO:1000003",
        extension="part_of(GO:1000003)|occurs_in(GO:0006281)",
        form="UniProtKB:P00001-2",
    )
    row = gaf.parse_line(line + "\r\n")
    assert row.is_not and row.relation == "acts_upstream_of_or_within_positive_effect"
    assert row.with_from == (("GO:0006281", "UniProtKB:X"), ("GO:1000003",))
    assert row.extension == "part_of(GO:1000003)|occurs_in(GO:0006281)"
    assert row.isoform_form_id == "UniProtKB:P00001-2"
    assert row.accession == "P00001" and "\t".join(row.fields) == line
    simple = gaf.parse_line(gaf_line(accession="P00001-3"))
    assert simple.accession == "P00001" and simple.fields[1] == "P00001-3"
    assert not simple.is_not and simple.with_from == () and simple.isoform_form_id == ""


@pytest.mark.parametrize(
    "line",
    [
        "short",
        gaf_line(relation="NOT"),
        gaf_line(relation="NOT|"),
        gaf_line(relation="enables|located_in"),
    ],
)
def test_gaf_rejects_malformed_records(line):
    with pytest.raises(ValueError):
        gaf.parse_line(line)


def test_obo_stanzas_escaped_definition_alt_id_and_directed_closure():
    ontology = obo.parse_ontology(StringIO(TINY_OBO))
    term = ontology.terms["GO:1000001"]
    assert term.definition == 'Definition with "quotes" and a \\ character.'
    assert term.parents == (("GO:0006281", "part_of"),)
    assert ontology.primary("GO:1999999") == term.go_id
    assert ontology.ancestors(["GO:1999999"]) == {
        term.go_id,
        "GO:0006281",
        "GO:0008150",
    }
    assert ontology.descendants("GO:0006281") == {"GO:0006281", term.go_id}
    old = ontology.terms["GO:1000002"]
    assert old.aspect == "F" and old.is_obsolete and old.replaced_by == (term.go_id,)
    assert ontology.terms["GO:1000003"].aspect == "C"
    assert len(ontology.terms) == 6
    with pytest.raises(ValueError, match="absent"):
        ontology.ancestors(["GO:7654321"])
