import { HttpResponse, type HttpResponseResolver } from 'msw'
import type { ApiErrorBody, GeneSet, Note, Page, SetMember, User } from '../api/types'
import { PAGE_SIZE } from '../api/types'
import { entries, geneRef } from './fixtures'

export const base = '/api/v1'
const storeKey = 'gpdb.mock.data.v1'
const stamp = '2026-12-08T02:00:00Z'
export interface StoredSet extends Omit<GeneSet, 'n_members'> {
  members: SetMember[]
}
interface Account extends User {
  salt?: string
  digest?: string
}
export interface Database {
  accounts: Account[]
  sessions: Record<string, number>
  sets: StoredSet[]
  notes: Note[]
  next_set: number
  next_note: number
}

export function newSet(
  set_id: number,
  owner_id: number,
  name: string,
  description: string | null,
  is_public: boolean,
  ids: number[] = [],
): StoredSet {
  return {
    set_id,
    owner_id,
    name,
    description,
    is_public,
    created_at: stamp,
    updated_at: stamp,
    members: ids.map((id) => ({ ...geneRef(entries.find((g) => g.gene_id === id)!), added_at: stamp })),
  }
}
function seed(): Database {
  return {
    accounts: [
      { user_id: 1, username: 'researcher', role: 'researcher' },
      { user_id: 2, username: 'maintainer', role: 'maintainer' },
    ],
    sessions: {},
    sets: [
      newSet(1, 1, '同源重组核心基因', '参与同源重组修复的候选基因。', true, [1, 2, 4]),
      newSet(2, 2, 'DNA 损伤应答', '双链断裂识别与损伤信号转导。', true, [1, 3, 5, 6]),
      newSet(3, 1, '待核对的候选', '研究者的私有工作集合。', false, [7]),
    ],
    notes: [
      {
        note_id: 1,
        target_type: 'protein',
        target_id: entries[0].protein.protein_id,
        author_id: 2,
        updated_by: 2,
        body: '同一 GO 术语可有多条证据，核对时请保留每条记录的来源。',
        version: 1,
        updated_at: stamp,
      },
    ],
    next_set: 4,
    next_note: 2,
  }
}

// Keep stored sets, notes and sessions when updating the browser fixtures.
function readDatabase(raw: string): Database {
  const db = JSON.parse(raw) as Database
  for (const set of db.sets) {
    if ('member_count' in set) delete set.member_count
  }
  for (const note of db.notes) {
    if (typeof note.target_id === 'string') {
      const oldId: string = note.target_id
      note.target_id =
        (note.target_type === 'protein'
          ? entries.find((g) => g.protein.accession === oldId)?.protein.protein_id
          : entries.find((g) => g.stable_id === oldId)?.gene_id) ?? Number(oldId)
      note.author_id ??= 2
      note.updated_by ??= note.author_id
    }
  }
  return db
}

export class MockError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly details: ApiErrorBody['error']['details'] = {},
  ) {
    super(message)
  }
}
export function missing(label: string): never {
  throw new MockError(404, 'not_found', label + '不存在或不可见')
}
export function invalid(message: string): never {
  throw new MockError(422, 'unprocessable_entity', message)
}
export function badQuery(message: string): never {
  throw new MockError(400, 'bad_request', message)
}
export function enumQuery<T extends string>(
  query: URLSearchParams,
  name: string,
  allowed: readonly T[],
): T | undefined {
  const value = query.get(name)
  if (value === null) return undefined
  return allowed.find((v) => v === value) ?? badQuery('参数 ' + name + ' 无效')
}
export function positiveId(value: string | null) {
  if (!value || !/^\d+$/.test(value) || !Number.isSafeInteger(Number(value)) || Number(value) < 1)
    badQuery('需要正整数 ID')
  return Number(value)
}
export function bodyFields(body: Record<string, unknown>, allowed: string[]) {
  if (Object.keys(body).some((k) => !allowed.includes(k))) invalid('请求体含有未定义的字段')
}
export function requireUser(c: Context) {
  if (!c.user) throw new MockError(401, 'unauthorized', '请先登录')
  return c.user
}
export function requireMaintainer(c: Context) {
  if (requireUser(c).role !== 'maintainer') throw new MockError(403, 'forbidden', '需要维护者权限')
}
export function readable(c: Context, id: number, write = false) {
  const set = c.db.sets.find((s) => s.set_id === id)
  if (!set) return missing('集合')
  if (write && requireUser(c).user_id !== set.owner_id)
    throw new MockError(403, 'forbidden', '只有所有者可以修改集合')
  if (!set.is_public && set.owner_id !== c.user?.user_id)
    throw new MockError(403, 'forbidden', '无权读取该私有集合')
  return set
}

export interface Context {
  db: Database
  params: Record<string, string | readonly string[] | undefined>
  query: URLSearchParams
  body: Record<string, unknown>
  user?: Account
}

export function handler(
  action: (ctx: Context) => Response | Promise<Response>,
  write = false,
): HttpResponseResolver {
  return async ({ request, params }) => {
    const run = async () => {
      try {
        const raw = localStorage.getItem(storeKey)
        const db: Database = raw ? readDatabase(raw) : seed()
        const token = request.headers.get('Authorization')?.replace(/^Bearer /, '') ?? ''
        const user = db.accounts.find((a) => a.user_id === db.sessions[token])
        let body: unknown = {}
        if (request.headers.get('Content-Type')?.includes('application/json')) {
          try {
            body = await request.json()
          } catch {
            return badQuery('请求体不是有效的 JSON')
          }
        }
        if (!body || typeof body !== 'object' || Array.isArray(body)) return invalid('请求体必须是 JSON 对象')
        const result = await action({
          db,
          params,
          query: new URL(request.url).searchParams,
          body: body as Record<string, unknown>,
          user,
        })
        if (write && result.ok) localStorage.setItem(storeKey, JSON.stringify(db))
        return result
      } catch (error) {
        if (!(error instanceof MockError)) throw error
        return HttpResponse.json(
          { error: { code: error.code, message: error.message, details: error.details } },
          { status: error.status, headers: error.status === 401 ? { 'WWW-Authenticate': 'Bearer' } : {} },
        )
      }
    }
    // Serialize read-modify-write operations across tabs on localhost.
    return write && navigator.locks ? navigator.locks.request(storeKey, run) : run()
  }
}

export function paginate<T>(items: T[], query: URLSearchParams): Page<T> {
  const page = Number(query.get('page') ?? 1)
  const page_size = Number(query.get('page_size') ?? PAGE_SIZE)
  if (!Number.isInteger(page) || page < 1 || !Number.isInteger(page_size) || page_size < 1 || page_size > 100)
    badQuery('分页参数无效')
  return {
    items: items.slice((page - 1) * page_size, page * page_size),
    page,
    page_size,
    total: items.length,
  }
}

export function publicUser({ user_id, username, role }: User): User {
  return { user_id, username, role }
}
export function setSummary(set: StoredSet): GeneSet {
  const { members, ...summary } = set
  return { ...summary, n_members: members.length }
}

export function delimited(rows: (string | number | null)[][], csv: boolean, filename: string) {
  const delimiter = csv ? ',' : '\t'
  const quote = (v: string | number | null) => {
    const s = v === null ? '' : String(v)
    return s.includes(delimiter) || /["\r\n]/.test(s) ? '"' + s.replaceAll('"', '""') + '"' : s
  }
  return new HttpResponse(rows.map((r) => r.map(quote).join(delimiter)).join('\n') + '\n', {
    headers: {
      'Content-Type': (csv ? 'text/csv' : 'text/tab-separated-values') + '; charset=utf-8',
      'Content-Disposition': 'attachment; filename="' + filename + '"',
    },
  })
}
