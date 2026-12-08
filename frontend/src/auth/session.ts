import { useSyncExternalStore } from 'react'

const key =
  'gpdb.session.' + (import.meta.env.DEV && import.meta.env.VITE_USE_MOCKS === 'true' ? 'mock' : 'api')
const changed = 'gpdb-session-changed'
export const getToken = () => window.sessionStorage.getItem(key)

export function setToken(token: string | null) {
  if (token) window.sessionStorage.setItem(key, token)
  else window.sessionStorage.removeItem(key)
  window.dispatchEvent(new Event(changed))
}

function subscribe(update: () => void) {
  window.addEventListener(changed, update)
  return () => window.removeEventListener(changed, update)
}

export function useToken() {
  return useSyncExternalStore(subscribe, getToken)
}
