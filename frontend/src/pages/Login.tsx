import { useState } from 'react'
import { Navigate, useSearchParams } from 'react-router-dom'
import { useSignIn, useUser } from '../api/auth'
import { Heading, Notice } from '../components/ui'

export function LoginPage() {
  const [register, setRegister] = useState(false)
  const [username, setUsername] = useState(''),
    [password, setPassword] = useState('')
  const sign = useSignIn(register),
    user = useUser()
  const [params] = useSearchParams()
  const next = params.get('next') ?? '/'
  if (user.data) {
    const safe = /^\/(?![\\/])/.test(next) && !/[\\\r\n\t]/.test(next)
    const destination = new URL(safe ? next : '/', window.location.origin)
    const path = destination.pathname + destination.search + destination.hash
    const local = destination.origin === window.location.origin && !destination.pathname.startsWith('//')
    return <Navigate replace to={local && destination.pathname !== '/login' ? path : '/'} />
  }
  function switchMode() {
    setRegister(!register)
    sign.reset()
    setPassword('')
  }
  return (
    <div className="login-wrap">
      <Heading section="用户账户" title={register ? '注册研究者' : '登录修复图谱'}>
        {register ? '创建账户后即可建立和比较自己的基因集合。' : '使用账户管理基因集合，或访问维护工具。'}
      </Heading>
      <form
        className="panel form-stack"
        onSubmit={(e) => {
          e.preventDefault()
          sign.mutate({ username: username.trim(), password })
        }}
      >
        <label className="field">
          用户名
          <input
            autoComplete="username"
            required
            value={username}
            onChange={(e) => setUsername(e.target.value)}
          />
        </label>
        <label className="field">
          密码
          <input
            type="password"
            autoComplete={register ? 'new-password' : 'current-password'}
            minLength={1}
            required
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </label>
        <Notice error={sign.error} />
        <button className="primary" disabled={sign.isPending}>
          {sign.isPending ? '正在提交…' : register ? '注册并登录' : '登录'}
        </button>
        <button type="button" className="text-btn" onClick={switchMode}>
          {register ? '已有账户，返回登录' : '注册研究者账户'}
        </button>
      </form>
      {import.meta.env.DEV && import.meta.env.VITE_USE_MOCKS === 'true' && (
        <div className="demo-info">
          <strong>Mock 演示账户</strong>
          <p>
            研究者 <code>researcher</code> · 维护者 <code>maintainer</code>
            <br />
            演示密码 <code>demo-only</code>
          </p>
        </div>
      )}
    </div>
  )
}
