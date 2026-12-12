import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, unwrap, type Schemas } from './client'
import { libraryKeys } from './library'

/** Merging two artists or two albums of the library by hand (admins). */

export type MergeKind = 'artist' | 'album'
export type MergeSide = Schemas['MergeSide']

const KEY = ['merges'] as const

/** Who it could be merged with: those of the same name, or those matching a search. */
export function useMergeCandidates(kind: MergeKind, key: number, q: string) {
  return useQuery({
    queryKey: [...KEY, 'candidates', kind, key, q] as const,
    placeholderData: keepPreviousData,
    queryFn: () => unwrap(api.GET('/api/merges/candidates', { params: { query: { kind, key, q: q || undefined } } })),
  })
}

export function useMerges(enabled = true) {
  return useQuery({ queryKey: KEY, enabled, queryFn: () => unwrap(api.GET('/api/merges')) })
}

/** The library is read again in the background after a change: looked at again twice, soon
 * and a little later (a large library takes a moment). */
function useLibraryAgain(libraryId: number) {
  const qc = useQueryClient()
  return () => {
    void qc.invalidateQueries({ queryKey: KEY })
    for (const ms of [2_000, 10_000]) window.setTimeout(() => void qc.invalidateQueries({ queryKey: libraryKeys.library(libraryId) }), ms)
  }
}

export function useMerge(libraryId: number) {
  const again = useLibraryAgain(libraryId)
  return useMutation({
    mutationFn: (body: Schemas['MergeIn']) => unwrap(api.POST('/api/merges', { body })),
    onSuccess: again,
  })
}

export function useTakeBackMerge(libraryId: number) {
  const again = useLibraryAgain(libraryId)
  return useMutation({
    mutationFn: (id: number) => unwrap(api.DELETE('/api/merges/{merge_id}', { params: { path: { merge_id: id } } })),
    onSuccess: again,
  })
}
