import { useEffect, useState, type FormEvent, type ReactNode } from 'react'
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { useHealth, useMeta } from '../api/catalog'
import { useUser } from '../api/auth'
import { setToken, useToken } from '../auth/session'
import { LoginRedirect, loginPath, Notice, roleNames } from './ui'

export function Layout() {
  const [term, setTerm] = useState('')
  const location = useLocation()
  const navigate = useNavigate()
  const user = useUser().data
  const meta = useMeta()
  const health = useHealth()
  useEffect(() => {
    window.scrollTo?.(0, 0)
  }, [location.pathname])
  function search(e: FormEvent) {
    e.preventDefault()
    if (term.trim()) {
      navigate('/?q=' + encodeURIComponent(term.trim()) + '&match=exact')
      setTerm('')
    }
  }
  return (
    <div className="shell">
      <a href="#main" className="skip">
        跳至正文
      </a>
      <header className="mast">
        <div className="mast-inner">
          <Link to="/" className="brand" aria-label="修复图谱首页">
            <span className="brand-glyph" aria-hidden="true">
              <i />
              <i />
              <i />
            </span>
            <span>
              修复图谱<small>REPAIR ATLAS</small>
            </span>
          </Link>
          <nav className="main-nav" aria-label="主导航">
            <NavLink to="/" end>
              综合检索
            </NavLink>
            <NavLink to="/sets">基因集合</NavLink>
            <NavLink to="/stats">注释统计</NavLink>
            {user?.role === 'maintainer' && <NavLink to="/imports">导入报告</NavLink>}
          </nav>
          <div className="mast-tools">
            <form className="top-search" onSubmit={search} role="search">
              <span className="lens" aria-hidden="true" />
              <input
                aria-label="顶栏基因检索"
                placeholder="快速检索基因"
                value={term}
                onChange={(e) => setTerm(e.target.value)}
              />
            </form>
            {user ? (
              <div className="account">
                <span>
                  {user.username}
                  <small>{roleNames[user.role]}</small>
                </span>
                <button className="text-btn" onClick={() => setToken(null)}>
                  退出
                </button>
              </div>
            ) : (
              <Link className="login-link" to={loginPath(location)}>
                登录
              </Link>
            )}
          </div>
        </div>
      </header>
      <main id="main" className="container">
        <Outlet />
      </main>
      <footer>
        <div className="container footer-inner">
          <div>
            <strong>修复图谱</strong>
            <span>UniProt (CC BY 4.0) · Gene Ontology (CC BY 4.0)</span>
          </div>
          <div className="footer-meta">
            <span>
              <i className={'status-dot ' + (health.data?.status === 'ok' ? 'up' : '')} />
              {health.isPending ? '连接中' : health.isError ? '服务不可用' : 'API ' + health.data?.status}
              {import.meta.env.DEV && import.meta.env.VITE_USE_MOCKS === 'true' && ' · 模拟数据'}
            </span>
            {meta.isPending && <span>正在读取数据版本…</span>}
            {meta.data?.length === 0 && <span>暂无成功导入的数据版本</span>}
            {meta.data?.map((item) => (
              <span key={item.source}>
                {item.source} {item.source_version} · 快照 {item.snapshot_id} · 批次 #{item.batch_id}
              </span>
            ))}
            {meta.isError && <span>版本信息暂不可用</span>}
          </div>
        </div>
      </footer>
    </div>
  )
}
export function MaintainerOnly({ children }: { children: ReactNode }) {
  const user = useUser(),
    token = useToken()
  if (!token) return <LoginRedirect />
  if (user.error) return <Notice error={user.error} />
  if (!user.data) return <p className="empty">正在核对角色…</p>
  if (user.data.role !== 'maintainer')
    return (
      <section className="panel standalone">
        <h1>需要维护者权限</h1>
        <p>当前账户为研究者，导入报告仅对维护者开放。</p>
        <Link to="/">返回综合检索</Link>
      </section>
    )
  return children
}
