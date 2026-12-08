import { Link, Route, Routes } from 'react-router-dom'
import { Layout, MaintainerOnly } from './components/Layout'
import { SearchPage } from './pages/Search'
import { GenePage, ProteinPage } from './pages/Details'
import { ComparePage, SetPage, SetsPage } from './pages/Sets'
import { BatchPage, ImportsPage, StatsPage } from './pages/Reports'
import { LoginPage } from './pages/Login'

export function AppRoutes() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<SearchPage />} />
        <Route path="genes/:stableId" element={<GenePage />} />
        <Route path="proteins/:accession" element={<ProteinPage />} />
        <Route path="sets" element={<SetsPage />} />
        <Route path="sets/compare" element={<ComparePage />} />
        <Route path="sets/:id" element={<SetPage />} />
        <Route path="stats" element={<StatsPage />} />
        <Route
          path="imports"
          element={
            <MaintainerOnly>
              <ImportsPage />
            </MaintainerOnly>
          }
        />
        <Route
          path="imports/:id"
          element={
            <MaintainerOnly>
              <BatchPage />
            </MaintainerOnly>
          }
        />
        <Route path="login" element={<LoginPage />} />
        <Route
          path="*"
          element={
            <section className="panel standalone">
              <h1>页面不存在</h1>
              <Link to="/">返回综合检索</Link>
            </section>
          }
        />
      </Route>
    </Routes>
  )
}
