import { describe, expect, it, vi } from 'vitest'
import { http, HttpResponse } from 'msw'
import { allPages, api, apiPage, download } from '../api/client'
import { getToken, setToken } from '../auth/session'
import { server } from './setup'

describe('同源 API 客户端', () => {
  it('保留错误状态、代码、消息和冲突详情', async () => {
    server.use(
      http.put('/api/v1/notes/9', () =>
        HttpResponse.json(
          {
            error: {
              code: 'version_conflict',
              message: '版本冲突',
              details: { current_version: 3, current: { version: 3 } },
            },
          },
          { status: 409 },
        ),
      ),
    )
    await expect(api('notes/9', { method: 'PUT', body: { version: 2 } })).rejects.toMatchObject({
      status: 409,
      code: 'version_conflict',
      message: '版本冲突',
      details: { current_version: 3, current: { version: 3 } },
    })
  })
  it('网关返回 HTML 时仍保留 HTTP 错误状态', async () => {
    server.use(http.get('/api/v1/health', () => HttpResponse.html('Bad gateway', { status: 502 })))
    await expect(api('health')).rejects.toMatchObject({ status: 502, code: 'http_error' })
  })
  it('按默认 50 条请求分页，所有页均通过同源 Bearer 请求读取', async () => {
    setToken('unit-test')
    const requests: string[] = []
    server.use(
      http.get('/api/v1/genes', ({ request }) => {
        const url = new URL(request.url)
        expect(url.origin).toBe(window.location.origin)
        expect(request.headers.get('Authorization')).toBe('Bearer unit-test')
        expect(url.searchParams.get('page_size')).toBe('50')
        requests.push(url.searchParams.get('page')!)
        const page = Number(url.searchParams.get('page'))
        return HttpResponse.json({
          items: page === 1 ? Array.from({ length: 50 }, (_, i) => i + 1) : [51],
          page,
          page_size: 50,
          total: 51,
        })
      }),
    )
    expect(await allPages((p) => apiPage<number>('genes', { page: p }))).toHaveLength(51)
    expect(requests).toEqual(['1', '2'])
  })
  it('有效令牌失效后清除本次登录状态，支持 204', async () => {
    setToken('expired-token')
    await expect(api('auth/me')).rejects.toMatchObject({ status: 401 })
    expect(getToken()).toBeNull()
    server.use(http.delete('/api/v1/gene-sets/8', () => new HttpResponse(null, { status: 204 })))
    await expect(api('gene-sets/8', { method: 'DELETE' })).resolves.toBeUndefined()
  })
  it('分页封装缺失时给出可读错误', async () => {
    server.use(http.get('/api/v1/genes', () => HttpResponse.json({ items: [], page: 1, total: 100 })))
    await expect(apiPage('genes', { q: 'BRCA1' })).rejects.toMatchObject({ code: 'invalid_page' })
  })
  it.each([
    ["attachment; filename=legacy.tsv; filename*=UTF-8''%E9%9B%86%E5%90%88.tsv", '集合.tsv'],
    ['attachment; filename="sets-export.tsv"', 'sets-export.tsv'],
    ["attachment; filename*=UTF-8''%broken", 'gene-set-1.tsv'],
    ["attachment; filename*=UTF-8''..%2Ffolder%2Fsets.tsv", 'sets.tsv'],
    [null, 'gene-set-1.tsv'],
  ])('下载保留服务器附件名或采用格式对应的回退名称（%s）', async (header, expected) => {
    server.use(
      http.get(
        '/api/v1/gene-sets/1/export',
        () =>
          new HttpResponse('stable_id\tsymbol\taccessions\n', {
            headers: header ? { 'Content-Disposition': header } : {},
          }),
      ),
    )
    let filename = ''
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) {
      filename = this.download
    })
    await download('gene-sets/1/export', { format: 'tsv' }, 'gene-set-1.tsv')
    expect(filename).toBe(expected)
  })
})
