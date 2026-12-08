import { getToken, setToken } from '../auth/session'
import { PAGE_SIZE, type ApiErrorBody, type Page } from './types'

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly details: ApiErrorBody['error']['details'] = {},
  ) {
    super(message)
    this.name = 'ApiError'
  }
}

interface Options {
  method?: 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE'
  params?: object
  body?: unknown
  signal?: AbortSignal
}

async function request(path: string, { method = 'GET', params = {}, body, signal }: Options = {}) {
  // Paths come from the domain hooks. IDs are encoded as individual segments.
  const url = new URL('/api/v1/' + path, window.location.origin)
  if (!url.pathname.startsWith('/api/v1/')) throw new Error('API 路径无效')
  for (const [name, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== '') {
      url.searchParams.set(name, Array.isArray(value) ? value.join(',') : String(value))
    }
  }
  const token = getToken()
  const headers = new Headers()
  if (token) headers.set('Authorization', 'Bearer ' + token)
  if (body !== undefined) headers.set('Content-Type', 'application/json')
  let response: Response
  try {
    response = await fetch(url, {
      method,
      headers,
      signal,
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  } catch (error) {
    if (signal?.aborted || !(error instanceof TypeError)) throw error
    throw new ApiError(0, 'network_error', '无法连接 API，请检查网络或后端服务后重试。')
  }
  if (!response.ok) {
    const envelope: Partial<ApiErrorBody> | null = await response.json().catch(() => null)
    const error = envelope?.error
    if (response.status === 401 && token && token === getToken() && path !== 'auth/login') setToken(null)
    throw new ApiError(
      response.status,
      error?.code ?? 'http_error',
      error?.message ?? '服务请求失败（HTTP ' + response.status + '）',
      error?.details ?? {},
    )
  }
  return response
}

export async function api<T>(path: string, options?: Options): Promise<T> {
  const response = await request(path, options)
  return response.status === 204 ? (undefined as T) : response.json()
}

export async function apiPage<T, R extends Page<T> = Page<T>>(
  path: string,
  params: object,
  signal?: AbortSignal,
) {
  const result = await api<R>(path, { params: { page: 1, page_size: PAGE_SIZE, ...params }, signal })
  if (
    !result ||
    !Array.isArray(result.items) ||
    !Number.isInteger(result.page) ||
    result.page < 1 ||
    !Number.isInteger(result.page_size) ||
    result.page_size < 1 ||
    result.page_size > 100 ||
    !Number.isInteger(result.total) ||
    result.total < 0
  ) {
    throw new ApiError(200, 'invalid_page', '服务返回的分页数据格式无效')
  }
  return result
}

export async function allPages<T>(fetchPage: (page: number) => Promise<Page<T>>): Promise<T[]> {
  const first = await fetchPage(1)
  const items = [...first.items]
  for (let page = 2; (page - 1) * first.page_size < first.total; page++) {
    const result = await fetchPage(page)
    items.push(...result.items)
  }
  return items
}

export function saveFile(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  document.body.append(link)
  link.click()
  link.remove()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}

function attachmentFilename(header: string | null, fallback: string) {
  if (!header) return fallback
  const encoded = /(?:^|;)\s*filename\*\s*=\s*UTF-8'[^']*'([^;]+)/i.exec(header)
  const plain = /(?:^|;)\s*filename\s*=\s*(?:"([^"]+)"|([^;]+))/i.exec(header)
  let name = plain?.[1] ?? plain?.[2]?.trim()
  if (encoded) {
    try {
      name = decodeURIComponent(encoded[1].trim())
    } catch {
      // Older servers may supply a usable filename alongside a malformed filename*.
    }
  }
  const leaf = name?.split(/[\\/]/).pop()?.trim()
  return leaf &&
    !/[<>:"|?*]/.test(leaf) &&
    !leaf.startsWith('.') &&
    Array.from(leaf).every((char) => char.charCodeAt(0) >= 32 && char.charCodeAt(0) !== 127)
    ? leaf
    : fallback
}

export async function download(path: string, params: object, filename: string) {
  const response = await request(path, { params })
  saveFile(await response.blob(), attachmentFilename(response.headers.get('Content-Disposition'), filename))
}
