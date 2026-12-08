import { useMutation, useQuery } from '@tanstack/react-query'
import { setToken, useToken } from '../auth/session'
import { api } from './client'
import type { Credentials, LoginResponse, RegisteredResearcher, User } from './types'

export function useUser() {
  const token = useToken()
  return useQuery({
    queryKey: ['auth', 'me'],
    enabled: Boolean(token),
    retry: false,
    queryFn: ({ signal }) => api<User>('auth/me', { signal }),
  })
}

export function useSignIn(register: boolean) {
  return useMutation({
    mutationFn: async (credentials: Credentials) => {
      if (register) await api<RegisteredResearcher>('auth/register', { method: 'POST', body: credentials })
      return api<LoginResponse>('auth/login', { method: 'POST', body: credentials })
    },
    onSuccess: (data) => setToken(data.token),
  })
}
