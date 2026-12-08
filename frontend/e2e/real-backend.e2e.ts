import { expect, test, type Download, type Page } from '@playwright/test'
import type { GoProtein, Meta, Page as ApiPage, ProteinDetail } from '../src/api/types'

const researcher = {
  username: process.env.E2E_RESEARCHER_USERNAME,
  password: process.env.E2E_RESEARCHER_PASSWORD,
}
const maintainer = {
  username: process.env.E2E_MAINTAINER_USERNAME,
  password: process.env.E2E_MAINTAINER_PASSWORD,
}

async function signIn(page: Page, account: typeof researcher) {
  if (!account.username || !account.password) throw new Error('缺少测试账户环境变量')
  await page.getByLabel('用户名', { exact: true }).fill(account.username)
  await page.getByLabel('密码', { exact: true }).fill(account.password)
  await page.getByRole('button', { name: '登录', exact: true }).click()
}

async function downloadLines(download: Download) {
  const stream = await download.createReadStream()
  if (!stream) throw new Error('浏览器没有返回下载内容')
  const parts = []
  for await (const part of stream) parts.push(Buffer.from(part))
  return Buffer.concat(parts).toString('utf8').trimEnd().split(/\r?\n/)
}

test('真实版本、基因检索和蛋白摘要与当前数据库一致', async ({ page, request }) => {
  const health = await request.get('/api/v1/health')
  expect(await health.json()).toEqual({ status: 'ok', db: 'ok' })
  const meta = await request.get('/api/v1/meta')
  await expect(meta).toBeOK()
  const sources: Meta = await meta.json()
  expect(sources.length).toBeGreaterThan(0)
  await page.goto('/')
  const footer = page.locator('footer')
  for (const item of sources) {
    await expect(footer).toContainText(
      item.source + ' ' + item.source_version + ' · 快照 ' + item.snapshot_id + ' · 批次 #' + item.batch_id,
    )
  }
  await expect(footer).not.toContainText('模拟数据')
  await page.getByRole('textbox', { name: '基因标识符', exact: true }).fill('HGNC:1100')
  await page.getByLabel('匹配方式').selectOption('exact')
  await page.getByRole('button', { name: '检索', exact: true }).click()
  await page.getByRole('link', { name: 'BRCA1', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'BRCA1', exact: true })).toBeVisible()
  await page.getByRole('link', { name: 'P38398', exact: true }).click()
  const response = await request.get('/api/v1/proteins/P38398')
  await expect(response).toBeOK()
  const protein: ProteinDetail = await response.json()
  await expect(page.getByRole('heading', { name: protein.accession, exact: true })).toBeVisible()
  const summary = page.locator('.metric').filter({ hasText: '正向注释' })
  await expect(summary.locator('strong')).toHaveText(protein.summary.n_annotations.toLocaleString('en-US'))
})

test('双 GO 页展示真实响应的蛋白和逐术语证据', async ({ page, request }) => {
  const ids = ['GO:0006281', 'GO:0005634']
  const response = await request.get('/api/v1/proteins', {
    params: { go_all: ids.join(','), evidence_category: 'experimental', page: 1, page_size: 50 },
  })
  await expect(response).toBeOK()
  const data: ApiPage<GoProtein> = await response.json()
  await page.goto('/?tab=go')
  await page.getByLabel('证据类别').selectOption('experimental')
  await page.getByRole('button', { name: '查询', exact: true }).click()
  await expect(page).toHaveURL(/evidence_category=experimental/)
  await expect(page.locator('.number-chip')).toHaveText(String(data.total))
  const rows = page.locator('tbody tr')
  if (!data.items.length) {
    await expect(rows).toHaveText('没有符合条件的记录')
    return
  }
  await expect(rows).toHaveCount(data.items.length)
  for (const protein of data.items) {
    const row = rows.filter({ has: page.getByRole('link', { name: protein.accession, exact: true }) })
    for (const [index, id] of ids.entries()) {
      await expect(
        row
          .locator('td')
          .nth(index + 3)
          .locator('.pill'),
      ).toHaveText(protein.evidence_per_term[id])
    }
  }
})

test('访客回跳、研究者拒绝访问导入报告', async ({ page }) => {
  test.skip(
    !researcher.username || !researcher.password,
    '需要 E2E_RESEARCHER_USERNAME 和 E2E_RESEARCHER_PASSWORD',
  )
  await page.goto('/imports')
  await expect(page).toHaveURL(/\/login\?next=%2Fimports$/)
  await signIn(page, researcher)
  await expect(page).toHaveURL(/\/imports$/)
  await expect(page.getByRole('heading', { name: '需要维护者权限' })).toBeVisible()
  await expect(
    page.getByRole('navigation', { name: '主导航' }).getByRole('link', { name: '导入报告' }),
  ).toHaveCount(0)
})

test('维护者查看真实批次，下载含契约表头的问题 TSV', async ({ page }) => {
  test.skip(
    !maintainer.username || !maintainer.password,
    '需要 E2E_MAINTAINER_USERNAME 和 E2E_MAINTAINER_PASSWORD',
  )
  await page.goto('/imports')
  await signIn(page, maintainer)
  const first = page.locator('tbody').getByRole('link').first()
  const batch = await first.innerText()
  await first.click()
  await expect(page.getByRole('heading', { name: '批次 ' + batch, exact: true })).toBeVisible()
  const [download] = await Promise.all([
    page.waitForEvent('download'),
    page.getByRole('button', { name: '下载 TSV' }).click(),
  ])
  expect(download.suggestedFilename()).toMatch(/\.tsv$/)
  expect((await downloadLines(download))[0]).toBe('line_no\tsource_id\tissue_type\treason')
})

test('mini 私有集合回跳、交并集和一基因多蛋白导出', async ({ page }) => {
  test.skip(
    process.env.E2E_MINI !== '1' || !researcher.username || !researcher.password,
    '需要 mini 数据与集合所有者 alice',
  )
  await page.goto('/sets/1')
  await expect(page).toHaveURL(/\/login\?next=%2Fsets%2F1$/)
  await signIn(page, researcher)
  await expect(page.getByRole('heading', { name: 'Repair A', exact: true })).toBeVisible()
  await page.goto('/sets/compare?a=1&b=2')
  await expect(page.locator('tbody tr td:first-child')).toHaveText(['BRCA2', 'RAD51'])
  await page.getByLabel('集合运算').selectOption('union')
  await expect(page.locator('tbody tr td:first-child')).toHaveText(['ATM', 'BRCA1', 'BRCA2', 'RAD51'])
  const [comparison] = await Promise.all([
    page.waitForEvent('download'),
    page.getByRole('button', { name: '导出比较结果 TSV' }).click(),
  ])
  expect(await downloadLines(comparison)).toEqual([
    'stable_id\tsymbol',
    'HGNC:795\tATM',
    'HGNC:1100\tBRCA1',
    'HGNC:1101\tBRCA2',
    'HGNC:9817\tRAD51',
  ])
  await page.goto('/sets/3')
  const [csv] = await Promise.all([
    page.waitForEvent('download'),
    page.getByRole('button', { name: '导出 CSV' }).click(),
  ])
  expect(await downloadLines(csv)).toContain('HGNC:1787,CDKN2A,P42771|Q8N726')
})
