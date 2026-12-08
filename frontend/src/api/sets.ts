import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { allPages, api, apiPage, download, saveFile } from './client'
import {
  PAGE_SIZE,
  type AddMembers,
  type AddResult,
  type CompareParams,
  type Comparison,
  type ExportFormat,
  type GeneRef,
  type GeneSet,
  type SetDetail,
  type SetInput,
  type SetUpdate,
  type SetScope,
} from './types'

export function useSets(page: number, scope: SetScope, enabled = true) {
  return useQuery({
    queryKey: ['sets', 'list', scope, page],
    enabled,
    queryFn: ({ signal }) => apiPage<GeneSet>('gene-sets', { scope, page }, signal),
  })
}
export function useSetOptions(scope: SetScope = 'readable', enabled = true) {
  return useQuery({
    queryKey: ['sets', 'options', scope],
    enabled,
    queryFn: ({ signal }) => allPages((page) => apiPage<GeneSet>('gene-sets', { scope, page }, signal)),
  })
}
export function useSet(id: number, page: number) {
  return useQuery({
    queryKey: ['sets', id, page],
    queryFn: ({ signal }) =>
      api<SetDetail>('gene-sets/' + id, { params: { page, page_size: PAGE_SIZE }, signal }),
  })
}

function useSetChange<T, R>(action: (input: T) => Promise<R>) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: action,
    onSuccess: () =>
      Promise.all(
        ['sets', 'compare', 'gene', 'stats'].map((key) => client.invalidateQueries({ queryKey: [key] })),
      ),
  })
}
export const useCreateSet = () =>
  useSetChange((body: SetInput) => api<GeneSet>('gene-sets', { method: 'POST', body }))
export const useUpdateSet = (id: number) =>
  useSetChange((body: SetUpdate) => api<GeneSet>('gene-sets/' + id, { method: 'PATCH', body }))
export function useDeleteSet(id: number) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: () => api<void>('gene-sets/' + id, { method: 'DELETE' }),
    onSuccess: () => {
      // Keep the current detail mounted until the caller navigates away.
      void client.invalidateQueries({ queryKey: ['sets', id], refetchType: 'none' })
      for (const key of [['sets', 'list'], ['sets', 'options'], ['compare'], ['gene'], ['stats']]) {
        void client.invalidateQueries({ queryKey: key })
      }
    },
  })
}
export const useAddMembers = (id: number) =>
  useSetChange((body: AddMembers) => api<AddResult>('gene-sets/' + id + '/members', { method: 'POST', body }))
export const useRemoveMember = (id: number) =>
  useSetChange((geneId: number) => api<void>('gene-sets/' + id + '/members/' + geneId, { method: 'DELETE' }))

function compare(params: CompareParams, signal?: AbortSignal) {
  return apiPage<GeneRef, Comparison>('gene-sets/compare', params, signal)
}
export const useCompare = (params: CompareParams) =>
  useQuery({
    queryKey: ['compare', params],
    enabled: Boolean(params.a && params.b),
    queryFn: ({ signal }) => compare(params, signal),
  })
export const exportSet = (id: number, format: ExportFormat) =>
  download('gene-sets/' + id + '/export', { format }, 'gene-set-' + id + '.' + format)
export async function exportComparison(params: CompareParams) {
  const rows = await allPages((page) => compare({ ...params, page }))
  const lines = ['stable_id\tsymbol', ...rows.map((gene) => gene.stable_id + '\t' + gene.symbol)]
  saveFile(
    new Blob([lines.join('\n') + '\n'], { type: 'text/tab-separated-values;charset=utf-8' }),
    'compare-' + params.a + '-' + params.b + '-' + (params.op ?? 'intersection') + '.tsv',
  )
}
