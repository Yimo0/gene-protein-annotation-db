def test_alias_to_evidence_and_two_go_terms(api):
    first = api("search_genes", query={"q": "DEMO_REPAIR", "page_size": 1})
    second = api("search_genes", query={"q": "DEMO_REPAIR", "page_size": 1, "page": 2})
    assert all(page["ambiguous"] and page["total"] == 2 for page in (first, second))
    candidates = first["items"] + second["items"]
    assert [(g["symbol"], g["stable_id"]) for g in candidates] == [
        ("BRCA1", "HGNC:1100"),
        ("BRCA2", "HGNC:1101"),
    ]
    single = api("search_genes", query={"q": "rnf53"})
    assert single["total"] == 1 and single["ambiguous"] is False
    hit = single["items"][0]
    assert hit["stable_id"] == candidates[0]["stable_id"]
    assert (hit["matched_term"], hit["match_type"]) == ("RNF53", "synonym")

    gene = api("get_gene", stable_id=hit["stable_id"])
    assert {"RNF53", "DEMO_REPAIR"} <= {a["alias"] for a in gene["aliases"]}
    (linked,) = gene["proteins"]
    assert linked["accession"] == "P38398"
    assert set(linked["mapping_sources"]) == {"hgnc_xref", "uniprot_gene_name"}
    protein = api("get_protein", accession=linked["accession"])
    assert [g["gene_id"] for g in protein["genes"]] == [gene["gene_id"]]
    assert protein["summary"] == {
        "n_annotations": 3,
        "n_go_terms": 2,
        "n_p": 2,
        "n_f": 0,
        "n_c": 1,
        "n_experimental": 2,
    }

    for filters, expected_ids in [
        ({}, {1, 2, 5}),
        ({"aspect": "P"}, {1, 5}),
        ({"evidence_category": "experimental"}, {1, 2}),
        (
            {"aspect": "P", "evidence_category": "electronic", "evidence_code": "IEA"},
            {5},
        ),
        ({"include_not": "true"}, {1, 2, 5, 6}),
        (
            {"aspect": "F", "evidence_category": "experimental", "include_not": "true"},
            {6},
        ),
    ]:
        page = api("list_annotations", accession=protein["accession"], query=filters)
        assert page["total"] == len(expected_ids)
        assert {r["annotation_id"] for r in page["items"]} == expected_ids
        assert {
            r["annotation_id"] for r in page["items"] if r["is_not"]
        } == expected_ids & {6}
        assert all(
            r["source_version"] == "gaf-2" and r["batch_id"] == 5 for r in page["items"]
        )

    terms = [
        api("search_go_terms", query={"q": "DNA repair", "aspect": "P"})["items"][0],
        api("search_go_terms", query={"q": "nucleus", "aspect": "C"})["items"][0],
    ]
    assert [t["go_id"] for t in terms] == ["GO:0006281", "GO:0005634"]
    pair = {"go_all": ",".join(t["go_id"] for t in terms)}
    matches = api("find_proteins_by_go", query=pair)
    assert {p["accession"] for p in matches["items"]} == {"P38398", "P51587", "Q06609"}
    evidence = next(
        p["evidence_per_term"]
        for p in matches["items"]
        if p["accession"] == protein["accession"]
    )
    assert evidence == {"GO:0006281": ["IEA", "IMP"], "GO:0005634": ["IDA"]}
    experimental = api(
        "find_proteins_by_go", query={**pair, "evidence_category": "experimental"}
    )
    assert {p["accession"] for p in experimental["items"]} == {"P38398", "P51587"}
    assert all(
        p["evidence_per_term"] == {"GO:0006281": ["IMP"], "GO:0005634": ["IDA"]}
        for p in experimental["items"]
    )
    groups = api("get_annotation_stats", query={"group_by": "aspect"})["items"]
    assert {r["group"]: r["n_annotations"] for r in groups} == {"P": 9, "C": 5, "F": 2}
