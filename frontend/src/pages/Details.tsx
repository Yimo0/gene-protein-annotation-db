import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useUser } from '../api/auth'
import { useAnnotations, useGene, useProtein } from '../api/catalog'
import { useAddMembers, useSetOptions } from '../api/sets'
import { useNotes, useSaveNote } from '../api/curation'
import { ApiError } from '../api/client'
import type { Aspect, EvidenceCategory, GeneDetail, Note, NoteConflict, ProteinDetail } from '../api/types'
import {
  aspectNames,
  date,
  EvidenceSelect,
  evidenceNames,
  GeneLink,
  geneUrl,
  Heading,
  LocalList,
  Metric,
  Notice,
  Pager,
  proteinUrl,
  QueryState,
  RefLinks,
  Table,
} from '../components/ui'

function AddGene({ gene }: { gene: GeneDetail }) {
  const user = useUser().data
  const sets = useSetOptions('mine', Boolean(user))
  const owned = sets.data ?? []
  const [selected, select] = useState<number | null>(null)
  const id = selected ?? owned[0]?.set_id ?? 0
  const add = useAddMembers(id)
  return (
    <section className="panel content">
      <h2>加入基因集合</h2>
      {gene.gene_sets.length > 0 && (
        <p>
          已加入{' '}
          {gene.gene_sets.map((s) => (
            <Link className="tag-link" key={s.set_id} to={'/sets/' + s.set_id}>
              {s.name}
            </Link>
          ))}
        </p>
      )}
      {user ? (
        <>
          <QueryState query={sets} />
          {sets.data &&
            (owned.length ? (
              <form
                className="row"
                onSubmit={(e) => {
                  e.preventDefault()
                  add.mutate({ identifiers: [gene.stable_id], on_ambiguous: 'skip' })
                }}
              >
                <label className="field">
                  我的集合
                  <select
                    value={id}
                    onChange={(e) => {
                      select(Number(e.target.value))
                      add.reset()
                    }}
                  >
                    {owned.map((s) => (
                      <option key={s.set_id} value={s.set_id}>
                        {s.name}
                      </option>
                    ))}
                  </select>
                </label>
                <button className="primary" disabled={add.isPending}>
                  加入集合
                </button>
              </form>
            ) : user.role === 'researcher' ? (
              <Link to="/sets?scope=mine">创建第一个集合 →</Link>
            ) : (
              <p className="muted">当前账户暂无可添加成员的集合。</p>
            ))}
          <Notice error={add.error} />
          {add.data && (
            <p role="status" className="notice success">
              {add.data.added ? '已加入所选集合' : '该基因已在集合中'}
            </p>
          )}
        </>
      ) : (
        <Link
          className="secondary inline-button"
          to={'/login?next=' + encodeURIComponent(geneUrl(gene.stable_id))}
        >
          登录后加入集合 →
        </Link>
      )}
    </section>
  )
}
export function GenePage() {
  const id = useParams().stableId ?? '',
    query = useGene(id),
    g = query.data
  if (!g) return <QueryState query={query} />
  return (
    <>
      <div className="breadcrumb">
        <Link to="/">综合检索</Link>
        <span>/</span> 基因详情
      </div>
      <Heading section="基因详情" title={g.symbol}>
        {g.full_name ?? '暂无基因全称'} <span className="pill mono">{g.stable_id}</span>
      </Heading>
      <section className="panel">
        <div className="section-head">
          <div>
            <span className="section-mark" />
            <h2>对应蛋白质</h2>
          </div>
        </div>
        <LocalList
          items={g.proteins}
          render={(rows) => (
            <Table headers={['UniProt accession', '蛋白质名称', '审阅状态', '映射来源']} empty={!rows.length}>
              {rows.map((p) => (
                <tr key={p.accession}>
                  <td>
                    <Link className="gene-link" to={proteinUrl(p.accession)}>
                      {p.accession}
                    </Link>
                  </td>
                  <td>{p.protein_name}</td>
                  <td>{p.reviewed ? '已审阅' : '未审阅'}</td>
                  <td>{p.mapping_sources.join(' · ')}</td>
                </tr>
              ))}
            </Table>
          )}
        />
      </section>
      <div className="two-column">
        <section className="panel">
          <div className="section-head">
            <h2>别名及交叉标识符</h2>
          </div>
          <LocalList
            items={g.aliases}
            render={(rows) => (
              <Table headers={['标识符', '类型', '来源']} empty={!rows.length}>
                {rows.map((a) => (
                  <tr key={a.alias_type + a.alias}>
                    <td className="mono">{a.alias}</td>
                    <td>{a.alias_type}</td>
                    <td>{a.source}</td>
                  </tr>
                ))}
              </Table>
            )}
          />
        </section>
        <AddGene key={g.stable_id} gene={g} />
      </div>
    </>
  )
}

function AnnotationTable({ accession }: { accession: string }) {
  const [aspect, setAspect] = useState<Aspect | ''>(''),
    [ev, setEv] = useState<EvidenceCategory | ''>('')
  const [includeNot, setNot] = useState(false),
    [page, setPage] = useState(1)
  const query = useAnnotations(accession, {
    aspect: aspect || undefined,
    evidence_category: ev || undefined,
    include_not: includeNot,
    page,
  })
  const maintainer = useUser().data?.role === 'maintainer'
  return (
    <section className="panel">
      <div className="section-head">
        <div>
          <span className="section-mark" />
          <h2>GO 注释与证据</h2>
          {query.data && <b className="number-chip">{query.data.total}</b>}
        </div>
      </div>
      <div className="filters">
        <label className="field">
          GO 类别
          <select
            value={aspect}
            onChange={(e) => {
              setAspect(e.target.value as Aspect | '')
              setPage(1)
            }}
          >
            <option value="">全部类别</option>
            {Object.entries(aspectNames).map(([k, v]) => (
              <option value={k} key={k}>
                {v} · {k}
              </option>
            ))}
          </select>
        </label>
        <EvidenceSelect
          value={ev}
          onChange={(e) => {
            setEv(e)
            setPage(1)
          }}
        />
        <label className="check">
          <input
            type="checkbox"
            checked={includeNot}
            onChange={(e) => {
              setNot(e.target.checked)
              setPage(1)
            }}
          />
          包含 NOT 注释
        </label>
      </div>
      <QueryState query={query} />
      {query.data && (
        <>
          <Table
            headers={['GO 术语', '类别 / 关系', '证据', '文献引用', '来源 / 批次']}
            empty={!query.data.items.length}
          >
            {query.data.items.map((a) => (
              <tr key={a.annotation_id}>
                <td>
                  <strong className="mono">{a.go_id}</strong>
                  <small className="sub">{a.go_name}</small>
                </td>
                <td>
                  {a.is_not && <b className="not">NOT</b>} {aspectNames[a.aspect]}
                  <small className="sub mono">{a.relation}</small>
                </td>
                <td>
                  <span className="pill mono">{a.evidence_code}</span> {evidenceNames[a.evidence_category]}
                  {a.with_from && <small className="sub">{a.with_from}</small>}
                </td>
                <td>
                  <RefLinks value={a.reference} />
                </td>
                <td>
                  {a.assigned_by} · {a.source_version}
                  <small className="sub">
                    {a.annotation_date} ·{' '}
                    {maintainer ? (
                      <Link to={'/imports/' + a.batch_id}>批次 #{a.batch_id}</Link>
                    ) : (
                      '批次 #' + a.batch_id
                    )}
                  </small>
                </td>
              </tr>
            ))}
          </Table>
          <Pager data={query.data} onPage={setPage} />
        </>
      )}
    </section>
  )
}

type Draft = Pick<Note, 'body' | 'version'> & { note_id?: number }
function Notes({ proteinId }: { proteinId: number }) {
  const target = { target_type: 'protein' as const, target_id: proteinId }
  const [page, setPage] = useState(1),
    [draft, edit] = useState<Draft | null>(null)
  const notes = useNotes(target, page),
    save = useSaveNote(target),
    user = useUser().data
  const details =
    save.error instanceof ApiError && save.error.status === 409 && save.error.code === 'version_conflict'
      ? (save.error.details as Partial<NoteConflict>)
      : undefined
  const conflict =
    details?.current && typeof details.current_version === 'number'
      ? { current: details.current, current_version: details.current_version }
      : null
  function begin(d: Draft | null) {
    save.reset()
    edit(d)
  }
  return (
    <section className="panel content">
      <div className="section-head plain">
        <h2>维护者备注</h2>
        {user?.role === 'maintainer' && !draft && (
          <button className="secondary" onClick={() => begin({ body: '', version: 1 })}>
            添加备注
          </button>
        )}
      </div>
      <QueryState query={notes} />
      {notes.data && (
        <>
          {!notes.data.items.length && <p className="muted">暂无备注</p>}
          {notes.data.items.map((n) => (
            <article className="note" key={n.note_id}>
              <p>{n.body}</p>
              <small>
                版本 {n.version} · {date(n.updated_at)}
              </small>
              {user?.role === 'maintainer' && !draft && (
                <button
                  className="text-btn"
                  onClick={() => begin({ note_id: n.note_id, body: n.body, version: n.version })}
                >
                  编辑备注
                </button>
              )}
            </article>
          ))}
          {notes.data.total > notes.data.page_size && <Pager data={notes.data} onPage={setPage} />}
        </>
      )}
      {draft && (
        <form
          className="form-stack"
          onSubmit={(e) => {
            e.preventDefault()
            if (draft.body.trim()) save.mutate(draft, { onSuccess: () => edit(null) })
          }}
        >
          <label className="field">
            备注内容
            <textarea
              required
              rows={3}
              value={draft.body}
              onChange={(e) => edit({ ...draft, body: e.target.value })}
            />
          </label>
          {conflict ? (
            <div className="notice warning" role="alert">
              <strong>备注版本冲突，已保留你的草稿。</strong>
              <p>
                最新版本 {conflict.current_version} · {conflict.current.body}
              </p>
              <button
                type="button"
                className="secondary"
                onClick={() => begin({ ...draft, version: conflict.current_version })}
              >
                基于最新版本继续编辑
              </button>
            </div>
          ) : (
            <Notice error={save.error} />
          )}
          <div className="row">
            <button className="primary" disabled={save.isPending || Boolean(conflict) || !draft.body.trim()}>
              保存备注
            </button>
            <button type="button" className="secondary" onClick={() => begin(null)}>
              取消
            </button>
          </div>
        </form>
      )}
    </section>
  )
}

function ProteinView({ p }: { p: ProteinDetail }) {
  return (
    <>
      <div className="breadcrumb">
        <Link to="/">综合检索</Link>
        <span>/</span> 蛋白质详情
      </div>
      <Heading
        section={'蛋白质详情 · ' + (p.reviewed ? 'Swiss-Prot reviewed' : 'UniProt')}
        title={p.accession}
      >
        {p.protein_name}
      </Heading>
      <div className="protein-info">
        <span>
          对应基因{' '}
          {p.genes.map((g) => (
            <GeneLink gene={g} key={g.gene_id} />
          ))}
        </span>
        <span>
          条目 <code>{p.entry_name}</code>
        </span>
        <span>
          序列长度 <code>{p.seq_length} aa</code>
        </span>
      </div>
      <div className="metrics">
        <Metric name="正向注释" value={p.summary.n_annotations} />
        <Metric name="不同 GO 术语" value={p.summary.n_go_terms} />
        <Metric name="实验证据注释" value={p.summary.n_experimental} />
      </div>
      <AnnotationTable accession={p.accession} />
      <Notes proteinId={p.protein_id} />
    </>
  )
}
export function ProteinPage() {
  const query = useProtein(useParams().accession ?? '')
  return query.data ? <ProteinView key={query.data.accession} p={query.data} /> : <QueryState query={query} />
}
