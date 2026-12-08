import { useId, useState, type FormEvent } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useGeneSearch, useGoProteins, useGoTerms } from '../api/catalog'
import type { EvidenceCategory, Match } from '../api/types'
import { Helix } from '../components/Helix'
import {
  aspectNames,
  EvidenceSelect,
  GeneLink,
  geneUrl,
  Pager,
  proteinUrl,
  QueryState,
  Table,
} from '../components/ui'

const matches: Record<string, string> = {
  symbol: '基因符号',
  synonym: '别名',
  previous_symbol: '历史符号',
  hgnc_id: 'HGNC ID',
  ncbi_gene_id: 'NCBI Gene',
  ensembl_gene_id: 'Ensembl',
  accession: 'UniProt',
}
function useSearchState() {
  const [params, set] = useSearchParams()
  const page = Math.max(1, Number(params.get('page')) || 1)
  function changePage(n: number) {
    const next = new URLSearchParams(params)
    next.set('page', String(n))
    set(next)
  }
  return { params, set, page, changePage }
}
export function SearchPage() {
  const [params] = useSearchParams(),
    go = params.get('tab') === 'go'
  return (
    <>
      <div className="breadcrumb">
        数据库工作台 <span>/</span> 综合检索
      </div>
      <header className="hero">
        <div className="hero-copy">
          <div className="species">
            <i />
            HOMO SAPIENS <span> / </span> TAXON 9606
          </div>
          <h1>基因与蛋白质检索</h1>
          <p>从人类 DNA 修复基因出发，追溯蛋白质功能、GO 注释与实验依据。</p>
        </div>
        <Helix />
      </header>
      <section className="panel search-panel">
        <nav className="tabs" aria-label="检索方式">
          <Link to="/" aria-current={!go ? 'page' : undefined}>
            <span className="lens" aria-hidden="true" />
            基因检索
          </Link>
          <Link to="/?tab=go" aria-current={go ? 'page' : undefined}>
            <span className="pair-icon" aria-hidden="true" />双 GO 术语查询
          </Link>
        </nav>
        {go ? (
          <GoForm key={params.get('go_all') + (params.get('evidence_category') ?? '')} />
        ) : (
          <GeneForm key={(params.get('q') ?? '') + '/' + params.get('match')} />
        )}
      </section>
      {go ? <GoResults /> : <GeneResultsTable />}
    </>
  )
}
function GeneForm() {
  const { params, set } = useSearchState()
  const [q, setQ] = useState(params.get('q') ?? 'BRCA')
  const [match, setMatch] = useState<Match>(params.get('match') === 'exact' ? 'exact' : 'prefix')
  const examples = ['BRCA1', 'RAD51', 'HGNC:1100', 'P38398']
  if (import.meta.env.DEV && import.meta.env.VITE_USE_MOCKS === 'true') examples.push('DEMO_REPAIR')
  return (
    <form
      className="search-fields"
      onSubmit={(e) => {
        e.preventDefault()
        if (q.trim()) set({ q: q.trim(), match })
      }}
    >
      <div className="search-row">
        <label className="field grow">
          基因标识符
          <div className="input-search">
            <span className="lens" aria-hidden="true" />
            <input
              aria-label="基因标识符"
              required
              placeholder="输入基因符号、别名、稳定 ID 或 UniProt accession"
              value={q}
              onChange={(e) => setQ(e.target.value)}
            />
          </div>
        </label>
        <label className="field">
          匹配方式
          <select value={match} onChange={(e) => setMatch(e.target.value as Match)}>
            <option value="prefix">前缀匹配</option>
            <option value="exact">精确匹配</option>
          </select>
        </label>
        <button className="primary search-submit">
          检索 <span aria-hidden="true">→</span>
        </button>
      </div>
      <div className="examples">
        <span>试试这些</span>
        {examples.map((x) => (
          <button
            key={x}
            type="button"
            onClick={() => {
              setQ(x)
              setMatch('exact')
              set({ q: x, match: 'exact' })
            }}
          >
            {x}
          </button>
        ))}
      </div>
    </form>
  )
}
function GeneResultsTable() {
  const { params, page, changePage } = useSearchState()
  const q = (params.get('q') ?? 'BRCA').trim()
  const query = useGeneSearch({ q, match: params.get('match') === 'exact' ? 'exact' : 'prefix', page })
  return (
    <section className="panel results">
      <div className="section-head">
        <div>
          <span className="section-mark" />
          <h2>基因检索结果</h2>
          {query.data && <b className="number-chip">{query.data.total}</b>}
        </div>
        <span className="query-tag">
          查询 <code>{q}</code>
        </span>
      </div>
      {q ? <QueryState query={query} /> : <p className="empty">请输入基因标识符。</p>}
      {query.data && (
        <>
          {query.data.ambiguous && (
            <p className="notice warning" role="status">
              <strong>多个候选</strong> 本次检索命中多个基因，选择稳定 ID 可查看对应记录。
            </p>
          )}
          <Table
            headers={['基因符号', '稳定 ID', '基因全称', '匹配来源', '蛋白数']}
            empty={!query.data.items.length}
            message="未找到匹配的基因，可尝试前缀匹配或其他标识符。"
          >
            {query.data.items.map((g) => (
              <tr key={g.gene_id}>
                <td>
                  <GeneLink gene={g} />
                </td>
                <td>
                  <Link
                    className="id-link"
                    aria-label={
                      query.data?.ambiguous ? '选择 ' + g.symbol + '（' + g.stable_id + '）' : undefined
                    }
                    to={geneUrl(g.stable_id)}
                  >
                    {g.stable_id}
                  </Link>
                </td>
                <td>{g.full_name ?? '—'}</td>
                <td>
                  <span className="pill">{matches[g.match_type] ?? g.match_type}</span>{' '}
                  <small className="mono">{g.matched_term}</small>
                </td>
                <td className="mono">{g.n_proteins}</td>
              </tr>
            ))}
          </Table>
          <Pager data={query.data} onPage={changePage} />
        </>
      )}
    </section>
  )
}

function GoInput({ label, value, change }: { label: string; value: string; change: (v: string) => void }) {
  const id = useId()
  const [open, setOpen] = useState(false),
    [active, setActive] = useState(-1),
    [page, setPage] = useState(1)
  const query = useGoTerms({ q: value.trim(), page }, open)
  const options = query.data?.items ?? []
  function choose(v: string) {
    change(v)
    setOpen(false)
    setActive(-1)
  }
  return (
    <div
      className="go-picker grow"
      onBlur={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget)) setOpen(false)
      }}
    >
      <label className="field">
        {label}
        <input
          role="combobox"
          aria-autocomplete="list"
          aria-controls={id}
          aria-expanded={open}
          autoComplete="off"
          aria-activedescendant={open && active >= 0 ? id + '-' + active : undefined}
          required
          value={value}
          placeholder="GO ID 或英文名称前缀"
          onFocus={() => setOpen(true)}
          onChange={(e) => {
            change(e.target.value)
            setPage(1)
            setActive(-1)
            setOpen(true)
          }}
          onKeyDown={(e) => {
            if (e.key === 'Escape') setOpen(false)
            if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
              e.preventDefault()
              setOpen(true)
              setActive((i) =>
                Math.max(0, Math.min(options.length - 1, i + (e.key === 'ArrowDown' ? 1 : -1))),
              )
            }
            if (e.key === 'Enter' && open && options[active]) {
              e.preventDefault()
              choose(options[active].go_id)
            }
          }}
        />
      </label>
      {open && (
        <div className="suggestions">
          <div id={id} role="listbox" aria-label={label + '候选'}>
            {options.map((o, i) => (
              <button
                type="button"
                key={o.go_id}
                id={id + '-' + i}
                role="option"
                aria-selected={i === active}
                onMouseDown={(e) => e.preventDefault()}
                onClick={() => choose(o.go_id)}
              >
                <strong>{o.go_id}</strong>
                <small>{aspectNames[o.aspect]}</small>
                <span>{o.name}</span>
              </button>
            ))}
          </div>
          {value.trim() ? (
            <QueryState query={query} />
          ) : (
            <p className="empty">输入 GO ID 或名称前缀以查找候选。</p>
          )}
          {query.data && !options.length && <p className="empty">没有匹配术语</p>}
          {query.data && query.data.total > query.data.page_size && (
            <Pager data={query.data} onPage={setPage} />
          )}
        </div>
      )}
    </div>
  )
}
const defaultPair = 'GO:0006281,GO:0005634'
function GoForm() {
  const { params, set } = useSearchState()
  const [one, two] = (params.get('go_all') || defaultPair).split(',')
  const [a, setA] = useState(one),
    [b, setB] = useState(two ?? '')
  const [ev, setEv] = useState<EvidenceCategory | ''>(
    (params.get('evidence_category') ?? '') as EvidenceCategory | '',
  )
  const [error, setError] = useState('')
  function submit(e: FormEvent) {
    e.preventDefault()
    const ids = [a, b].map((v) => v.trim().toUpperCase())
    if (ids.some((v) => !/^GO:\d{7}$/.test(v)) || ids[0] === ids[1]) {
      setError('请选择两个不同的 GO 标识符。')
      return
    }
    setError('')
    set({ tab: 'go', go_all: ids.join(','), ...(ev ? { evidence_category: ev } : {}) })
  }
  return (
    <form className="search-fields" onSubmit={submit}>
      <div className="search-row">
        <GoInput label="第一个 GO 术语" value={a} change={setA} />
        <GoInput label="第二个 GO 术语" value={b} change={setB} />
        <EvidenceSelect value={ev} onChange={setEv} />
        <button className="primary search-submit">
          查询 <span aria-hidden="true">→</span>
        </button>
      </div>
      <p className="hint">检索同时具有两项直接正向注释的蛋白质。输入名称可选择 GO 术语。</p>
      {error && (
        <p role="alert" className="notice warning">
          {error}
        </p>
      )}
    </form>
  )
}
function GoResults() {
  const { params, page, changePage } = useSearchState()
  const ids = (params.get('go_all') || defaultPair).split(',')
  const query = useGoProteins({
    go_all: ids,
    evidence_category: (params.get('evidence_category') || undefined) as EvidenceCategory | undefined,
    page,
  })
  return (
    <section className="panel results">
      <div className="section-head">
        <div>
          <span className="section-mark" />
          <h2>共同注释蛋白质</h2>
          {query.data && <b className="number-chip">{query.data.total}</b>}
        </div>
      </div>
      {ids.length === 2 ? (
        <QueryState query={query} />
      ) : (
        <p role="alert" className="notice warning">
          请输入两个不同的 GO 标识符。
        </p>
      )}
      {query.data && (
        <>
          <Table headers={['UniProt', '蛋白质名称', '基因', ...ids]} empty={!query.data.items.length}>
            {query.data.items.map((p) => (
              <tr key={p.accession}>
                <td>
                  <Link className="gene-link" to={proteinUrl(p.accession)}>
                    {p.accession}
                  </Link>
                </td>
                <td>{p.protein_name}</td>
                <td>
                  {p.genes.map((g) => (
                    <GeneLink gene={g} key={g.gene_id} />
                  ))}
                </td>
                {ids.map((id) => (
                  <td key={id}>
                    {p.evidence_per_term[id]?.map((code) => (
                      <span className="pill mono" key={code}>
                        {code}
                      </span>
                    ))}
                  </td>
                ))}
              </tr>
            ))}
          </Table>
          <Pager data={query.data} onPage={changePage} />
        </>
      )}
    </section>
  )
}
