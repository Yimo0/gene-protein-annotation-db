import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { http, HttpResponse } from 'msw'
import { expect, it, vi } from 'vitest'
import { App } from '../App'
import { api } from '../api/client'
import { exportSet, exportComparison } from '../api/sets'
import { exportIssues } from '../api/curation'
import type { AddResult, GeneSet, LoginResponse } from '../api/types'
import { setToken } from '../auth/session'
import { server } from './setup'

it('注册研究者、新建私有集合、从基因详情加入并删除集合', async () => {
  render(
    <MemoryRouter initialEntries={['/login?next=%2Fsets']}>
      <App />
    </MemoryRouter>,
  )
  fireEvent.click(screen.getByRole('button', { name: '注册研究者账户' }))
  fireEvent.change(screen.getByLabelText('用户名'), { target: { value: 'example-reader' } })
  fireEvent.change(screen.getByLabelText('密码'), { target: { value: 'example-test-password' } })
  fireEvent.click(screen.getByRole('button', { name: '注册并登录' }))
  fireEvent.click(await screen.findByRole('button', { name: '新建集合' }))
  fireEvent.change(screen.getByLabelText('集合名称'), { target: { value: '测试候选基因' } })
  expect(screen.getByRole('checkbox')).not.toBeChecked()
  fireEvent.click(screen.getByRole('button', { name: '创建集合' }))
  expect(await screen.findByRole('heading', { name: '测试候选基因' })).toBeVisible()
  fireEvent.change(screen.getByRole('textbox', { name: '顶栏基因检索' }), { target: { value: 'BRCA1' } })
  fireEvent.submit(screen.getByRole('search'))
  fireEvent.click(await screen.findByRole('link', { name: 'BRCA1' }))
  fireEvent.click(await screen.findByRole('button', { name: '加入集合' }))
  expect(await screen.findByText('已加入所选集合')).toBeVisible()
  fireEvent.click(await screen.findByRole('link', { name: '测试候选基因' }))
  expect(await screen.findByRole('button', { name: '移除 BRCA1' })).toBeVisible()
  fireEvent.click(screen.getByText('集合设置'))
  fireEvent.click(screen.getByRole('button', { name: '删除集合' }))
  fireEvent.click(screen.getByRole('button', { name: '确认删除集合' }))
  expect(await screen.findByRole('heading', { name: '我的集合' })).toBeVisible()
  await waitFor(() => expect(screen.queryByRole('link', { name: '测试候选基因' })).toBeNull())
})

it('批量添加全部候选后，重复提交保持计数稳定和所有权隔离', async () => {
  const session = await api<LoginResponse>('auth/login', {
    method: 'POST',
    body: { username: 'researcher', password: 'demo-only' },
  })
  setToken(session.token)
  const set = await api<GeneSet>('gene-sets', {
    method: 'POST',
    body: { name: '私有候选', is_public: false },
  })
  const path = 'gene-sets/' + set.set_id
  const options = {
    method: 'POST' as const,
    body: { identifiers: ['REPAIR', 'BRCA1', 'unknown'], on_ambiguous: 'all' },
  }
  expect(await api<AddResult>(path + '/members', options)).toMatchObject({
    added: 2,
    already_present: 0,
    unmapped: ['unknown'],
  })
  expect(await api<AddResult>(path + '/members', options)).toMatchObject({ added: 0, already_present: 2 })
  await expect(api('gene-sets', { method: 'POST', body: { name: '私有候选' } })).rejects.toMatchObject({
    status: 409,
  })
  setToken(null)
  await expect(api(path + '/export')).rejects.toMatchObject({ status: 403 })
  await expect(api('gene-sets/compare', { params: { a: 1, b: set.set_id } })).rejects.toMatchObject({
    status: 403,
  })
})

it('集合与问题导出返回约定列，比较导出包含第二页', async () => {
  const data: Blob[] = [],
    names: string[] = []
  vi.spyOn(URL, 'createObjectURL').mockImplementation((blob) => {
    data.push(blob as Blob)
    return 'blob:example'
  })
  vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) {
    names.push(this.download)
  })
  await exportSet(1, 'csv')
  expect(await data[0].text()).toContain('stable_id,symbol,accessions\nHGNC:1100,BRCA1,P38398')
  const session = await api<LoginResponse>('auth/login', {
    method: 'POST',
    body: { username: 'maintainer', password: 'demo-only' },
  })
  setToken(session.token)
  await exportIssues('11', 'unmapped')
  expect(await data[1].text()).toContain(
    'line_no\tsource_id\tissue_type\treason\n21\tDEMO_UNMAPPED\tunmapped',
  )
  server.use(
    http.get('/api/v1/gene-sets/compare', ({ request }) => {
      const p = Number(new URL(request.url).searchParams.get('page'))
      const items = Array.from({ length: p === 1 ? 50 : 1 }, (_, i) => {
        const id = (p - 1) * 50 + i + 1
        return { gene_id: id, stable_id: 'HGNC:' + id, symbol: 'G' + id }
      })
      return HttpResponse.json({ items, page: p, page_size: 50, total: 51, counts: {} })
    }),
  )
  await exportComparison({ a: 1, b: 2, op: 'union', page: 2 })
  const lines = (await data[2].text()).trimEnd().split('\n')
  expect(lines).toHaveLength(52)
  expect(lines.at(-1)).toBe('HGNC:51\tG51')
  expect(names).toEqual(['gene-set-1.csv', 'import-11-issues.tsv', 'compare-1-2-union.tsv'])
})
