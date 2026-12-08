import { useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { useUser } from '../api/auth'
import { useToken } from '../auth/session'
import {
  exportComparison,
  exportSet,
  useAddMembers,
  useCompare,
  useCreateSet,
  useDeleteSet,
  useRemoveMember,
  useSet,
  useSetOptions,
  useSets,
  useUpdateSet,
} from '../api/sets'
import type { AddMembers, AddResult, GeneSet, SetInput, SetOperation } from '../api/types'
import {
  date,
  Download,
  GeneLink,
  Heading,
  LocalList,
  LoginRedirect,
  Metric,
  Notice,
  Pager,
  QueryState,
  Table,
} from '../components/ui'

function SetForm({
  initial,
  submit,
  pending,
  label,
}: {
  initial?: SetInput
  submit: (val: SetInput) => void
  pending: boolean
  label: string
}) {
  const [name, setName] = useState(initial?.name ?? ''),
    [description, setDescription] = useState(initial?.description ?? '')
  const [pub, setPublic] = useState(initial?.is_public ?? false)
  return (
    <form
      className="form-stack"
      onSubmit={(e) => {
        e.preventDefault()
        if (name.trim()) submit({ name: name.trim(), description: description.trim(), is_public: pub })
      }}
    >
      <label className="field">
        集合名称
        <input required maxLength={100} value={name} onChange={(e) => setName(e.target.value)} />
      </label>
      <label className="field">
        描述
        <textarea value={description} rows={2} onChange={(e) => setDescription(e.target.value)} />
      </label>
      <label className="check">
        <input type="checkbox" checked={pub} onChange={(e) => setPublic(e.target.checked)} />
        公开集合，允许他人读取和比较
      </label>
      <button className="primary" disabled={!name.trim() || pending}>
        {label}
      </button>
    </form>
  )
}
export function SetsPage() {
  const [creating, setCreating] = useState(false)
  const [params, update] = useSearchParams()
  const token = useToken()
  const scope = params.get('scope') === 'mine' || (!params.has('scope') && token) ? 'mine' : 'readable'
  const page = Math.max(1, Number(params.get('page')) || 1)
  const needsLogin = scope === 'mine' && !token
  const sets = useSets(page, scope, !needsLogin),
    create = useCreateSet(),
    user = useUser().data,
    navigate = useNavigate()
  if (needsLogin) return <LoginRedirect />
  const canCreate = user?.role === 'researcher'
  return (
    <>
      <Heading
        section="研究工作区"
        title="基因集合"
        action={
          <Link className="secondary inline-button" to="/sets/compare">
            比较集合 →
          </Link>
        }
      >
        浏览公开集合，管理自己的候选基因。
      </Heading>
      <section className="panel">
        <div className="section-head">
          <div>
            <span className="section-mark" />
            <h2>{scope === 'mine' ? '我的集合' : '可访问的集合'}</h2>
          </div>
          {canCreate ? (
            <button className="primary" onClick={() => setCreating(!creating)}>
              {creating ? '收起表单' : '新建集合'}
            </button>
          ) : (
            !token && <Link to="/login?next=%2Fsets%3Fscope%3Dmine">登录后新建集合 →</Link>
          )}
        </div>
        <nav className="tabs" aria-label="集合范围">
          <Link aria-current={scope === 'mine' ? 'page' : undefined} to="/sets?scope=mine">
            我的集合
          </Link>
          <Link aria-current={scope === 'readable' ? 'page' : undefined} to="/sets?scope=readable">
            可读集合
          </Link>
        </nav>
        {creating && canCreate && (
          <div className="inner-form">
            <SetForm
              pending={create.isPending}
              label="创建集合"
              submit={(val) => create.mutate(val, { onSuccess: (s) => navigate('/sets/' + s.set_id) })}
            />
            <Notice error={create.error} />
          </div>
        )}
        <QueryState query={sets} />
        {sets.data && (
          <>
            <Table
              headers={['集合名称', '基因数', '可见性', '所有者', '更新日期']}
              empty={!sets.data.items.length}
              message={scope === 'mine' ? '你还没有集合' : '暂无可访问的集合'}
            >
              {sets.data.items.map((s) => (
                <tr key={s.set_id}>
                  <td>
                    <Link className="strong-link" to={'/sets/' + s.set_id}>
                      {s.name}
                    </Link>
                    <small className="sub">{s.description}</small>
                  </td>
                  <td className="mono">{s.n_members}</td>
                  <td>
                    <span className="pill">{s.is_public ? '公开' : '私有'}</span>
                  </td>
                  <td>{s.owner_id === user?.user_id ? '我' : '#' + s.owner_id}</td>
                  <td className="mono">{date(s.updated_at)}</td>
                </tr>
              ))}
            </Table>
            <Pager data={sets.data} onPage={(n) => update({ scope, page: String(n) })} />
          </>
        )}
      </section>
    </>
  )
}

function CandidateChoice({ id, entry }: { id: number; entry: AddResult['ambiguous'][number] }) {
  const [selected, select] = useState('')
  const add = useAddMembers(id)
  return (
    <form
      className="row"
      onSubmit={(event) => {
        event.preventDefault()
        if (selected) add.mutate({ identifiers: [selected] })
      }}
    >
      <label className="field">
        为 {entry.input} 选择基因
        <select
          value={selected}
          onChange={(event) => {
            select(event.target.value)
            add.reset()
          }}
        >
          <option value="">选择候选基因</option>
          {entry.candidates.map((g) => (
            <option key={g.gene_id} value={g.stable_id}>
              {g.symbol} · {g.stable_id}
            </option>
          ))}
        </select>
      </label>
      <button className="secondary" disabled={!selected || add.isPending || add.isSuccess}>
        加入所选候选
      </button>
      <Notice error={add.error} />
      {add.data && (
        <span role="status">
          {selected} {add.data.added ? '已加入集合' : '已在集合中'}
        </span>
      )}
    </form>
  )
}

export function BatchResult({ result, resolveIn }: { result: AddResult; resolveIn?: number }) {
  return (
    <div className="batch-result" aria-live="polite">
      <h3>批量添加结果</h3>
      <div className="result-counts">
        <strong>已添加 {result.added}</strong>
        <span>已存在 {result.already_present}</span>
        <span>未映射 {result.unmapped.length}</span>
        <span>有歧义 {result.ambiguous.length}</span>
      </div>
      {result.unmapped.length > 0 && (
        <>
          <h4>未映射的标识符</h4>
          <LocalList
            items={result.unmapped}
            render={(rows) => (
              <p className="tokens">
                {rows.map((v, i) => (
                  <code key={i}>{v}</code>
                ))}
              </p>
            )}
          />
        </>
      )}
      {result.ambiguous.length > 0 && (
        <>
          <h4>歧义标识符及候选</h4>
          <LocalList
            items={result.ambiguous}
            render={(rows) => (
              <Table headers={['输入', '候选基因']}>
                {rows.map((r, i) => (
                  <tr key={i}>
                    <td className="mono">{r.input}</td>
                    <td>
                      {r.candidates.map((g) => (
                        <span className="candidate" key={g.gene_id}>
                          <GeneLink gene={g} /> <code>{g.stable_id}</code>
                        </span>
                      ))}
                      {resolveIn !== undefined && <CandidateChoice id={resolveIn} entry={r} />}
                    </td>
                  </tr>
                ))}
              </Table>
            )}
          />
        </>
      )}
    </div>
  )
}
function AddPanel({ id }: { id: number }) {
  const [raw, setRaw] = useState(''),
    [rule, setRule] = useState<AddMembers['on_ambiguous']>('skip')
  const add = useAddMembers(id)
  const ids = raw
    .trim()
    .split(/[\s,，;；]+/)
    .filter(Boolean)
  return (
    <section className="panel content">
      <h2>批量添加成员</h2>
      <form
        className="form-stack"
        onSubmit={(e) => {
          e.preventDefault()
          if (ids.length && ids.length <= 500) add.mutate({ identifiers: ids, on_ambiguous: rule })
        }}
      >
        <label className="field">
          基因标识符
          <textarea
            rows={3}
            placeholder="每行一个，或用空格、逗号分隔"
            value={raw}
            onChange={(e) => setRaw(e.target.value)}
          />
        </label>
        <div className="row">
          <label className="field">
            歧义处理
            <select value={rule} onChange={(e) => setRule(e.target.value as AddMembers['on_ambiguous'])}>
              <option value="skip">跳过歧义标识符</option>
              <option value="all">添加全部候选</option>
            </select>
          </label>
          <button className="primary" disabled={!ids.length || ids.length > 500 || add.isPending}>
            添加成员
          </button>
          <small>{ids.length} / 500 个标识符</small>
        </div>
        {ids.length > 500 && (
          <p role="alert" className="notice warning">
            每次最多添加 500 个标识符，请分批提交。
          </p>
        )}
      </form>
      <Notice error={add.error} />
      {add.data && (
        <BatchResult
          key={add.submittedAt}
          result={add.data}
          resolveIn={add.variables?.on_ambiguous === 'all' ? undefined : id}
        />
      )}
    </section>
  )
}
function SetSettings({ set }: { set: GeneSet }) {
  const [confirm, setConfirm] = useState(false),
    update = useUpdateSet(set.set_id),
    remove = useDeleteSet(set.set_id),
    navigate = useNavigate()
  return (
    <details className="panel content">
      <summary>集合设置</summary>
      <SetForm
        initial={set}
        pending={update.isPending}
        label="保存设置"
        submit={(value) => update.mutate(value)}
      />
      <Notice error={update.error} />
      {update.isSuccess && (
        <p role="status" className="notice success">
          设置已保存
        </p>
      )}
      <div className="danger-row">
        {confirm ? (
          <>
            <span>删除后将同时移除全部成员。</span>
            <button
              className="danger"
              disabled={remove.isPending}
              onClick={() =>
                remove.mutate(undefined, { onSuccess: () => navigate('/sets', { replace: true }) })
              }
            >
              确认删除集合
            </button>
            <button className="secondary" onClick={() => setConfirm(false)}>
              取消
            </button>
          </>
        ) : (
          <button className="danger" onClick={() => setConfirm(true)}>
            删除集合
          </button>
        )}
      </div>
      <Notice error={remove.error} />
    </details>
  )
}
function SetView({ id }: { id: number }) {
  const [page, setPage] = useState(1)
  const query = useSet(id, page),
    remove = useRemoveMember(id),
    user = useUser().data
  const s = query.data
  if (!s) return <QueryState query={query} />
  const owner = s.owner_id === user?.user_id
  return (
    <>
      <div className="breadcrumb">
        <Link to="/sets">基因集合</Link>
        <span>/</span> 集合详情
      </div>
      <Heading
        section={'基因集合 · ' + (s.is_public ? '公开' : '私有')}
        title={s.name}
        action={
          <Link className="secondary inline-button" to={'/sets/compare?a=' + id}>
            比较集合 →
          </Link>
        }
      >
        {s.description}
      </Heading>
      <section className="panel">
        <div className="section-head">
          <div>
            <span className="section-mark" />
            <h2>集合成员</h2>
            <b className="number-chip">{s.n_members}</b>
          </div>
          <div className="row">
            <Download action={() => exportSet(id, 'tsv')}>导出 TSV</Download>
            <Download action={() => exportSet(id, 'csv')}>导出 CSV</Download>
          </div>
        </div>
        <Table
          headers={['基因符号', '稳定 ID', '加入日期', ...(owner ? ['操作'] : [])]}
          empty={!s.members.length}
          message="该集合暂无成员"
        >
          {s.members.map((m) => (
            <tr key={m.gene_id}>
              <td>
                <GeneLink gene={m} />
              </td>
              <td className="mono">{m.stable_id}</td>
              <td className="mono">{date(m.added_at)}</td>
              {owner && (
                <td>
                  <button
                    className="text-btn danger-text"
                    disabled={remove.isPending}
                    aria-label={'移除 ' + m.symbol}
                    onClick={() =>
                      remove.mutate(m.gene_id, {
                        onSuccess: () => {
                          if (page > 1 && s.members.length === 1) setPage(page - 1)
                        },
                      })
                    }
                  >
                    移除
                  </button>
                </td>
              )}
            </tr>
          ))}
        </Table>
        <Notice error={remove.error} />
        <Pager data={s} onPage={setPage} />
      </section>
      {owner && (
        <>
          <AddPanel id={id} />
          <SetSettings set={s} />
        </>
      )}
    </>
  )
}
export function SetPage() {
  const id = Number(useParams().id)
  return <SetView key={id} id={id} />
}

const operations: Record<SetOperation, string> = {
  intersection: '交集 A ∩ B',
  union: '并集 A ∪ B',
  a_minus_b: '差集 A − B',
  b_minus_a: '差集 B − A',
}
export function ComparePage() {
  const sets = useSetOptions()
  const [params, update] = useSearchParams()
  const options = sets.data ?? []
  const a = Number(params.get('a')) || options[0]?.set_id || 0
  const b = Number(params.get('b')) || options.find((s) => s.set_id !== a)?.set_id || 0
  const op = (params.get('op') || 'intersection') as SetOperation
  const page = Math.max(1, Number(params.get('page')) || 1)
  function change(values: Record<string, string>) {
    update({ a: String(a), b: String(b), op, page: '1', ...values })
  }
  const input = { a, b, op, page },
    result = useCompare(input),
    data = result.data
  const counts = data?.counts
  return (
    <>
      <div className="breadcrumb">
        <Link to="/sets">基因集合</Link>
        <span>/</span> 比较集合
      </div>
      <Heading section="集合分析" title="比较基因集合">
        选择两个可读集合，查看交集、并集或单侧差集中的基因。
      </Heading>
      <section className="panel content">
        <QueryState query={sets} />
        {sets.data && (
          <div className="filters flush">
            {(['a', 'b'] as const).map((key) => (
              <label key={key} className="field grow">
                集合 {key.toUpperCase()}
                <select value={key === 'a' ? a : b} onChange={(e) => change({ [key]: e.target.value })}>
                  <option disabled value="0">
                    选择集合
                  </option>
                  {options.map((s) => (
                    <option value={s.set_id} key={s.set_id}>
                      {s.name}
                    </option>
                  ))}
                </select>
              </label>
            ))}
            <label className="field">
              集合运算
              <select value={op} onChange={(e) => change({ op: e.target.value })}>
                {Object.entries(operations).map(([k, v]) => (
                  <option key={k} value={k}>
                    {v}
                  </option>
                ))}
              </select>
            </label>
          </div>
        )}
        {sets.data && options.length < 2 && (
          <p className="hint">
            请选择两个集合。<Link to="/sets">前往基因集合</Link>
          </p>
        )}
      </section>
      {Boolean(a && b) && (
        <>
          <QueryState query={result} />
          {data && counts && (
            <>
              <div className="metrics six">
                <Metric name="集合 A" value={counts.a} />
                <Metric name="集合 B" value={counts.b} />
                <Metric name="交集" value={counts.intersection} />
                <Metric name="并集" value={counts.union} />
                <Metric name="仅 A" value={counts.a_only} />
                <Metric name="仅 B" value={counts.b_only} />
              </div>
              <section className="panel">
                <div className="section-head">
                  <h2>{operations[op]} · 结果</h2>
                  <Download action={() => exportComparison(input)}>导出比较结果 TSV</Download>
                </div>
                <Table
                  headers={['基因符号', '稳定 ID']}
                  empty={!data.items.length}
                  message="当前运算的结果为空"
                >
                  {data.items.map((g) => (
                    <tr key={g.gene_id}>
                      <td>
                        <GeneLink gene={g} />
                      </td>
                      <td className="mono">{g.stable_id}</td>
                    </tr>
                  ))}
                </Table>
                <Pager data={data} onPage={(n) => change({ page: String(n) })} />
              </section>
            </>
          )}
        </>
      )}
    </>
  )
}
