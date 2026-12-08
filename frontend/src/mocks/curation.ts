import { http, HttpResponse } from 'msw'
import type { Credentials, Note, NoteTarget } from '../api/types'
import { annotations, batches, entries, issues } from './fixtures'
import {
  base,
  badQuery,
  bodyFields,
  enumQuery,
  positiveId,
  delimited,
  handler,
  invalid,
  missing,
  MockError,
  paginate,
  publicUser,
  requireMaintainer,
  requireUser,
} from './service'

async function passwordDigest(password: string, salt: string) {
  const bytes = new TextEncoder()
  const material = await crypto.subtle.importKey('raw', bytes.encode(password), 'PBKDF2', false, [
    'deriveBits',
  ])
  const digest = await crypto.subtle.deriveBits(
    { name: 'PBKDF2', hash: 'SHA-256', iterations: 100000, salt: bytes.encode(salt) },
    material,
    256,
  )
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, '0')).join('')
}

function credentials(body: Record<string, unknown>): Credentials {
  bodyFields(body, ['username', 'password'])
  if (
    typeof body.username !== 'string' ||
    !body.username.trim() ||
    typeof body.password !== 'string' ||
    !body.password.length
  )
    return invalid('请填写用户名和密码')
  return { username: body.username.trim(), password: body.password }
}
function checkTarget(type: NoteTarget, id: number) {
  const exists =
    type === 'protein'
      ? entries.some((g) => g.protein.protein_id === id)
      : type === 'gene'
        ? entries.some((g) => g.gene_id === id)
        : annotations.some((a) => a.annotation_id === id)
  if (!exists) missing('备注目标')
}
export const curationHandlers = [
  http.post(
    base + '/auth/register',
    handler(async (c) => {
      const { username, password } = credentials(c.body)
      if (c.db.accounts.some((a) => a.username === username.trim()))
        throw new MockError(409, 'conflict', '用户名已被使用')
      const salt = crypto.randomUUID()
      const account = {
        user_id: Math.max(...c.db.accounts.map((a) => a.user_id)) + 1,
        username: username.trim(),
        role: 'researcher' as const,
        salt,
        digest: await passwordDigest(password, salt),
      }
      c.db.accounts.push(account)
      return HttpResponse.json(publicUser(account), { status: 201 })
    }, true),
  ),
  http.post(
    base + '/auth/login',
    handler(async (c) => {
      const { username, password } = credentials(c.body)
      const account = c.db.accounts.find((a) => a.username === username)
      const valid =
        account &&
        typeof password === 'string' &&
        (account.salt
          ? (await passwordDigest(password, account.salt)) === account.digest
          : password === 'demo-only')
      if (!account || !valid) throw new MockError(401, 'unauthorized', '用户名或密码错误')
      const token = crypto.randomUUID()
      c.db.sessions[token] = account.user_id
      return HttpResponse.json({ token, user: publicUser(account) })
    }, true),
  ),
  http.get(
    base + '/auth/me',
    handler((c) => HttpResponse.json(publicUser(requireUser(c)))),
  ),
  http.get(
    base + '/imports',
    handler((c) => {
      requireMaintainer(c)
      const source = enumQuery(c.query, 'source', ['uniprot', 'go_gaf', 'go_ontology', 'gene_list'])
      const status = enumQuery(c.query, 'status', ['running', 'succeeded', 'failed', 'retired'])
      return HttpResponse.json(
        paginate(
          batches.filter((b) => (!source || b.source === source) && (!status || b.status === status)),
          c.query,
        ),
      )
    }),
  ),
  http.get(
    base + '/imports/:id',
    handler((c) => {
      requireMaintainer(c)
      return HttpResponse.json(batches.find((b) => b.batch_id === Number(c.params.id)) ?? missing('批次'))
    }),
  ),
  http.get(
    base + '/imports/:id/issues',
    handler((c) => {
      requireMaintainer(c)
      if (!batches.some((b) => b.batch_id === Number(c.params.id))) return missing('批次')
      const type = enumQuery(c.query, 'type', ['unmapped', 'duplicate', 'rejected'])
      const format = enumQuery(c.query, 'format', ['json', 'tsv'])
      const rows = Number(c.params.id) === 11 ? issues.filter((i) => !type || i.issue_type === type) : []
      if (format === 'tsv')
        return delimited(
          [
            ['line_no', 'source_id', 'issue_type', 'reason'],
            ...rows.map((r) => [r.line_no, r.source_id, r.issue_type, r.reason]),
          ],
          false,
          'import-' + c.params.id + '-issues.tsv',
        )
      return HttpResponse.json(paginate(rows, c.query))
    }),
  ),
  http.get(
    base + '/notes',
    handler((c) => {
      const type =
        enumQuery(c.query, 'target_type', ['gene', 'protein', 'annotation'] as const) ??
        badQuery('需要备注目标类型')
      const id = positiveId(c.query.get('target_id'))
      checkTarget(type, id)
      return HttpResponse.json(
        paginate(
          c.db.notes.filter((n) => n.target_type === type && n.target_id === id),
          c.query,
        ),
      )
    }),
  ),
  http.post(
    base + '/notes',
    handler((c) => {
      requireMaintainer(c)
      bodyFields(c.body, ['target_type', 'target_id', 'body'])
      const { target_id, target_type, body } = c.body
      if (
        !['gene', 'protein', 'annotation'].includes(String(target_type)) ||
        typeof target_id !== 'number' ||
        !Number.isSafeInteger(target_id) ||
        target_id < 1 ||
        typeof body !== 'string' ||
        !body.trim()
      )
        return invalid('请填写备注及有效目标')
      checkTarget(target_type as NoteTarget, target_id)
      const note: Note = {
        target_id,
        author_id: requireUser(c).user_id,
        updated_by: requireUser(c).user_id,
        target_type: target_type as NoteTarget,
        body,
        note_id: c.db.next_note++,
        version: 1,
        updated_at: new Date().toISOString(),
      }
      c.db.notes.push(note)
      return HttpResponse.json(note, { status: 201 })
    }, true),
  ),
  http.put(
    base + '/notes/:id',
    handler((c) => {
      requireMaintainer(c)
      const note = c.db.notes.find((n) => n.note_id === Number(c.params.id)) ?? missing('备注')
      checkTarget(note.target_type, note.target_id)
      bodyFields(c.body, ['version', 'body'])
      if (
        typeof c.body.body !== 'string' ||
        !c.body.body.trim() ||
        typeof c.body.version !== 'number' ||
        !Number.isInteger(c.body.version) ||
        c.body.version < 1
      )
        return invalid('请提交备注正文及正整数版本号')
      if (c.body.version !== note.version)
        throw new MockError(409, 'version_conflict', '备注已由其他人更新', {
          current_version: note.version,
          current: note,
        })
      Object.assign(note, {
        body: c.body.body,
        version: note.version + 1,
        updated_by: requireUser(c).user_id,
        updated_at: new Date().toISOString(),
      })
      return HttpResponse.json(note)
    }, true),
  ),
]
