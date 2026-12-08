import { useState } from 'react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { AppRoutes } from './router'
import { useToken } from './auth/session'

// Each signed-in session owns its cache, including private sets and import reports.
function SessionQueries() {
  const [client] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: { staleTime: 20_000, retry: false, refetchOnWindowFocus: false },
        },
      }),
  )
  return (
    <QueryClientProvider client={client}>
      <AppRoutes />
    </QueryClientProvider>
  )
}
export function App() {
  return <SessionQueries key={useToken() ?? 'guest'} />
}
