import { useQuery } from '@tanstack/react-query'
import { api, apiPage } from './client'
import type {
  Annotation,
  AnnotationParams,
  GeneDetail,
  GeneHit,
  GeneResults,
  GeneSearchParams,
  GoParams,
  GoProtein,
  GoProteinParams,
  GoTerm,
  Health,
  Meta,
  ProteinDetail,
  Stats,
  StatsParams,
} from './types'

export function useGeneSearch(params: GeneSearchParams) {
  return useQuery({
    queryKey: ['genes', params],
    enabled: Boolean(params.q),
    queryFn: ({ signal }) => apiPage<GeneHit, GeneResults>('genes', params, signal),
  })
}
export function useGene(stableId: string) {
  return useQuery({
    queryKey: ['gene', stableId],
    queryFn: ({ signal }) => api<GeneDetail>('genes/' + encodeURIComponent(stableId), { signal }),
  })
}
export function useProtein(accession: string) {
  return useQuery({
    queryKey: ['protein', accession],
    queryFn: ({ signal }) => api<ProteinDetail>('proteins/' + encodeURIComponent(accession), { signal }),
  })
}
export function useAnnotations(accession: string, params: AnnotationParams) {
  return useQuery({
    queryKey: ['annotations', accession, params],
    queryFn: ({ signal }) =>
      apiPage<Annotation>('proteins/' + encodeURIComponent(accession) + '/annotations', params, signal),
  })
}
export function useGoTerms(params: GoParams, enabled: boolean) {
  return useQuery({
    queryKey: ['go-terms', params],
    enabled: enabled && Boolean(params.q.trim()),
    queryFn: ({ signal }) => apiPage<GoTerm>('go-terms', params, signal),
  })
}
export function useGoProteins(params: GoProteinParams) {
  return useQuery({
    queryKey: ['go-proteins', params],
    enabled: params.go_all.length === 2,
    queryFn: ({ signal }) => apiPage<GoProtein>('proteins', params, signal),
  })
}
export function useStats(params: StatsParams) {
  return useQuery({
    queryKey: ['stats', params],
    queryFn: ({ signal }) => api<Stats>('stats/annotations', { params, signal }),
  })
}
export function useMeta() {
  return useQuery({ queryKey: ['meta'], queryFn: ({ signal }) => api<Meta>('meta', { signal }) })
}
export function useHealth() {
  return useQuery({ queryKey: ['health'], queryFn: ({ signal }) => api<Health>('health', { signal }) })
}
