import { http, HttpResponse } from 'msw'
import { annotations, entries, geneRef, matchGenes, meta, terms } from './fixtures'
import type { GeneDetail, ProteinDetail } from '../api/types'
import {
  badQuery,
  base,
  enumQuery,
  handler,
  invalid,
  missing,
  paginate,
  positiveId,
  readable,
} from './service'

const aspects = ['P', 'F', 'C'] as const
const categories = [
  'experimental',
  'high_throughput',
  'phylogenetic',
  'computational',
  'author',
  'curator',
  'electronic',
] as const

export const catalogHandlers = [
  http.get(
    base + '/health',
    handler(() => HttpResponse.json({ status: 'ok', db: 'ok' })),
  ),
  http.get(
    base + '/meta',
    handler(() => HttpResponse.json(meta)),
  ),
  http.get(
    base + '/genes',
    handler(({ query }) => {
      const term = query.get('q')?.trim() || badQuery('请输入检索词')
      const hits = matchGenes(term, enumQuery(query, 'match', ['exact', 'prefix']) === 'prefix')
      return HttpResponse.json({ ...paginate(hits, query), ambiguous: hits.length > 1 })
    }),
  ),
  http.get(
    base + '/genes/:id',
    handler(({ params, user, db }) => {
      const gene = entries.find((g) => g.stable_id === params.id) ?? missing('基因')
      const { accession, protein_name, reviewed, mapping_sources } = gene.protein
      return HttpResponse.json<GeneDetail>({
        ...geneRef(gene),
        id_namespace: 'HGNC',
        taxon_id: 9606,
        full_name: gene.full_name,
        aliases: gene.aliases,
        proteins: [{ accession, protein_name, reviewed, mapping_sources }],
        gene_sets: db.sets
          .filter((s) => s.owner_id === user?.user_id && s.members.some((m) => m.gene_id === gene.gene_id))
          .map((s) => ({ set_id: s.set_id, name: s.name })),
      })
    }),
  ),
  http.get(
    base + '/go-terms',
    handler(({ query }) => {
      const q = query.get('q')?.trim().toLowerCase() || badQuery('请输入 GO 术语或名称前缀')
      const aspect = enumQuery(query, 'aspect', aspects)
      const found = terms.filter(
        (t) =>
          (t.go_id.toLowerCase().startsWith(q) || t.name.toLowerCase().startsWith(q)) &&
          (!aspect || t.aspect === aspect),
      )
      return HttpResponse.json(
        paginate(
          found.map((t) => ({
            ...t,
            n_proteins: new Set(
              annotations.filter((a) => !a.is_not && a.go_id === t.go_id).map((a) => a.accession),
            ).size,
          })),
          query,
        ),
      )
    }),
  ),
  http.get(
    base + '/proteins',
    handler(({ query }) => {
      const raw = query.get('go_all') || badQuery('缺少 go_all')
      const ids = raw.split(',')
      if (ids.length !== 2 || ids[0] === ids[1] || ids.some((id) => !/^GO:\d{7}$/.test(id)))
        invalid('需要两个不同的 GO 标识符')
      const category = enumQuery(query, 'evidence_category', categories)
      const hits = entries.flatMap((g) => {
        const rows = annotations.filter(
          (a) =>
            !a.is_not &&
            a.accession === g.protein.accession &&
            (!category || a.evidence_category === category),
        )
        const evidence_per_term = Object.fromEntries(
          ids.map((id) => [id, [...new Set(rows.filter((a) => a.go_id === id).map((a) => a.evidence_code))]]),
        )
        return ids.every((id) => evidence_per_term[id].length)
          ? [
              {
                accession: g.protein.accession,
                protein_name: g.protein.protein_name,
                genes: [geneRef(g)],
                evidence_per_term,
              },
            ]
          : []
      })
      return HttpResponse.json(paginate(hits, query))
    }),
  ),
  http.get(
    base + '/proteins/:id',
    handler(({ params }) => {
      const g = entries.find((g) => g.protein.accession === params.id) ?? missing('蛋白质')
      const rows = annotations.filter((a) => !a.is_not && a.accession === params.id)
      const count = (aspect: string) => rows.filter((a) => a.aspect === aspect).length
      const { protein_id, accession, protein_name, entry_name, reviewed, seq_length } = g.protein
      return HttpResponse.json<ProteinDetail>({
        protein_id,
        accession,
        protein_name,
        entry_name,
        reviewed,
        seq_length,
        taxon_id: 9606,
        entry_version: 1,
        genes: [geneRef(g)],
        summary: {
          n_annotations: rows.length,
          n_go_terms: new Set(rows.map((a) => a.go_id)).size,
          n_experimental: rows.filter((a) => a.evidence_category === 'experimental').length,
          n_p: count('P'),
          n_f: count('F'),
          n_c: count('C'),
        },
      })
    }),
  ),
  http.get(
    base + '/proteins/:id/annotations',
    handler(({ params, query }) => {
      if (!entries.some((g) => g.protein.accession === params.id)) missing('蛋白质')
      const aspect = enumQuery(query, 'aspect', aspects)
      const category = enumQuery(query, 'evidence_category', categories)
      const includeNot = enumQuery(query, 'include_not', ['true', 'false']) === 'true'
      const code = query.get('evidence_code')
      if (code === '') badQuery('证据代码不能为空')
      const rows = annotations.flatMap(({ accession, ...row }) =>
        accession === params.id &&
        (!row.is_not || includeNot) &&
        (!aspect || row.aspect === aspect) &&
        (!category || row.evidence_category === category) &&
        (!code || row.evidence_code === code)
          ? [row]
          : [],
      )
      return HttpResponse.json(paginate(rows, query))
    }),
  ),
  http.get(
    base + '/stats/annotations',
    handler((c) => {
      const key =
        enumQuery(c.query, 'group_by', ['aspect', 'evidence_category', 'evidence_code'] as const) ?? 'aspect'
      const set = c.query.has('set_id') ? readable(c, positiveId(c.query.get('set_id'))) : null
      const allowed =
        set &&
        new Set(
          entries
            .filter((g) => set.members.some((m) => m.gene_id === g.gene_id))
            .map((g) => g.protein.accession),
        )
      const groups = new Map<string, { proteins: Set<string>; n_annotations: number }>()
      for (const row of annotations) {
        if (row.is_not || (allowed && !allowed.has(row.accession))) continue
        const group = groups.get(row[key]) ?? { proteins: new Set<string>(), n_annotations: 0 }
        group.proteins.add(row.accession)
        group.n_annotations++
        groups.set(row[key], group)
      }
      return HttpResponse.json({
        items: [...groups].map(([group, val]) => ({
          group,
          n_proteins: val.proteins.size,
          n_annotations: val.n_annotations,
        })),
      })
    }),
  ),
]
