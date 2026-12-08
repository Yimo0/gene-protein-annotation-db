import { useState, type ReactNode } from 'react'
import { Link, Navigate, useLocation, type Location } from 'react-router-dom'
import { ApiError } from '../api/client'
import { useToken } from '../auth/session'
import { useMutation } from '@tanstack/react-query'
import { PAGE_SIZE, type Aspect, type EvidenceCategory, type GeneRef, type PageInfo } from '../api/types'

export const aspectNames: Record<Aspect, string> = { P: '生物过程', F: '分子功能', C: '细胞组分' }
export const evidenceNames: Record<EvidenceCategory, string> = {
  experimental: '实验证据',
  high_throughput: '高通量实验',
  phylogenetic: '系统发育',
  computational: '计算分析',
  author: '作者声明',
  curator: '人工推断',
  electronic: '电子注释',
}
export const roleNames = { researcher: '研究者', maintainer: '维护者' }
export const geneUrl = (id: string) => '/genes/' + encodeURIComponent(id)
export const proteinUrl = (acc: string) => '/proteins/' + encodeURIComponent(acc)
export const date = (value: string) => value.slice(0, 10)
export function GeneLink({ gene }: { gene: GeneRef }) {
  return (
    <Link className="gene-link" to={geneUrl(gene.stable_id)}>
      {gene.symbol}
    </Link>
  )
}
export function Heading({
  section,
  title,
  children,
  action,
}: {
  section: string
  title: string
  children?: ReactNode
  action?: ReactNode
}) {
  return (
    <header className="page-heading">
      <div>
        <div className="overline">{section}</div>
        <h1>{title}</h1>
        {children && <p>{children}</p>}
      </div>
      {action}
    </header>
  )
}
export function loginPath(location: Pick<Location, 'pathname' | 'search' | 'hash'>) {
  const next = location.pathname === '/login' ? '/' : location.pathname + location.search + location.hash
  return '/login?next=' + encodeURIComponent(next)
}
export function LoginRedirect() {
  return <Navigate replace to={loginPath(useLocation())} />
}
export function Notice({ error }: { error: Error | null }) {
  const location = useLocation()
  const token = useToken()
  const forbidden = error instanceof ApiError && error.status === 403
  if (
    location.pathname !== '/login' &&
    ((error instanceof ApiError && error.status === 401) || (forbidden && !token))
  ) {
    return <LoginRedirect />
  }
  return error ? (
    <p className="notice error" role="alert">
      {forbidden && '当前账户没有访问权限。 '}
      {error.message}
    </p>
  ) : null
}
export function QueryState({
  query,
}: {
  query: { isPending: boolean; error: Error | null; refetch?: () => Promise<unknown> }
}) {
  if (query.error) {
    const retryable =
      !(query.error instanceof ApiError) || query.error.status === 0 || query.error.status >= 500
    return (
      <>
        <Notice error={query.error} />
        {retryable && query.refetch && (
          <button className="secondary" onClick={() => void query.refetch?.()}>
            重新加载
          </button>
        )}
      </>
    )
  }
  return query.isPending ? (
    <p className="empty" role="status">
      正在读取数据…
    </p>
  ) : null
}
export function Table({
  headers,
  children,
  empty = false,
  message = '没有符合条件的记录',
}: {
  headers: string[]
  children: ReactNode
  empty?: boolean
  message?: string
}) {
  return (
    <div className="table-scroll">
      <table>
        <thead>
          <tr>
            {headers.map((h) => (
              <th key={h} scope="col">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {empty ? (
            <tr>
              <td className="empty" colSpan={headers.length}>
                {message}
              </td>
            </tr>
          ) : (
            children
          )}
        </tbody>
      </table>
    </div>
  )
}
export function Pager({ data, onPage }: { data: PageInfo; onPage: (page: number) => void }) {
  const pages = Math.max(1, Math.ceil(data.total / data.page_size))
  return (
    <nav className="pager" aria-label="结果分页">
      <span>
        共 <b>{data.total}</b> 条 · 每页 {data.page_size} 条
      </span>
      <div>
        <button
          type="button"
          aria-label="上一页"
          disabled={data.page <= 1}
          onClick={() => onPage(data.page - 1)}
        >
          ‹
        </button>
        <span>
          {data.page} / {pages}
        </span>
        <button
          type="button"
          aria-label="下一页"
          disabled={data.page >= pages}
          onClick={() => onPage(data.page + 1)}
        >
          ›
        </button>
      </div>
    </nav>
  )
}
export function LocalList<T>({ items, render }: { items: T[]; render: (page: T[]) => ReactNode }) {
  const [requested, setPage] = useState(1)
  const page = Math.min(requested, Math.max(1, Math.ceil(items.length / PAGE_SIZE)))
  return (
    <>
      {render(items.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE))}
      {items.length > PAGE_SIZE && (
        <Pager data={{ total: items.length, page, page_size: PAGE_SIZE }} onPage={setPage} />
      )}
    </>
  )
}
export function Download({ action, children }: { action: () => Promise<void>; children: ReactNode }) {
  const run = useMutation({ mutationFn: action })
  return (
    <span className="download">
      <button type="button" className="secondary" disabled={run.isPending} onClick={() => run.mutate()}>
        <span aria-hidden="true">↓ </span>
        {run.isPending ? '导出中…' : children}
      </button>
      <Notice error={run.error} />
    </span>
  )
}
export function EvidenceSelect({
  value,
  onChange,
}: {
  value: EvidenceCategory | ''
  onChange: (v: EvidenceCategory | '') => void
}) {
  return (
    <label className="field">
      证据类别
      <select value={value} onChange={(e) => onChange(e.target.value as EvidenceCategory | '')}>
        <option value="">全部证据</option>
        {Object.entries(evidenceNames).map(([key, name]) => (
          <option key={key} value={key}>
            {name}
          </option>
        ))}
      </select>
    </label>
  )
}
export function Metric({ name, value }: { name: string; value: number }) {
  return (
    <div className="metric">
      <span>{name}</span>
      <strong>{value.toLocaleString()}</strong>
    </div>
  )
}
export function RefLinks({ value }: { value: string }) {
  return (
    <>
      {value.split('|').map((ref, i) => {
        const pmid = /^PMID:(\d+)$/.exec(ref)
        const go = /^GO_REF:(\d+)$/.exec(ref)
        const url = pmid
          ? 'https://pubmed.ncbi.nlm.nih.gov/' + pmid[1] + '/'
          : go
            ? 'https://geneontology.org/GO_REF/' + go[1]
            : null
        return (
          <span key={ref + i}>
            {i > 0 && ' · '}
            {url ? (
              <a className="mono" href={url} target="_blank" rel="noreferrer">
                {ref} ↗
              </a>
            ) : (
              ref
            )}
          </span>
        )
      })}
    </>
  )
}
