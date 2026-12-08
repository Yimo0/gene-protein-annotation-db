import type {
  Annotation,
  Aspect,
  Batch,
  BatchSource,
  EvidenceCategory,
  GeneAlias,
  GeneHit,
  GeneRef,
  GoTerm,
  Issue,
  Meta,
  ProteinRef,
} from '../api/types'

const snapshot = 'demo-2026-12-08'

interface Entry extends GeneRef {
  full_name: string
  aliases: GeneAlias[]
  protein: ProteinRef & { protein_id: number; entry_name: string; seq_length: number }
}

function entry(
  gene_id: number,
  hgnc: number,
  symbol: string,
  full_name: string,
  accession: string,
  protein_name: string,
  entry_name: string,
  seq_length: number,
  ncbi: string,
  ensembl: string,
  synonyms: string[],
): Entry {
  return {
    gene_id,
    stable_id: 'HGNC:' + hgnc,
    symbol,
    full_name,
    aliases: [
      ...synonyms.map((alias) => ({
        alias,
        alias_type: 'synonym' as const,
        source: ['REPAIR', 'DEMO_REPAIR'].includes(alias) ? 'Mock' : 'HGNC',
      })),
      { alias: ncbi, alias_type: 'ncbi_gene_id', source: 'NCBI Gene' },
      { alias: ensembl, alias_type: 'ensembl_gene_id', source: 'Ensembl' },
    ],
    protein: {
      protein_id: gene_id + 10,
      accession,
      protein_name,
      entry_name,
      seq_length,
      reviewed: true,
      mapping_sources: ['hgnc_xref', 'uniprot_gene_name'],
    },
  }
}

// DEMO_REPAIR is the mini fixture alias. REPAIR also resolves in mock searches.
export const entries = [
  entry(
    1,
    1100,
    'BRCA1',
    'BRCA1 DNA repair associated',
    'P38398',
    'Breast cancer type 1 susceptibility protein',
    'BRCA1_HUMAN',
    1863,
    '672',
    'ENSG00000012048',
    ['RNF53', 'FANCS', 'REPAIR', 'DEMO_REPAIR'],
  ),
  entry(
    2,
    9817,
    'RAD51',
    'RAD51 recombinase',
    'Q06609',
    'DNA repair protein RAD51 homolog 1',
    'RAD51_HUMAN',
    339,
    '5888',
    'ENSG00000051180',
    ['FANCR', 'RAD51A', 'REPAIR'],
  ),
  entry(
    3,
    795,
    'ATM',
    'ATM serine/threonine kinase',
    'Q13315',
    'Serine-protein kinase ATM',
    'ATM_HUMAN',
    3056,
    '472',
    'ENSG00000149311',
    ['AT1', 'ATA'],
  ),
  entry(
    4,
    1101,
    'BRCA2',
    'BRCA2 DNA repair associated',
    'P51587',
    'Breast cancer type 2 susceptibility protein',
    'BRCA2_HUMAN',
    3418,
    '675',
    'ENSG00000139618',
    ['FANCD1', 'DEMO_REPAIR'],
  ),
  entry(
    5,
    9816,
    'RAD50',
    'RAD50 double strand break repair protein',
    'Q92878',
    'DNA repair protein RAD50',
    'RAD50_HUMAN',
    1312,
    '10111',
    'ENSG00000113522',
    ['NBSLD'],
  ),
  entry(
    6,
    7320,
    'MRE11',
    'MRE11 homolog, double strand break repair nuclease',
    'P49959',
    'Double-strand break repair protein MRE11',
    'MRE11_HUMAN',
    708,
    '4361',
    'ENSG00000020922',
    ['MRE11A'],
  ),
  entry(
    7,
    9824,
    'RAD52',
    'RAD52 homolog, DNA repair protein',
    'P43351',
    'DNA repair protein RAD52 homolog',
    'RAD52_HUMAN',
    418,
    '5893',
    'ENSG00000002016',
    ['RAD52A'],
  ),
]

export const geneRef = ({ gene_id, stable_id, symbol }: GeneRef): GeneRef => ({ gene_id, stable_id, symbol })

const matchPriority: Record<GeneHit['match_type'], number> = {
  symbol: 1,
  hgnc_id: 2,
  ncbi_gene_id: 3,
  ensembl_gene_id: 4,
  accession: 5,
  previous_symbol: 6,
  synonym: 7,
}
export function matchGenes(q: string, prefix = false): GeneHit[] {
  const term = q.trim().toUpperCase()
  // Q1 prefers exact hits before prefix hits, then ranks the identifier namespaces.
  const rank = (value: string, type: GeneHit['match_type']) =>
    (value.toUpperCase() === term ? 0 : 10) + matchPriority[type]
  const hits = entries.flatMap((gene) => {
    const fields: { value: string; type: GeneHit['match_type'] }[] = [
      { value: gene.symbol, type: 'symbol' },
      { value: gene.stable_id, type: 'hgnc_id' },
      { value: gene.protein.accession, type: 'accession' },
      ...gene.aliases.map((a) => ({ value: a.alias, type: a.alias_type })),
    ]
    const matches = (value: string) =>
      prefix ? value.toUpperCase().startsWith(term) : value.toUpperCase() === term
    const hit = fields
      .filter((f) => matches(f.value))
      .sort(
        (a, b) =>
          rank(a.value, a.type) - rank(b.value, b.type) ||
          a.value.length - b.value.length ||
          a.value.localeCompare(b.value),
      )[0]
    return hit
      ? [
          {
            ...geneRef(gene),
            full_name: gene.full_name,
            matched_term: hit.value,
            match_type: hit.type,
            n_proteins: 1,
          },
        ]
      : []
  })
  return hits.sort(
    (a, b) =>
      rank(a.matched_term, a.match_type) - rank(b.matched_term, b.match_type) ||
      a.symbol.localeCompare(b.symbol) ||
      a.gene_id - b.gene_id,
  )
}

export const terms: Omit<GoTerm, 'n_proteins'>[] = [
  { go_id: 'GO:0006281', name: 'DNA repair', aspect: 'P' },
  { go_id: 'GO:0005634', name: 'nucleus', aspect: 'C' },
  { go_id: 'GO:0000724', name: 'double-strand break repair via homologous recombination', aspect: 'P' },
  { go_id: 'GO:0003677', name: 'DNA binding', aspect: 'F' },
  { go_id: 'GO:0004672', name: 'protein kinase activity', aspect: 'F' },
]

export interface MockAnnotation extends Annotation {
  accession: string
}
const evidence: Record<string, EvidenceCategory> = {
  IDA: 'experimental',
  IMP: 'experimental',
  IEA: 'electronic',
  TAS: 'author',
  IBA: 'phylogenetic',
}
const relations: Record<Aspect, string> = { P: 'involved_in', C: 'located_in', F: 'enables' }
const annotationRows: [number, number, string, string, boolean?][] = [
  [1, 0, 'IMP', 'PMID:10500184'],
  [1, 0, 'IEA', 'GO_REF:0000002'],
  [1, 1, 'IDA', 'PMID:7894491'],
  [1, 2, 'IMP', 'PMID:10500184'],
  [1, 4, 'IDA', 'GO_REF:0000024', true],
  [2, 0, 'IDA', 'PMID:7545956'],
  [2, 1, 'IDA', 'PMID:7545956'],
  [2, 2, 'IMP', 'PMID:7545956'],
  [2, 3, 'IEA', 'GO_REF:0000002'],
  [3, 0, 'TAS', 'PMID:7792600'],
  [3, 1, 'IDA', 'PMID:7792600'],
  [3, 4, 'IDA', 'PMID:7792600'],
  [4, 0, 'IMP', 'PMID:10500184'],
  [4, 2, 'IEA', 'GO_REF:0000002'],
  [4, 1, 'IBA', 'GO_REF:0000033'],
  [5, 0, 'IMP', 'GO_REF:0000024'],
  [5, 3, 'IEA', 'GO_REF:0000002'],
  [6, 0, 'IMP', 'GO_REF:0000024'],
  [7, 2, 'IEA', 'GO_REF:0000002'],
  [7, 3, 'IDA', 'GO_REF:0000024'],
]
export const annotations: MockAnnotation[] = annotationRows.map(
  ([gene, term, code, reference, is_not], i) => ({
    accession: entries[gene - 1].protein.accession,
    annotation_id: i + 1,
    go_id: terms[term].go_id,
    go_name: terms[term].name,
    aspect: terms[term].aspect,
    relation: relations[terms[term].aspect],
    is_not: Boolean(is_not),
    evidence_code: code,
    evidence_category: evidence[code],
    reference,
    with_from: code === 'IEA' ? 'InterPro:IPR001900' : null,
    assigned_by: code === 'IEA' ? 'InterPro' : 'UniProt',
    annotation_date: '2025-09-08',
    source_version: '2025-09-08',
    batch_id: 11,
  }),
)

export const issues: Issue[] = [
  {
    line_no: 21,
    source_id: 'DEMO_UNMAPPED',
    issue_type: 'unmapped',
    reason: '当前快照未找到对应的 UniProt accession',
  },
  { line_no: 22, source_id: 'P38398', issue_type: 'duplicate', reason: '规范化后的注释与该文件第 3 行重复' },
  { line_no: 23, source_id: 'GO:DEMO', issue_type: 'rejected', reason: 'GO 标识符格式不符合 GO:NNNNNNN' },
]

function batch(
  batch_id: number,
  source: BatchSource,
  file_name: string,
  n: number,
  hasIssues: boolean,
): Batch {
  const count = Number(hasIssues)
  return {
    batch_id,
    source,
    file_name,
    source_url: source === 'uniprot' ? 'https://www.uniprot.org/' : 'https://geneontology.org/',
    source_version: source === 'uniprot' ? '2025_04' : '2025-09-08',
    snapshot_id: snapshot,
    accessed_at: '2026-12-08T02:00:00Z',
    sha256: 'a'.repeat(63) + (hasIssues ? '1' : '2'),
    status: 'succeeded',
    n_read: n + 3 * count,
    n_inserted: n,
    n_unchanged: 0,
    n_duplicate: count,
    n_rejected: count,
    n_unmapped: count,
    n_retired: 0,
    error_message: null,
    started_by: 'maintainer',
    started_at: '2026-12-08T02:00:00Z',
    finished_at: '2026-12-08T02:00:03Z',
  }
}
export const batches = [
  batch(11, 'go_gaf', 'goa_subset.gaf.gz', annotations.length, true),
  batch(10, 'uniprot', 'uniprot_reviewed.tsv.gz', entries.length, false),
]

export function latestSourceVersions(history: Batch[]): Meta {
  const latest = new Map<BatchSource, Batch>()
  const succeeded = history.filter((batch) => batch.status === 'succeeded' && batch.finished_at)
  succeeded.sort((a, b) => Date.parse(b.finished_at!) - Date.parse(a.finished_at!) || b.batch_id - a.batch_id)
  for (const batch of succeeded) {
    if (!latest.has(batch.source)) latest.set(batch.source, batch)
  }
  return Array.from(latest.values(), ({ source, source_version, snapshot_id, batch_id }) => ({
    source,
    source_version,
    snapshot_id,
    batch_id,
  })).sort((a, b) => a.source.localeCompare(b.source))
}

export const meta = latestSourceVersions(batches)
