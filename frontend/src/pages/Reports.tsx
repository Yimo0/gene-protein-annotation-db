import { useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { useStats } from '../api/catalog'
import { useSetOptions } from '../api/sets'
import { exportIssues, useBatch, useBatches, useIssues } from '../api/curation'
import type { Aspect, BatchSource, BatchStatus, EvidenceCategory, GroupBy, IssueType } from '../api/types'
import {
  aspectNames,
  date,
  Download,
  evidenceNames,
  Heading,
  Metric,
  LocalList,
  Pager,
  QueryState,
  Table,
} from '../components/ui'

export function StatsPage() {
  const [group, setGroup] = useState<GroupBy>('aspect'),
    [id, setId] = useState<number | undefined>()
  const stats = useStats({ group_by: group, set_id: id }),
    sets = useSetOptions()
  const max = Math.max(1, ...(stats.data?.items.map((r) => r.n_annotations) ?? []))
  return (
    <>
      <Heading section="数据分析" title="注释统计">
        按 GO 类别或证据汇总直接正向注释。每组的蛋白质数分别去重。
      </Heading>
      <section className="panel">
        <div className="section-head">
          <div>
            <span className="section-mark" />
            <h2>注释分布</h2>
          </div>
        </div>
        <div className="filters">
          <label className="field">
            分组方式
            <select
              value={group}
              onChange={(e) => {
                setGroup(e.target.value as GroupBy)
              }}
            >
              <option value="aspect">GO 类别</option>
              <option value="evidence_category">证据类别</option>
              <option value="evidence_code">证据代码</option>
            </select>
          </label>
          <label className="field">
            限定基因集合
            <select
              value={id ?? ''}
              onChange={(e) => {
                setId(Number(e.target.value) || undefined)
              }}
            >
              <option value="">全部可用数据</option>
              {sets.data?.map((s) => (
                <option key={s.set_id} value={s.set_id}>
                  {s.name}
                </option>
              ))}
            </select>
          </label>
        </div>
        <QueryState query={sets} />
        <QueryState query={stats} />
        {stats.data && (
          <LocalList
            key={group + '/' + id}
            items={stats.data.items}
            render={(rows) => (
              <Table headers={['分组', '蛋白质数', '注释条数', '相对注释量']} empty={!rows.length}>
                {rows.map((r) => (
                  <tr key={r.group}>
                    <td>
                      <strong>
                        {group === 'aspect'
                          ? (aspectNames[r.group as Aspect] ?? r.group)
                          : group === 'evidence_category'
                            ? (evidenceNames[r.group as EvidenceCategory] ?? r.group)
                            : r.group}
                      </strong>
                      <small className="sub mono">{r.group}</small>
                    </td>
                    <td className="mono">{r.n_proteins}</td>
                    <td className="mono">{r.n_annotations}</td>
                    <td>
                      <div className="bar-track" aria-hidden="true">
                        <i style={{ width: (100 * r.n_annotations) / max + '%' }} />
                      </div>
                    </td>
                  </tr>
                ))}
              </Table>
            )}
          />
        )}
      </section>
    </>
  )
}

const sources: Record<BatchSource, string> = {
  uniprot: 'UniProt',
  go_gaf: 'GO 注释 GAF',
  go_ontology: 'GO 本体',
  gene_list: '主题基因清单',
}
const statusNames: Record<BatchStatus, string> = {
  succeeded: '已成功',
  running: '运行中',
  failed: '失败',
  retired: '已回滚',
}
const issueNames: Record<IssueType, string> = { unmapped: '未映射', duplicate: '重复', rejected: '拒绝' }
export function ImportsPage() {
  const [source, setSource] = useState<BatchSource | ''>(''),
    [status, setStatus] = useState<BatchStatus | ''>(''),
    [page, setPage] = useState(1)
  const query = useBatches({ source: source || undefined, status: status || undefined, page })
  return (
    <>
      <Heading section="维护者工作区" title="导入报告">
        按批次核对导入来源、处理计数与问题记录。
      </Heading>
      <section className="panel">
        <div className="section-head">
          <div>
            <span className="section-mark" />
            <h2>导入批次</h2>
          </div>
        </div>
        <div className="filters">
          <label className="field">
            数据来源
            <select
              value={source}
              onChange={(e) => {
                setSource(e.target.value as BatchSource | '')
                setPage(1)
              }}
            >
              <option value="">全部来源</option>
              {Object.entries(sources).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            状态
            <select
              value={status}
              onChange={(e) => {
                setStatus(e.target.value as BatchStatus | '')
                setPage(1)
              }}
            >
              <option value="">全部状态</option>
              {Object.entries(statusNames).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </select>
          </label>
        </div>
        <QueryState query={query} />
        {query.data && (
          <>
            <Table
              headers={['批次', '数据来源', '来源版本', '状态', '读取行数', '开始日期']}
              empty={!query.data.items.length}
            >
              {query.data.items.map((b) => (
                <tr key={b.batch_id}>
                  <td>
                    <Link className="gene-link" to={'/imports/' + b.batch_id}>
                      #{b.batch_id}
                    </Link>
                  </td>
                  <td>{sources[b.source]}</td>
                  <td className="mono">{b.source_version}</td>
                  <td>
                    <span className="pill">{statusNames[b.status]}</span>
                  </td>
                  <td>{b.n_read}</td>
                  <td className="mono">{date(b.started_at)}</td>
                </tr>
              ))}
            </Table>
            <Pager data={query.data} onPage={setPage} />
          </>
        )}
      </section>
    </>
  )
}
function Issues({ id }: { id: string }) {
  const [params, update] = useSearchParams()
  const requested = params.get('type') ?? ''
  const type = Object.hasOwn(issueNames, requested) ? (requested as IssueType) : 'unmapped'
  const page = Math.max(1, Number(params.get('page')) || 1)
  const query = useIssues(id, { type, format: 'json', page })
  return (
    <section className="panel" id="issues">
      <div className="section-head">
        <div>
          <span className="section-mark" />
          <h2>问题清单</h2>
        </div>
        <Download action={() => exportIssues(id, type)}>下载 TSV</Download>
      </div>
      <div className="tabs issue-tabs" aria-label="问题类型">
        {Object.entries(issueNames).map(([k, v]) => (
          <button
            type="button"
            key={k}
            aria-pressed={k === type}
            onClick={() => update({ type: k, page: '1' })}
          >
            {v}
          </button>
        ))}
      </div>
      <QueryState query={query} />
      {query.data && (
        <>
          <Table
            headers={['原文件行号', '来源标识符', '类型', '原因']}
            empty={!query.data.items.length}
            message="此批次没有该类问题"
          >
            {query.data.items.map((r, index) => (
              <tr key={index}>
                <td className="mono">{r.line_no ?? '—'}</td>
                <td className="mono">{r.source_id ?? '—'}</td>
                <td>{issueNames[r.issue_type]}</td>
                <td>{r.reason}</td>
              </tr>
            ))}
          </Table>
          <Pager data={query.data} onPage={(n) => update({ type, page: String(n) })} />
        </>
      )}
    </section>
  )
}
export function BatchPage() {
  const id = useParams().id ?? '',
    query = useBatch(id),
    b = query.data
  if (!b) return <QueryState query={query} />
  const facts = [
    ['快照 ID', b.snapshot_id],
    ['来源版本', b.source_version],
    ['文件', b.file_name],
    ['数据来源', b.source_url],
    ['访问日期', b.accessed_at],
    ['执行者', b.started_by ?? '—'],
    ['开始时间', b.started_at],
    ['完成时间', b.finished_at ?? '—'],
    ['SHA-256', b.sha256],
  ]
  return (
    <>
      <div className="breadcrumb">
        <Link to="/imports">导入报告</Link>
        <span>/</span> 批次详情
      </div>
      <Heading section="导入批次" title={'批次 #' + b.batch_id}>
        {sources[b.source]} · {statusNames[b.status]}
      </Heading>
      <div className="metrics six">
        <Metric name="读取" value={b.n_read} />
        <Metric name="新增" value={b.n_inserted} />
        <Metric name="未变更" value={b.n_unchanged} />
        <Metric name="重复" value={b.n_duplicate} />
        <Metric name="拒绝" value={b.n_rejected} />
        <Metric name="未映射" value={b.n_unmapped} />
      </div>
      <Issues key={id} id={id} />
      <section className="panel content">
        <h2>批次来源与校验</h2>
        <dl className="facts">
          {facts.map(([key, value]) => (
            <div key={key}>
              <dt>{key}</dt>
              <dd>{value}</dd>
            </div>
          ))}
          <div>
            <dt>已失效记录</dt>
            <dd>{b.n_retired}</dd>
          </div>
        </dl>
        {b.error_message && <p className="notice error">{b.error_message}</p>}
      </section>
    </>
  )
}
