import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter, useLocation } from 'react-router-dom'
import { expect, it } from 'vitest'
import { http, HttpResponse } from 'msw'
import { server } from './setup'
import { App } from '../App'
import { api } from '../api/client'
import type { LoginResponse, Note } from '../api/types'
import { setToken } from '../auth/session'

function CurrentPath() {
  const location = useLocation()
  return <output aria-label="测试路由">{location.pathname + location.search + location.hash}</output>
}
function page(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App />
      <CurrentPath />
    </MemoryRouter>,
  )
}
async function login(username: string) {
  const result = await api<LoginResponse>('auth/login', {
    method: 'POST',
    body: { username, password: 'demo-only' },
  })
  setToken(result.token)
}

it('检索歧义别名后展示多个候选，可进入基因与蛋白证据详情', async () => {
  page('/')
  const field = screen.getByRole('textbox', { name: '基因标识符' })
  fireEvent.change(field, { target: { value: 'REPAIR' } })
  fireEvent.change(screen.getByLabelText('匹配方式'), { target: { value: 'exact' } })
  fireEvent.click(screen.getByRole('button', { name: '检索' }))
  expect(await screen.findByText('多个候选')).toBeVisible()
  expect(screen.getByRole('link', { name: 'RAD51' })).toBeVisible()
  fireEvent.click(screen.getByRole('link', { name: '选择 BRCA1（HGNC:1100）' }))
  expect(await screen.findByRole('heading', { name: 'BRCA1' })).toBeVisible()
  fireEvent.click(screen.getByRole('link', { name: 'P38398' }))
  expect(await screen.findAllByText('GO:0006281')).toHaveLength(2)
  expect(screen.queryByText('NOT', { exact: true })).toBeNull()
  fireEvent.click(screen.getByLabelText('包含 NOT 注释'))
  expect(await screen.findByText('NOT', { exact: true })).toBeVisible()
  fireEvent.change(screen.getByLabelText('证据类别'), { target: { value: 'electronic' } })
  await waitFor(() => expect(screen.getAllByText('GO:0006281')).toHaveLength(1))
  expect(screen.getByRole('link', { name: /GO_REF:0000002/ })).toHaveAttribute(
    'href',
    'https://geneontology.org/GO_REF/0000002',
  )
})
it('双 GO 可按名称自动补全，并逐术语显示两者共同命中的证据', async () => {
  page('/?tab=go')
  const input = screen.getByRole('combobox', { name: '第一个 GO 术语' })
  fireEvent.focus(input)
  fireEvent.change(input, { target: { value: 'DNA repair' } })
  fireEvent.click(await screen.findByRole('option', { name: /GO:0006281/ }))
  expect(input).toHaveValue('GO:0006281')
  fireEvent.click(screen.getByRole('button', { name: '查询' }))
  const acc = await screen.findByRole('link', { name: 'P38398' })
  const row = within(acc.closest('tr')!)
  expect(row.getByText('IMP')).toBeVisible()
  expect(row.getByText('IEA')).toBeVisible()
  expect(row.getByText('IDA')).toBeVisible()
})

it('超过 50 个命中时，下一页只显示剩余的基因', async () => {
  const hits = Array.from({ length: 51 }, (_, i) => ({
    gene_id: i + 1,
    stable_id: 'HGNC:' + (i + 1),
    symbol: 'PAGED' + (i + 1),
    full_name: 'Pagination fixture',
    matched_term: 'PAGED',
    match_type: 'symbol',
    n_proteins: 1,
  }))
  server.use(
    http.get('/api/v1/genes', ({ request }) => {
      const query = new URL(request.url).searchParams
      const number = Number(query.get('page')),
        size = Number(query.get('page_size'))
      return HttpResponse.json({
        items: hits.slice((number - 1) * size, number * size),
        page: number,
        page_size: size,
        total: hits.length,
        ambiguous: true,
      })
    }),
  )
  page('/?q=PAGED&match=prefix')
  expect(await screen.findByRole('link', { name: 'PAGED50' })).toBeVisible()
  expect(screen.queryByRole('link', { name: 'PAGED51' })).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: '下一页' }))
  expect(await screen.findByRole('link', { name: 'PAGED51' })).toBeVisible()
  expect(screen.queryByRole('link', { name: 'PAGED50' })).toBeNull()
  expect(screen.getByRole('button', { name: '下一页' })).toBeDisabled()
})
it('所有者可以批量添加，核对歧义、未映射与重复，再移除成员', async () => {
  await login('researcher')
  page('/sets/1')
  const ids = await screen.findByRole('textbox', { name: '基因标识符' })
  fireEvent.change(ids, { target: { value: 'ATM\nBRCA1\nREPAIR\nUNKNOWN-ID' } })
  fireEvent.click(screen.getByRole('button', { name: '添加成员' }))
  expect(await screen.findByText('已添加 1')).toBeVisible()
  expect(screen.getByText('已存在 1')).toBeVisible()
  expect(screen.getByText('未映射 1')).toBeVisible()
  expect(screen.getByText('有歧义 1')).toBeVisible()
  expect(screen.getByText('UNKNOWN-ID')).toBeVisible()
  expect(screen.getByText('REPAIR')).toBeVisible()
  fireEvent.click(screen.getByRole('button', { name: '移除 ATM' }))
  await waitFor(() => expect(screen.queryByRole('button', { name: '移除 ATM' })).toBeNull())
})
it('访客直达维护路由需登录，研究者无法看到导入报告入口或批次内容', async () => {
  page('/imports/11')
  expect(await screen.findByRole('heading', { name: '登录修复图谱' })).toBeVisible()
  fireEvent.change(screen.getByLabelText('用户名'), { target: { value: 'researcher' } })
  fireEvent.change(screen.getByLabelText('密码'), { target: { value: 'demo-only' } })
  fireEvent.click(screen.getByRole('button', { name: '登录' }))
  expect(await screen.findByRole('heading', { name: '需要维护者权限' })).toBeVisible()
  expect(screen.queryByRole('link', { name: '导入报告' })).toBeNull()
  await expect(api('imports/11')).rejects.toMatchObject({ status: 403 })
  await expect(
    api('gene-sets/2/members', { method: 'POST', body: { identifiers: ['ATM'] } }),
  ).rejects.toMatchObject({ status: 403 })
})
it('备注并发修改返回 409，保留草稿并允许核对最新版本后保存', async () => {
  await login('maintainer')
  page('/proteins/P38398')
  fireEvent.click(await screen.findByRole('button', { name: '编辑备注' }))
  fireEvent.change(screen.getByLabelText('备注内容'), { target: { value: '保留的本地草稿' } })
  await api('notes/1', { method: 'PUT', body: { version: 1, body: '另一位维护者的修改' } })
  fireEvent.click(screen.getByRole('button', { name: '保存备注' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('版本冲突')
  expect(screen.getByLabelText('备注内容')).toHaveValue('保留的本地草稿')
  expect(screen.getByText(/最新版本 2/)).toHaveTextContent('另一位维护者的修改')
  fireEvent.click(screen.getByRole('button', { name: '基于最新版本继续编辑' }))
  fireEvent.click(screen.getByRole('button', { name: '保存备注' }))
  expect(await screen.findByText('保留的本地草稿', { selector: 'p' })).toBeVisible()
  const notes = await api<{ items: Note[] }>('notes', {
    params: { target_type: 'protein', target_id: 11 },
  })
  expect(notes.items[0].version).toBe(3)
})
it('公开集合比较计数与运算结果一致', async () => {
  page('/sets/compare?a=1&b=2')
  expect(await screen.findByRole('link', { name: 'BRCA1' })).toBeVisible()
  expect(screen.getByText('并集', { exact: true }).parentElement).toHaveTextContent('6')
  fireEvent.change(screen.getByLabelText('集合运算'), { target: { value: 'b_minus_a' } })
  expect(await screen.findByRole('link', { name: 'ATM' })).toBeVisible()
  expect(screen.queryByRole('link', { name: 'BRCA1' })).toBeNull()
})
it('维护者按三类问题切换批次数据', async () => {
  await login('maintainer')
  page('/imports/11')
  expect(await screen.findByText('DEMO_UNMAPPED')).toBeVisible()
  fireEvent.click(screen.getByRole('button', { name: '重复' }))
  expect(await screen.findByText('P38398')).toBeVisible()
  fireEvent.click(screen.getByRole('button', { name: '拒绝' }))
  expect(await screen.findByText('GO:DEMO')).toBeVisible()
  expect(screen.getByRole('button', { name: /下载 TSV/ })).toBeVisible()
})

it.each([
  ['/sets/3?view=members#first', '待核对的候选'],
  ['/sets?scope=mine&page=1#my-sets', '我的集合'],
  ['/imports/11?type=rejected#issues', '批次 #11'],
])('从 %s 登录后回到完整原网址', async (path, title) => {
  page(path)
  expect(await screen.findByRole('heading', { name: '登录修复图谱' })).toBeVisible()
  expect(screen.getByLabelText('测试路由')).toHaveTextContent('/login?next=' + encodeURIComponent(path))
  fireEvent.change(screen.getByLabelText('用户名'), {
    target: { value: path.startsWith('/imports') ? 'maintainer' : 'researcher' },
  })
  fireEvent.change(screen.getByLabelText('密码'), { target: { value: 'demo-only' } })
  fireEvent.click(screen.getByRole('button', { name: '登录' }))
  expect(await screen.findByRole('heading', { name: title })).toBeVisible()
  expect(screen.getByLabelText('测试路由')).toHaveTextContent(path)
  if (path.startsWith('/imports')) expect(await screen.findByText('GO:DEMO')).toBeVisible()
})

it('跳过歧义后可选定一个稳定 ID，原报告与其他候选保持可见', async () => {
  await login('researcher')
  page('/sets/3')
  const input = await screen.findByRole('textbox', { name: '基因标识符' })
  fireEvent.change(input, { target: { value: 'DEMO_REPAIR UNKNOWN' } })
  fireEvent.click(screen.getByRole('button', { name: '添加成员' }))
  const select = await screen.findByLabelText('为 DEMO_REPAIR 选择基因')
  expect(screen.getByRole('button', { name: '加入所选候选' })).toBeDisabled()
  fireEvent.change(select, { target: { value: 'HGNC:1101' } })
  fireEvent.click(screen.getByRole('button', { name: '加入所选候选' }))
  expect(await screen.findByText('HGNC:1101 已加入集合')).toBeVisible()
  expect(screen.getByRole('button', { name: '移除 BRCA2' })).toBeVisible()
  expect(screen.queryByRole('button', { name: '移除 BRCA1' })).toBeNull()
  expect(screen.getByText('UNKNOWN')).toBeVisible()
})

it('已登录账户切换 mine 和 readable，维护者不能创建集合', async () => {
  await login('maintainer')
  page('/sets')
  expect(await screen.findByRole('link', { name: 'DNA 损伤应答' })).toBeVisible()
  expect(screen.queryByRole('link', { name: '同源重组核心基因' })).toBeNull()
  expect(screen.queryByRole('button', { name: '新建集合' })).toBeNull()
  fireEvent.click(screen.getByRole('link', { name: '可读集合' }))
  expect(await screen.findByRole('link', { name: '同源重组核心基因' })).toBeVisible()
  expect(screen.queryByRole('link', { name: '待核对的候选' })).toBeNull()
})

it('空快照和统计结果有文字提示，统计请求只带已定义参数', async () => {
  const requests: string[][] = []
  server.use(
    http.get('/api/v1/meta', () => HttpResponse.json([])),
    http.get('/api/v1/stats/annotations', ({ request }) => {
      requests.push([...new URL(request.url).searchParams.keys()])
      return HttpResponse.json({ items: [] })
    }),
  )
  page('/stats')
  expect(await screen.findByText('暂无成功导入的数据版本')).toBeVisible()
  expect(await screen.findByText('没有符合条件的记录')).toBeVisible()
  expect(requests).toEqual([['group_by']])
})

it('登录后仍无权读取私有集合时显示权限提示并保留当前路由', async () => {
  await login('maintainer')
  page('/sets/3')
  expect(await screen.findByRole('alert')).toHaveTextContent('当前账户没有访问权限')
  expect(screen.getByLabelText('测试路由')).toHaveTextContent('/sets/3')
  expect(screen.queryByRole('heading', { name: '登录修复图谱' })).toBeNull()
})

it('暂时不可用的基因详情可直接重试', async () => {
  server.use(
    http.get(
      '/api/v1/genes/:id',
      () =>
        HttpResponse.json(
          { error: { code: 'service_unavailable', message: '服务暂不可用', details: {} } },
          { status: 503 },
        ),
      { once: true },
    ),
  )
  page('/genes/HGNC:1100')
  expect(await screen.findByRole('alert')).toHaveTextContent('服务暂不可用')
  fireEvent.click(screen.getByRole('button', { name: '重新加载' }))
  expect(await screen.findByRole('heading', { name: 'BRCA1' })).toBeVisible()
})
