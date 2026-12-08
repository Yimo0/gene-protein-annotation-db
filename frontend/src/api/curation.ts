import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, apiPage, download } from './client'
import type { Batch, BatchParams, Issue, IssueParams, IssueType, Note, NoteEdit, Target } from './types'

export const useBatches = (params: BatchParams) =>
  useQuery({
    queryKey: ['imports', params],
    queryFn: ({ signal }) => apiPage<Batch>('imports', params, signal),
  })
export const useBatch = (id: string) =>
  useQuery({
    queryKey: ['batch', id],
    queryFn: ({ signal }) => api<Batch>('imports/' + encodeURIComponent(id), { signal }),
  })
export const useIssues = (id: string, params: IssueParams) =>
  useQuery({
    queryKey: ['issues', id, params],
    queryFn: ({ signal }) => apiPage<Issue>('imports/' + encodeURIComponent(id) + '/issues', params, signal),
  })
export const exportIssues = (id: string, type: IssueType) =>
  download(
    'imports/' + encodeURIComponent(id) + '/issues',
    { type, format: 'tsv' },
    'batch-' + id + '-' + type + '.tsv',
  )
export const useNotes = (target: Target, page: number) =>
  useQuery({
    queryKey: ['notes', target, page],
    queryFn: ({ signal }) => apiPage<Note>('notes', { ...target, page }, signal),
  })
export function useSaveNote(target: Target) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (input: { note_id?: number } & NoteEdit) =>
      input.note_id
        ? api<Note>('notes/' + input.note_id, {
            method: 'PUT',
            body: { body: input.body, version: input.version },
          })
        : api<Note>('notes', { method: 'POST', body: { ...target, body: input.body } }),
    onSuccess: () => client.invalidateQueries({ queryKey: ['notes', target] }),
  })
}
