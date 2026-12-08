import '@testing-library/jest-dom/vitest'
import { webcrypto } from 'node:crypto'
import { Blob } from 'node:buffer'
import { URL as NodeURL } from 'node:url'
import { transferableAbortController } from 'node:util'
import { cleanup } from '@testing-library/react'
import { afterAll, afterEach, beforeAll, vi } from 'vitest'
import { setupServer } from 'msw/node'
import { handlers } from '../mocks/handlers'

export const server = setupServer(...handlers)
beforeAll(() => {
  // Node's fetch validates its own Web API classes across the jsdom boundary.
  const controller = transferableAbortController()
  vi.stubGlobal('AbortController', controller.constructor)
  vi.stubGlobal('AbortSignal', controller.signal.constructor)
  vi.stubGlobal('crypto', webcrypto)
  vi.stubGlobal('Blob', Blob)
  Object.assign(URL, { createObjectURL: NodeURL.createObjectURL, revokeObjectURL: NodeURL.revokeObjectURL })
  window.scrollTo = vi.fn()
  server.listen({ onUnhandledRequest: 'error' })
})
afterEach(() => {
  cleanup()
  server.resetHandlers()
  sessionStorage.clear()
  localStorage.clear()
})
afterAll(() => {
  server.close()
  vi.unstubAllGlobals()
})
