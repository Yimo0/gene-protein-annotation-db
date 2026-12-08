import csv
import gzip
from collections import Counter
from io import StringIO
from types import SimpleNamespace

import pytest
import requests

from etl import fetch as network
from etl.cli import main
from etl.manifest import GAF, OBO, RAW_MANIFEST, UNIPROT, read_json, sha256
from etl.parsers import gaf, obo
from etl.subset import select_genes, subset

from .test_parsers import TINY_OBO, gaf_line, uniprot_data

RELEASE = "2026-08-05"
GAF_PATH = "annotations/gaf/HUMAN-uniprot.gaf.gz"
GAF_URL = f"{network.ARCHIVE}/{RELEASE}/{GAF_PATH}"
OBO_URL = f"{network.ARCHIVE}/{RELEASE}/ontology/go-basic.obo"
GAF_HEADERS = [
    "!gaf-version: 2.2",
    "!go-version: http://purl.obolibrary.org/obo/go/releases/2026-07-26/go.owl",
    "!date-generated: 2026-07-28 19:42",
    "!preserve this comment verbatim",
]


@pytest.fixture
def official_files(monkeypatch):
    isoform = gaf_line(
        with_from="UniProtKB:X,GO:0006281|UniProtKB:Y",
        extension="part_of(GO:1000003)",
        form="UniProtKB:P00001-2",
    )
    gaf_lines = [
        *GAF_HEADERS,
        isoform,
        gaf_line(
            accession="P00001-3",
            go_id="GO:1000002",
            relation="NOT|enables",
            evidence="IEA",
        ),
        gaf_line(
            go_id="GO:0006281",
            form="UniProtKB:P00001",
            taxon="taxon:9606|taxon:10090",
            extension="part_of(GO:1000002)",
        ),
        gaf_line(db="ComplexPortal"),
        gaf_line(accession="P99999"),
        gaf_line(taxon="taxon:10090|taxon:9606"),
        isoform,
    ]
    stream_headers = {
        "X-UniProt-Release": "2026_04",
        "X-UniProt-Release-Date": "04-November-2026",
    }
    data = {
        network.STREAM_URL: (200, uniprot_data().encode(), stream_headers),
        network.COUNT_URL: (200, b"", {**stream_headers, "X-Total-Results": "2"}),
        network.RELEASE_POINTER: (200, RELEASE.encode(), {}),
        GAF_URL: (
            200,
            gzip.compress(("\n".join(gaf_lines) + "\n").encode(), mtime=0),
            {},
        ),
        OBO_URL: (200, TINY_OBO.encode(), {}),
    }
    calls = Counter()

    def get(session, url, *, stream, timeout):
        assert session.headers["User-Agent"] == "gpdb-course-project/0.1"
        assert stream and all(v > 0 for v in timeout)
        calls[url] += 1
        status, payload, headers = data[url]
        response = requests.Response()
        response.status_code, response.url = status, url
        response.headers.update(headers)
        response._content, response._content_consumed = payload, True
        return response

    monkeypatch.setattr(requests.Session, "get", get)
    monkeypatch.setattr(network.time, "sleep", lambda _: None)
    return data, calls


def test_fetch_resume_count_provenance_and_cache_integrity(tmp_path, official_files):
    data, calls = official_files
    raw = tmp_path / "raw"
    network.fetch(raw)
    before = dict(calls)
    first = (raw / RAW_MANIFEST).read_bytes()
    manifest = read_json(raw / RAW_MANIFEST)
    uniprot = manifest["files"][UNIPROT]
    assert uniprot["response_headers"]["X-Total-Results"] is None
    assert uniprot["result_count_check"]["response_headers"]["X-Total-Results"] == "2"
    assert manifest["go_release"] == RELEASE
    assert all(calls[url] == 1 for url in data)
    network.fetch(raw)
    assert calls == before and (raw / RAW_MANIFEST).read_bytes() == first
    # Same-length corruption must be detected. Only the damaged file is fetched again.
    (raw / OBO).write_bytes(b"!" * len(data[OBO_URL][1]))
    network.fetch(raw)
    assert calls[OBO_URL] == 2 and calls[network.STREAM_URL] == calls[GAF_URL] == 1
    assert sha256(raw / OBO) == manifest["files"][OBO]["sha256"]
    (raw / OBO).write_bytes(b"corrupt")
    data[OBO_URL] = (200, TINY_OBO.replace("unrelated", "changed").encode(), {})
    with pytest.raises(ValueError, match="differs from pinned"):
        network.fetch(raw)
    assert (raw / OBO).read_bytes() == b"corrupt"
    assert (
        read_json(raw / RAW_MANIFEST)["files"][OBO]["sha256"]
        == manifest["files"][OBO]["sha256"]
    )
    assert not list(raw.glob("*.part"))


def test_go_fallback_preserves_official_url_release_and_reason(
    tmp_path, official_files
):
    data, calls = official_files
    current = f"{network.CURRENT}/{GAF_PATH}"
    data[current] = data[GAF_URL]
    data[GAF_URL] = (404, b"", {})
    network.fetch(tmp_path)
    record = read_json(tmp_path / RAW_MANIFEST)["files"][GAF]
    assert record["go_location"] == "current" and "404" in record["fallback_reason"]
    assert record["source_url"] == current and record["source_version"] == RELEASE
    assert calls[GAF_URL] == calls[current] == 1
    assert network.go_path(GAF, "2026-05-19") == "annotations/goa_human.gaf.gz"


def test_unknown_archive_date_records_versions_from_current_files(
    tmp_path, official_files
):
    data, calls = official_files
    data[network.RELEASE_POINTER] = (404, b"", {})
    data[f"{network.CURRENT}/{GAF_PATH}"] = data[GAF_URL]
    data[f"{network.CURRENT}/ontology/go-basic.obo"] = data[OBO_URL]
    network.fetch(tmp_path)
    manifest = read_json(tmp_path / RAW_MANIFEST)
    assert (
        manifest["go_release"] is None and "404" in manifest["go_release_lookup_error"]
    )
    gaf_metadata = manifest["files"][GAF]
    assert gaf_metadata["source_version"] == "2026-07-28 19:42"
    assert (
        gaf_metadata["go_location"] == "current"
        and gaf_metadata["current_release"] is None
    )
    assert manifest["files"][OBO]["source_version"] == "releases/2026-07-26"
    assert not calls[GAF_URL] and not calls[OBO_URL]


def test_new_inputs_require_a_new_snapshot_id(tmp_path, official_files):
    data, _ = official_files
    network.fetch(tmp_path / "raw")
    subset(tmp_path, RELEASE)
    published = tmp_path / "snapshot" / RELEASE
    original = {p.name: sha256(p) for p in published.iterdir()}
    headers = data[network.STREAM_URL][2]
    data[network.STREAM_URL] = (
        200,
        uniprot_data().replace("Test protein", "Updated name").encode(),
        headers,
    )
    updated = tmp_path / "next" / "raw"
    network.fetch(updated)
    # Present separately fetched inputs to the same publisher, keeping the published date intact.
    for name in (UNIPROT, RAW_MANIFEST):
        (updated / name).replace(tmp_path / "raw" / name)
    with pytest.raises(ValueError, match="choose another --snapshot-id"):
        subset(tmp_path, RELEASE)
    assert {p.name: sha256(p) for p in published.iterdir()} == original
    newer = subset(tmp_path, "2026-12-09")
    assert (
        newer["files"]["uniprot_entries.tsv.gz"]["file_sha256"]
        != original["uniprot_entries.tsv.gz"]
    )


def test_transient_failure_is_bounded_and_resume_does_not_redownload_tsv(
    tmp_path, official_files
):
    data, calls = official_files
    original = data[network.COUNT_URL]
    data[network.COUNT_URL] = (503, b"", {})
    with pytest.raises(requests.HTTPError):
        network.fetch(tmp_path)
    assert calls[network.COUNT_URL] == 3 and calls[network.STREAM_URL] == 1
    assert read_json(tmp_path / RAW_MANIFEST)["files"][UNIPROT]["tsv_row_count"] == 2
    data[network.COUNT_URL] = original
    network.fetch(tmp_path)
    assert calls[network.STREAM_URL] == 1 and calls[network.COUNT_URL] == 4


def test_reject_mismatched_current_ontology_and_gaf(tmp_path, official_files):
    data, _ = official_files
    data[OBO_URL] = (200, TINY_OBO.replace("2026-07-26", "2026-09-12").encode(), {})
    with pytest.raises(ValueError, match="GAF references"):
        network.fetch(tmp_path / "raw")
    assert OBO not in read_json(tmp_path / "raw" / RAW_MANIFEST)["files"]
    with pytest.raises(ValueError, match="checksum"):
        subset(tmp_path, RELEASE)
    assert not (tmp_path / "snapshot" / RELEASE).exists()


def test_offline_subset_round_trip_integrity_and_quality(tmp_path, official_files):
    _, calls = official_files
    network.fetch(tmp_path / "raw")
    before = dict(calls)
    manifest = subset(tmp_path, RELEASE)
    out = tmp_path / "snapshot" / RELEASE
    files = manifest["files"]
    q = manifest["quality"]
    assert (
        q["filtered_non_uniprotkb_rows"],
        q["filtered_other_taxon_rows"],
        q["filtered_non_candidate_rows"],
    ) == (1, 1, 1)
    assert (
        q["raw_gaf_rows"],
        q["selected_gaf_rows"],
        q["form_id_rows"],
        q["isoform_rows"],
    ) == (7, 4, 3, 3)
    assert (
        q["not_rows"],
        q["iea_fraction"],
        q["obsolete_term_rows"],
        q["alt_id_rows"],
    ) == (1, 0.25, 1, 2)
    assert (
        q["obsolete_context_term_rows"],
        q["any_obsolete_term_rows"],
        q["canonical_form_id_rows"],
    ) == (1, 2, 1)
    assert (
        q["selected_proteins"],
        q["selected_hgnc_genes"],
        q["proteins_without_hgnc"],
        q["proteins_without_gaf_rows"],
    ) == (2, 2, 1, 1)
    assert manifest["selection"]["decision"] == "all_below_450"
    with gzip.open(out / "goa_subset.gaf.gz", "rt", encoding="utf-8") as stream:
        lines = stream.read().splitlines()
    records = [gaf.parse_line(v) for v in lines[len(GAF_HEADERS) :]]
    assert lines[: len(GAF_HEADERS)] == GAF_HEADERS
    assert len(records) == 4 and len({r.fields for r in records}) == 3
    assert any(
        r.go_id == "GO:1999999" and r.extension == "part_of(GO:1000003)"
        for r in records
    )
    with gzip.open(
        out / "go_terms.tsv.gz", "rt", encoding="utf-8", newline=""
    ) as stream:
        terms = {r["go_id"]: r for r in csv.DictReader(stream, delimiter="\t")}
    assert set(terms) == {
        "GO:0008150",
        "GO:0006281",
        "GO:1000001",
        "GO:1000002",
        "GO:1000003",
    }
    assert terms["GO:1000001"]["alt_ids"] == "GO:1999999"
    with gzip.open(
        out / "go_term_edges.tsv.gz", "rt", encoding="utf-8", newline=""
    ) as stream:
        assert set(map(tuple, list(csv.reader(stream, delimiter="\t"))[1:])) == {
            ("GO:0006281", "GO:0008150", "is_a"),
            ("GO:1000001", "GO:0006281", "part_of"),
            ("GO:1000003", "GO:0008150", "is_a"),
        }
    assert (out / "gene_list.tsv").read_text().splitlines()[1:] == [
        "HGNC:1\tA\tP00001",
        "HGNC:2\tB\tP00001",
    ]
    for name, record in files.items():
        assert record["file_sha256"] == sha256(out / name)
        assert record["raw_sha256"] == sha256(tmp_path / "raw" / record["raw_file"])
        assert (out / name).stat().st_size == record["byte_count"]
        if name.endswith(".gz"):
            header = (out / name).read_bytes()[:10]
            assert header[4:8] == bytes(4) and not header[3] & 0x08
    hashes = {path.name: sha256(path) for path in out.iterdir()}
    (out / "gene_list.tsv").write_bytes(b"broken")
    assert subset(tmp_path, RELEASE) == manifest
    assert {p.name: sha256(p) for p in out.iterdir()} == hashes
    assert calls == before
    # A failed rebuild cannot disturb the published snapshot.
    (tmp_path / "raw" / GAF).write_bytes(b"broken")
    with pytest.raises(ValueError, match="checksum"):
        subset(tmp_path, RELEASE)
    assert {p.name: sha256(p) for p in out.iterdir()} == hashes


@pytest.mark.parametrize(
    ("n", "decision"),
    [
        (449, "all_below_450"),
        (450, "all_within_450_550"),
        (550, "all_within_450_550"),
        (551, "top_500_above_550"),
    ],
)
def test_gene_count_boundaries_and_experimental_ranking(n, decision):
    entries = {
        f"ACC{i}": SimpleNamespace(hgnc=[(f"HGNC:{i}", f"G{i}")])
        for i in range(1, n + 1)
    }
    ontology = obo.parse_ontology(StringIO(TINY_OBO))
    rows = [
        gaf.parse_line(gaf_line(accession="ACC551", evidence="HTP")),
        gaf.parse_line(gaf_line(accession="ACC550", relation="NOT|involved_in")),
        gaf.parse_line(gaf_line(accession="ACC549", evidence="IEA")),
    ]
    proteins, genes, chosen = select_genes(entries, rows, ontology)
    assert chosen == decision
    if n > 550:
        assert len(genes) == 500 and "HGNC:551" in genes and "HGNC:499" in genes
        assert not {"HGNC:500", "HGNC:549", "HGNC:550"} & genes
        assert select_genes(dict(reversed(entries.items())), rows[::-1], ontology) == (
            proteins,
            genes,
            chosen,
        )
    else:
        assert len(proteins) == len(genes) == n


@pytest.mark.parametrize("command", ["load", "rollback", "report"])
def test_database_cli_requires_target(command):
    with pytest.raises(SystemExit) as err:
        main([command])
    assert err.value.code != 0
