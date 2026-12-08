import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import Ajv2020, { type AnySchemaObject } from 'ajv/dist/2020.js'
import addFormats from 'ajv-formats'
import { parse } from 'yaml'
import { describe, expect, it } from 'vitest'
import type { operations } from '../api/schema'
import type { LoginResponse, Role } from '../api/types'
import { batches, latestSourceVersions } from '../mocks/fixtures'

type OperationId = keyof operations
type ResponseSpec = {
  content?: Record<string, { schema: AnySchemaObject }>
  headers?: Record<string, unknown>
}
interface Operation {
  operationId: OperationId
  responses: Record<string, ResponseSpec | { $ref: string }>
}
interface Contract {
  paths: Record<string, Record<string, Operation>>
  components: { schemas: Record<string, AnySchemaObject>; responses: Record<string, ResponseSpec> }
}

const contract: Contract = parse(readFileSync(resolve('../docs/api/openapi.yaml'), 'utf8'))
const operationsById = new Map<OperationId, { method: string; path: string; spec: Operation }>()
for (const [path, methods] of Object.entries(contract.paths)) {
  for (const [method, spec] of Object.entries(methods)) {
    if (spec.operationId) operationsById.set(spec.operationId, { method: method.toUpperCase(), path, spec })
  }
}

// References inside OpenAPI 3.1 schemas resolve from the document root.
const schemaId = 'urn:gpdb:openapi'
const ajv = new Ajv2020({ allErrors: true })
ajv.addVocabulary(['components', 'example'])
addFormats(ajv)
ajv.addSchema({ $id: schemaId, components: { schemas: contract.components.schemas } })

interface Example {
  role?: Role
  params?: Record<string, string>
  ids?: Record<string, string>
  body?: Record<string, unknown>
  status?: number
  mime?: string
  filename?: string
}
const researcher = 'researcher'
const maintainer = 'maintainer'
const tsv = 'text/tab-separated-values'
const credentials = { username: researcher, password: 'demo-only' }
const target = { target_type: 'protein', target_id: '11' }
const defaults: Record<string, string> = {
  stable_id: 'HGNC:1100',
  accession: 'P38398',
  id: '1',
  gene_id: '1',
  batch_id: '11',
}
const success: Record<OperationId, Example> = {
  login: { body: credentials },
  register: { body: { username: 'contract-reader', password: 'x' }, status: 201 },
  get_current_user: { role: researcher },
  search_genes: { params: { q: 'DEMO_REPAIR', page_size: '1' } },
  get_gene: { role: researcher },
  get_protein: {},
  list_annotations: { params: { include_not: 'true' } },
  search_go_terms: { params: { q: 'GO:' } },
  find_proteins_by_go: { params: { go_all: 'GO:0006281,GO:0005634' } },
  get_annotation_stats: { params: { group_by: 'aspect' } },
  list_gene_sets: { role: researcher, params: { scope: 'mine' } },
  create_gene_set: { role: researcher, body: { name: '契约校验集合' }, status: 201 },
  compare_gene_sets: { params: { a: '1', b: '2' } },
  get_gene_set: { params: { page_size: '1', page: '2' } },
  update_gene_set: { role: researcher, body: { description: null } },
  delete_gene_set: { role: researcher, status: 204 },
  add_gene_set_members: { role: researcher, body: { identifiers: ['ATM', 'BRCA1', 'REPAIR', 'UNKNOWN'] } },
  remove_gene_set_member: { role: researcher, status: 204 },
  export_gene_set: { params: { format: 'tsv' }, mime: tsv, filename: 'gene-set-1.tsv' },
  list_imports: { role: maintainer },
  get_import: { role: maintainer },
  list_import_issues: { role: maintainer },
  list_notes: { params: target },
  create_note: { role: maintainer, body: { ...target, target_id: 11, body: '已复核' }, status: 201 },
  update_note: { role: maintainer, body: { version: 1, body: '版本更新' } },
  get_health: {},
  get_meta: {},
}

async function checkResponse(id: OperationId, example: Example) {
  const { path, method, spec } = operationsById.get(id)!
  const ids = { ...defaults, ...example.ids }
  const resolved = path.replace(/\{(\w+)\}/g, (_, key: string) => encodeURIComponent(ids[key]))
  const url = new URL('/api/v1' + resolved, window.location.origin)
  url.search = new URLSearchParams(example.params).toString()
  const headers = new Headers()
  if (example.role) {
    const login = await fetch(new URL('/api/v1/auth/login', url), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ...credentials, username: example.role }),
    })
    expect(login.status).toBe(200)
    const { token } = (await login.json()) as LoginResponse
    headers.set('Authorization', 'Bearer ' + token)
  }
  if (example.body) headers.set('Content-Type', 'application/json')
  const res = await fetch(url, { method, headers, body: example.body && JSON.stringify(example.body) })
  expect(res.status).toBe(example.status ?? 200)
  const defined = spec.responses[res.status]
  expect(defined, id + ' is missing response ' + res.status).toBeDefined()
  const response =
    '$ref' in defined ? contract.components.responses[defined.$ref.split('/').at(-1)!] : defined
  if (!response.content) {
    expect(await res.text()).toBe('')
    return
  }
  const mime = res.headers.get('Content-Type')?.split(';')[0]
  expect(mime).toBe(example.mime ?? 'application/json')
  const schema = response.content[mime!]?.schema
  expect(schema).toBeDefined()
  const validate = schema.$ref ? ajv.getSchema(schemaId + schema.$ref)! : ajv.compile(schema)
  const body = mime === 'application/json' ? await res.json() : await res.text()
  const valid = validate(body)
  expect(valid, ajv.errorsText(validate.errors)).toBe(true)
  if (example.filename) {
    expect(response.headers).toHaveProperty('Content-Disposition')
    expect(res.headers.get('Content-Disposition')).toBe('attachment; filename="' + example.filename + '"')
  } else {
    expect(res.headers.has('Content-Disposition')).toBe(false)
  }
  if (res.status === 401) {
    expect(response.headers).toHaveProperty('WWW-Authenticate')
    expect(res.headers.get('WWW-Authenticate')).toBe('Bearer')
  }
  return body
}

describe('MSW 响应符合 OpenAPI 契约', () => {
  it('每个 operationId 都有独立的成功场景', () => {
    expect(Object.keys(success).sort()).toEqual([...operationsById.keys()].sort())
  })
  it('元数据每个来源取最近成功批次，同时间选较大 ID', () => {
    const original = batches[0]
    const history = [
      ...batches,
      { ...original, batch_id: 25, snapshot_id: 'newest', finished_at: '2026-12-09T00:00:00Z' },
      { ...original, batch_id: 24, snapshot_id: 'same-time', finished_at: '2026-12-09T00:00:00Z' },
      { ...original, batch_id: 26, status: 'retired' as const, finished_at: '2026-12-10T00:00:00Z' },
    ]
    expect(latestSourceVersions(history)).toMatchObject([
      { source: 'go_gaf', batch_id: 25 },
      { source: 'uniprot', batch_id: 10 },
    ])
    expect(latestSourceVersions([])).toEqual([])
  })
  it('歧义以全部候选计算，成员分页只切分 members', async () => {
    const hits = await checkResponse('search_genes', success.search_genes)
    expect(hits).toMatchObject({ total: 2, page_size: 1, ambiguous: true })
    expect(hits.items).toHaveLength(1)
    const detail = await checkResponse('get_gene_set', success.get_gene_set)
    expect(detail).toMatchObject({ n_members: 3, total: 3, page: 2, page_size: 1 })
    expect(detail.members).toHaveLength(1)
    expect(detail).not.toHaveProperty('items')
  })
  it.each(Object.entries(success))('%s 成功响应', async (name, example) => {
    await checkResponse(name as OperationId, example)
  })
  const variants: [OperationId, string, Example][] = [
    [
      'export_gene_set',
      'CSV 附件',
      { params: { format: 'csv' }, mime: 'text/csv', filename: 'gene-set-1.csv' },
    ],
    [
      'list_import_issues',
      'TSV 附件',
      {
        role: maintainer,
        params: { format: 'tsv', type: 'rejected', page: '99' },
        mime: tsv,
        filename: 'import-11-issues.tsv',
      },
    ],
    ['login', '无效密码', { body: { ...credentials, password: 'wrong' }, status: 401 }],
    ['register', '禁止自选角色', { body: { ...credentials, role: maintainer }, status: 422 }],
    ['register', '重名', { body: credentials, status: 409 }],
    ['search_genes', '越界分页', { params: { q: 'BRCA1', page_size: '101' }, status: 400 }],
    ['get_gene', '未知基因', { ids: { stable_id: 'HGNC:999999' }, status: 404 }],
    ['list_annotations', '无效证据类别', { params: { evidence_category: 'unknown' }, status: 400 }],
    ['search_go_terms', '缺少检索词', { status: 400 }],
    ['find_proteins_by_go', '相同术语', { params: { go_all: 'GO:0006281,GO:0006281' }, status: 422 }],
    [
      'find_proteins_by_go',
      '超过两个术语',
      { params: { go_all: 'GO:0006281,GO:0005634,GO:0006281' }, status: 422 },
    ],
    ['get_annotation_stats', '不可读集合', { role: maintainer, params: { set_id: '3' }, status: 403 }],
    ['list_gene_sets', '匿名访问我的集合', { params: { scope: 'mine' }, status: 401 }],
    ['create_gene_set', '维护者创建', { role: maintainer, body: { name: '示例' }, status: 403 }],
    ['update_gene_set', '空更新', { role: researcher, body: {}, status: 422 }],
    ['get_gene_set', '匿名读取私有集合', { ids: { id: '3' }, status: 403 }],
    ['remove_gene_set_member', '成员不存在', { role: researcher, ids: { gene_id: '999' }, status: 404 }],
    ['list_imports', '研究者读导入报告', { role: researcher, status: 403 }],
    ['get_import', '匿名读批次', { status: 401 }],
    ['list_notes', '无效目标类型', { params: { ...target, target_type: 'accession' }, status: 400 }],
    ['list_notes', '目标不存在', { params: { ...target, target_id: '999' }, status: 404 }],
    [
      'create_note',
      '非数值目标 ID',
      { role: maintainer, body: { target_type: 'protein', target_id: 'P38398', body: '备注' }, status: 422 },
    ],
    ['update_note', '版本冲突', { role: maintainer, body: { version: 2, body: '旧草稿' }, status: 409 }],
  ]
  it.each(variants)('%s · %s', async (id, _label, example) => {
    await checkResponse(id, example)
  })
})
