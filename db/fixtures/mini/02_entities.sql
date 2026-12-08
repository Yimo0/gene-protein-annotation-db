INSERT INTO ref.gene (species_id, id_namespace, stable_id, symbol, full_name, first_batch_id, last_batch_id)
SELECT s.species_id, 'HGNC', v.stable_id, v.symbol, v.full_name, 1, 1
FROM (VALUES
    (1, 'HGNC:1100',  'BRCA1',  'BRCA1 DNA repair associated'),
    (2, 'HGNC:1101',  'BRCA2',  'BRCA2 DNA repair associated'),
    (3, 'HGNC:9817',  'RAD51',  'RAD51 recombinase'),
    (4, 'HGNC:795',   'ATM',    'ATM serine/threonine kinase'),
    (5, 'HGNC:882',   'ATR',    'ATR serine/threonine kinase'),
    (6, 'HGNC:12828', 'XRCC1',  'X-ray repair cross complementing 1'),
    (7, 'HGNC:7127',  'MLH1',   'mutL homolog 1'),
    (8, 'HGNC:7325',  'MSH2',   'mutS homolog 2'),
    (9, 'HGNC:270',   'PARP1',  'poly(ADP-ribose) polymerase 1'),
    (10,'HGNC:3433',  'ERCC1',  'ERCC excision repair 1, endonuclease non-catalytic subunit'),
    (11,'HGNC:1787',  'CDKN2A', 'cyclin dependent kinase inhibitor 2A')
) v(ord, stable_id, symbol, full_name)
JOIN ref.species s ON s.taxon_id = 9606 ORDER BY v.ord;

INSERT INTO ref.gene_alias (gene_id, alias, alias_type, source, batch_id) VALUES
    (1, 'DEMO_REPAIR',      'synonym',         'mini',       1),
    (2, 'DEMO_REPAIR',      'synonym',         'mini',       1),
    (1, 'RNF53',           'synonym',         'UniProtKB',  2),
    (2, 'FANCD1',          'synonym',         'UniProtKB',  2),
    (1, '672',             'ncbi_gene_id',    'GeneID',     2),
    (1, 'ENSG00000012048', 'ensembl_gene_id', 'Ensembl',    2),
    (1, 'BRCA1',           'symbol',          'gene_list',  1),
    (2, '675',             'ncbi_gene_id',    'GeneID',     2);

INSERT INTO ref.protein (
    accession, entry_name, reviewed, protein_name, seq_length, species_id, entry_version,
    first_batch_id, last_batch_id
)
SELECT v.accession, v.entry_name, true, v.protein_name, v.seq_length, s.species_id, v.entry_version, 2, 2
FROM (VALUES
    (1, 'P38398', 'BRCA1_HUMAN', 'Breast cancer type 1 susceptibility protein', 1863, 286),
    (2, 'P51587', 'BRCA2_HUMAN', 'Breast cancer type 2 susceptibility protein', 3418, 253),
    (3, 'Q06609', 'RAD51_HUMAN', 'DNA repair protein RAD51 homolog 1',           339, 253),
    (4, 'Q13315', 'ATM_HUMAN',   'Serine-protein kinase ATM',                  3056, 272),
    (5, 'Q13535', 'ATR_HUMAN',   'Serine/threonine-protein kinase ATR',        2644, 222),
    (6, 'P18887', 'XRCC1_HUMAN', 'DNA repair protein XRCC1',                    633, 242),
    (7, 'P40692', 'MLH1_HUMAN',  'DNA mismatch repair protein Mlh1',            756, 255),
    (8, 'P43246', 'MSH2_HUMAN',  'DNA mismatch repair protein Msh2',            934, 258),
    (9, 'P09874', 'PARP1_HUMAN', 'Poly [ADP-ribose] polymerase 1',             1014, 278),
    (10,'P07992', 'ERCC1_HUMAN', 'DNA excision repair protein ERCC-1',         297, 227),
    (11,'P42771', 'CDN2A_HUMAN', 'Cyclin-dependent kinase inhibitor 2A',        156, 253),
    (12,'Q8N726', 'ARF_HUMAN',   'Tumor suppressor ARF',                        132, 202)
) v(ord, accession, entry_name, protein_name, seq_length, entry_version)
JOIN ref.species s ON s.taxon_id = 9606 ORDER BY v.ord;

INSERT INTO ref.gene_protein (gene_id, protein_id, mapping_source, batch_id)
SELECT g.gene_id, p.protein_id, v.source, 2
FROM (VALUES
    ('HGNC:1100',  'P38398', 'hgnc_xref'), ('HGNC:1101',  'P51587', 'hgnc_xref'),
    ('HGNC:9817',  'Q06609', 'hgnc_xref'), ('HGNC:795',   'Q13315', 'hgnc_xref'),
    ('HGNC:882',   'Q13535', 'hgnc_xref'), ('HGNC:12828', 'P18887', 'hgnc_xref'),
    ('HGNC:7127',  'P40692', 'hgnc_xref'), ('HGNC:7325',  'P43246', 'hgnc_xref'),
    ('HGNC:270',   'P09874', 'hgnc_xref'), ('HGNC:3433',  'P07992', 'hgnc_xref'),
    ('HGNC:1787',  'P42771', 'hgnc_xref'), ('HGNC:1787',  'Q8N726', 'hgnc_xref'),
    ('HGNC:1100',  'P38398', 'uniprot_gene_name'), ('HGNC:1787', 'P42771', 'uniprot_gene_name')
) v(hgnc_id, accession, source)
JOIN ref.gene g ON g.id_namespace = 'HGNC' AND g.stable_id = v.hgnc_id
JOIN ref.protein p ON p.accession = v.accession;

INSERT INTO ref.go_term (go_id, name, aspect, ontology_version, batch_id) VALUES
    ('GO:0006281', 'DNA repair',                 'P', 'go-1', 3),
    ('GO:0005634', 'nucleus',                    'C', 'go-1', 3),
    ('GO:0003677', 'DNA binding',                'F', 'go-1', 3),
    ('GO:0006289', 'nucleotide-excision repair', 'P', 'go-1', 3),
    ('GO:0006298', 'mismatch repair',            'P', 'go-1', 3);

-- Two synthetic alternate identifiers are confined to the fixture.
INSERT INTO ref.go_term_alt_id (alt_id, go_id) VALUES
    ('GO:9999901', 'GO:0006281'), ('GO:9999902', 'GO:0005634');
INSERT INTO ref.go_term_relation (child_go_id, parent_go_id, rel_type) VALUES
    ('GO:0006289', 'GO:0006281', 'is_a'), ('GO:0006298', 'GO:0006281', 'is_a');
