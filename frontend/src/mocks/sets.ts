import { http, HttpResponse } from 'msw'
import type { AddResult, GeneSet } from '../api/types'
import { entries, geneRef, matchGenes } from './fixtures'
import {
  base,
  bodyFields,
  enumQuery,
  positiveId,
  delimited,
  handler,
  invalid,
  MockError,
  missing,
  newSet,
  paginate,
  readable,
  requireUser,
  setSummary,
  type Context,
} from './service'

const route = base + '/gene-sets'
function setInput(
  c: Context,
  old?: Pick<GeneSet, 'set_id' | 'name' | 'description' | 'is_public'>,
): Pick<GeneSet, 'name' | 'description' | 'is_public'> {
  bodyFields(c.body, ['name', 'description', 'is_public'])
  if (old && !Object.keys(c.body).length) invalid('至少提交一个集合字段')
  const user = requireUser(c)
  const input: Record<string, unknown> = { ...old, ...c.body }
  if (typeof input.name !== 'string' || !input.name.trim() || input.name.trim().length > 100)
    return invalid('集合名称应为 1–100 个字符')
  const name = input.name.trim()
  if (c.db.sets.some((s) => s.owner_id === user.user_id && s.name === name && s.set_id !== old?.set_id))
    throw new MockError(409, 'conflict', '你已创建同名集合')
  if (input.is_public !== undefined && typeof input.is_public !== 'boolean') return invalid('集合可见性无效')
  if (input.description != null && typeof input.description !== 'string')
    return invalid('集合描述须为文本或 null')
  return { name, description: input.description ?? null, is_public: input.is_public === true }
}
export const setHandlers = [
  http.get(
    route,
    handler((c) => {
      const mine = enumQuery(c.query, 'scope', ['readable', 'mine']) === 'mine'
      if (mine) requireUser(c)
      const sets = c.db.sets.filter((s) => s.owner_id === c.user?.user_id || (!mine && s.is_public))
      return HttpResponse.json(paginate(sets.map(setSummary), c.query))
    }),
  ),
  http.post(
    route,
    handler((c) => {
      const user = requireUser(c)
      if (user.role !== 'researcher') throw new MockError(403, 'forbidden', '创建集合需要研究者角色')
      const input = setInput(c)
      const set = newSet(c.db.next_set++, user.user_id, input.name, input.description, input.is_public)
      set.created_at = set.updated_at = new Date().toISOString()
      c.db.sets.push(set)
      return HttpResponse.json(setSummary(set), { status: 201 })
    }, true),
  ),
  http.get(
    route + '/compare',
    handler((c) => {
      const a = readable(c, positiveId(c.query.get('a'))).members
      const b = readable(c, positiveId(c.query.get('b'))).members
      const aIds = new Set(a.map((m) => m.gene_id))
      const bIds = new Set(b.map((m) => m.gene_id))
      const groups = {
        intersection: a.filter((m) => bIds.has(m.gene_id)),
        a_minus_b: a.filter((m) => !bIds.has(m.gene_id)),
        b_minus_a: b.filter((m) => !aIds.has(m.gene_id)),
        union: [...a, ...b.filter((m) => !aIds.has(m.gene_id))],
      }
      const op =
        enumQuery(c.query, 'op', ['intersection', 'union', 'a_minus_b', 'b_minus_a'] as const) ??
        'intersection'
      return HttpResponse.json({
        ...paginate(
          groups[op].map(geneRef).sort((x, y) => x.symbol.localeCompare(y.symbol)),
          c.query,
        ),
        counts: {
          a: a.length,
          b: b.length,
          intersection: groups.intersection.length,
          union: groups.union.length,
          a_only: groups.a_minus_b.length,
          b_only: groups.b_minus_a.length,
        },
      })
    }),
  ),
  http.get(
    route + '/:id',
    handler((c) => {
      const set = readable(c, Number(c.params.id))
      const { items, ...page } = paginate(set.members, c.query)
      return HttpResponse.json({ ...setSummary(set), ...page, members: items })
    }),
  ),
  http.patch(
    route + '/:id',
    handler((c) => {
      const set = readable(c, Number(c.params.id), true)
      Object.assign(set, setInput(c, set), { updated_at: new Date().toISOString() })
      return HttpResponse.json(setSummary(set))
    }, true),
  ),
  http.delete(
    route + '/:id',
    handler((c) => {
      const set = readable(c, Number(c.params.id), true)
      c.db.sets = c.db.sets.filter((s) => s.set_id !== set.set_id)
      return new HttpResponse(null, { status: 204 })
    }, true),
  ),
  http.post(
    route + '/:id/members',
    handler((c) => {
      const set = readable(c, Number(c.params.id), true)
      bodyFields(c.body, ['identifiers', 'on_ambiguous'])
      const { identifiers, on_ambiguous = 'skip' } = c.body
      if (
        !Array.isArray(identifiers) ||
        identifiers.length < 1 ||
        identifiers.length > 500 ||
        identifiers.some((v) => typeof v !== 'string' || !v.trim())
      )
        return invalid('每次提交 1–500 个标识符')
      if (on_ambiguous !== 'skip' && on_ambiguous !== 'all') return invalid('歧义处理方式无效')
      const result: AddResult = { added: 0, already_present: 0, unmapped: [], ambiguous: [] }
      const resolved = new Set<number>()
      for (const input of identifiers as string[]) {
        const hits = matchGenes(input)
        if (!hits.length) result.unmapped.push(input)
        if (hits.length > 1) {
          result.ambiguous.push({ input, candidates: hits.map(geneRef) })
          if (on_ambiguous === 'skip') continue
        }
        for (const hit of hits) resolved.add(hit.gene_id)
      }
      const stamp = new Date().toISOString()
      for (const id of resolved) {
        if (set.members.some((m) => m.gene_id === id)) result.already_present++
        else {
          set.members.push({ ...geneRef(entries.find((g) => g.gene_id === id)!), added_at: stamp })
          result.added++
        }
      }
      if (result.added) set.updated_at = stamp
      return HttpResponse.json(result)
    }, true),
  ),
  http.delete(
    route + '/:id/members/:gene',
    handler((c) => {
      const set = readable(c, Number(c.params.id), true)
      const i = set.members.findIndex((m) => m.gene_id === Number(c.params.gene))
      if (i < 0) return missing('成员')
      set.members.splice(i, 1)
      set.updated_at = new Date().toISOString()
      return new HttpResponse(null, { status: 204 })
    }, true),
  ),
  http.get(
    route + '/:id/export',
    handler((c) => {
      const set = readable(c, Number(c.params.id))
      const rows = set.members.map((m) => [
        m.stable_id,
        m.symbol,
        entries.find((g) => g.gene_id === m.gene_id)!.protein.accession,
      ])
      const format = enumQuery(c.query, 'format', ['tsv', 'csv']) ?? 'tsv'
      return delimited(
        [['stable_id', 'symbol', 'accessions'], ...rows],
        format === 'csv',
        'gene-set-' + set.set_id + '.' + format,
      )
    }),
  ),
]
